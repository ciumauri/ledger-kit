"""Conciliação pura: journal × livro aberto × saldo da conta.

Funções sem I/O. Quem lê arquivo/exchange fica fora do núcleo.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable, Mapping

from ledger_kit.journal import EVENT_ENTRY, EVENT_EXIT, NON_BOOK_EVENTS

STABLES = frozenset({"USDT", "USDC", "FDUSD", "BUSD", "TUSD", "DAI"})


def _base(symbol: str) -> str:
    return str(symbol).split("/")[0].upper()


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _iter_legs(opens: Mapping[str, Any] | Iterable[Mapping[str, Any]]) -> list[dict]:
    """Aceita {sid: [legs]} ou lista plana de pernas."""
    out: list[dict] = []
    if isinstance(opens, Mapping):
        for sid, legs in opens.items():
            if isinstance(legs, Mapping):
                legs = [legs]
            for leg in legs or []:
                row = dict(leg)
                row.setdefault("strategy_id", sid)
                out.append(row)
        return out
    for leg in opens or []:
        out.append(dict(leg))
    return out


def journal_net_by_symbol(journal: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, float]]:
    """Quantidade líquida reconstruída só com fills (entry/exit)."""
    net: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for row in journal or []:
        event = str(row.get("event") or "")
        if event in NON_BOOK_EVENTS or event not in (EVENT_ENTRY, EVENT_EXIT):
            continue
        sid = str(row.get("strategy_id") or "")
        symbol = str(row.get("symbol") or "")
        if not sid or not symbol:
            continue
        amount = abs(_as_float(row.get("amount")))
        side = str(row.get("side") or "").lower()
        if event == EVENT_ENTRY:
            signed = amount if side == "buy" else -amount
        else:
            # exit: sell fecha long; buy fecha short
            signed = -amount if side == "sell" else amount
        net[sid][symbol] += signed
    # zera pó numérico
    cleaned: dict[str, dict[str, float]] = {}
    for sid, by_sym in net.items():
        keep = {sym: qty for sym, qty in by_sym.items() if abs(qty) > 1e-12}
        if keep:
            cleaned[sid] = keep
    return cleaned


def _step_for(symbol: str, step_size: Mapping[str, float] | None) -> float:
    if not step_size:
        return 0.0
    if symbol in step_size:
        return max(0.0, float(step_size[symbol]))
    base = _base(symbol)
    if base in step_size:
        return max(0.0, float(step_size[base]))
    pair = f"{base}/USDT"
    if pair in step_size:
        return max(0.0, float(step_size[pair]))
    return 0.0


def _tol(
    *,
    qty_a: float,
    qty_b: float,
    rel_tol: float,
    abs_tol: float,
    step: float,
) -> float:
    return max(float(abs_tol), float(step), max(abs(qty_a), abs(qty_b)) * float(rel_tol))


def reconcile_books(
    *,
    journal: Iterable[Mapping[str, Any]],
    opens: Mapping[str, Any] | Iterable[Mapping[str, Any]],
    rel_tol: float = 0.0,
    abs_tol: float = 0.0,
    step_size: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Compara o livro aberto com o que o journal de fills implica.

    Padrão estrito (`rel_tol=0`). Folga só com `step_size` por símbolo ou
    `abs_tol` / `rel_tol` declarados. `intent` e `order_unknown` não entram
    no líquido.
    """
    implied = journal_net_by_symbol(journal)
    booked: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for leg in _iter_legs(opens):
        sid = str(leg.get("strategy_id") or "")
        symbol = str(leg.get("symbol") or "")
        amount = _as_float(leg.get("amount"))
        side = str(leg.get("side") or "buy").lower()
        signed = abs(amount) if side == "buy" else -abs(amount)
        if sid and symbol:
            booked[sid][symbol] += signed

    diffs: list[dict[str, Any]] = []
    keys = set(implied) | set(booked)
    for sid in sorted(keys):
        symbols = set(implied.get(sid) or {}) | set(booked.get(sid) or {})
        for symbol in sorted(symbols):
            j_qty = float((implied.get(sid) or {}).get(symbol) or 0.0)
            o_qty = float((booked.get(sid) or {}).get(symbol) or 0.0)
            delta = o_qty - j_qty
            tol = _tol(
                qty_a=j_qty,
                qty_b=o_qty,
                rel_tol=rel_tol,
                abs_tol=abs_tol,
                step=_step_for(symbol, step_size),
            )
            if abs(delta) > tol:
                diffs.append(
                    {
                        "strategy_id": sid,
                        "symbol": symbol,
                        "journal_net": round(j_qty, 8),
                        "opens_qty": round(o_qty, 8),
                        "delta": round(delta, 8),
                        "tol": round(tol, 8),
                    }
                )

    journal_only = []
    opens_only = []
    for sid, by_sym in implied.items():
        for symbol, qty in by_sym.items():
            if abs(float((booked.get(sid) or {}).get(symbol) or 0.0)) <= max(
                abs_tol, _step_for(symbol, step_size)
            ):
                journal_only.append(
                    {"strategy_id": sid, "symbol": symbol, "journal_net": round(qty, 8)}
                )
    for sid, by_sym in booked.items():
        for symbol, qty in by_sym.items():
            if abs(float((implied.get(sid) or {}).get(symbol) or 0.0)) <= max(
                abs_tol, _step_for(symbol, step_size)
            ):
                opens_only.append(
                    {"strategy_id": sid, "symbol": symbol, "opens_qty": round(qty, 8)}
                )

    ok = not diffs
    return {
        "ok": ok,
        "implied_by_journal": {
            sid: {s: round(q, 8) for s, q in sorted(by.items())}
            for sid, by in sorted(implied.items())
        },
        "booked": {
            sid: {s: round(q, 8) for s, q in sorted(by.items())}
            for sid, by in sorted(booked.items())
        },
        "diffs": diffs,
        "journal_without_open": journal_only,
        "open_without_journal": opens_only,
    }


def reconcile_account(
    *,
    opens: Mapping[str, Any] | Iterable[Mapping[str, Any]],
    assets: Iterable[Mapping[str, Any]],
    prices: Mapping[str, float] | None = None,
    dust_usdt: float = 5.0,
    rel_tol: float = 0.0,
    abs_tol: float = 0.0,
    step_size: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Compara quantidades bookadas com saldo da conta (free + locked).

    Padrão estrito (`rel_tol=0`). Folga só com `step_size` por símbolo/ativo
    ou `abs_tol` / `rel_tol` declarados. `dust_usdt` só filtra órfãos irrelevantes.
    """
    by_asset: dict[str, float] = defaultdict(float)
    legs_detail: list[dict[str, Any]] = []
    for leg in _iter_legs(opens):
        symbol = str(leg.get("symbol") or "")
        if not symbol:
            continue
        base = _base(symbol)
        amount = _as_float(leg.get("amount"))
        by_asset[base] += amount
        legs_detail.append(
            {
                "strategy_id": str(leg.get("strategy_id") or ""),
                "symbol": symbol,
                "amount": amount,
                "entry": _as_float(leg.get("entry")),
            }
        )

    asset_rows = {
        str(a.get("asset") or "").upper(): a for a in (assets or []) if a.get("asset")
    }
    px = {str(k).upper(): float(v) for k, v in (prices or {}).items()}

    diffs: list[dict[str, Any]] = []
    missing_legs: list[dict[str, Any]] = []
    covered = set(by_asset)

    for asset, booked in sorted(by_asset.items()):
        row = asset_rows.get(asset) or {}
        free = _as_float(row.get("free"), _as_float(row.get("amount")))
        locked = _as_float(row.get("locked")) if "locked" in row else 0.0
        held = free + locked
        price = _as_float(row.get("price"))
        if price <= 0:
            price = _as_float(px.get(asset) or px.get(f"{asset}/USDT"))
        delta = held - booked
        tol = _tol(
            qty_a=booked,
            qty_b=held,
            rel_tol=rel_tol,
            abs_tol=abs_tol,
            step=_step_for(asset, step_size),
        )
        if abs(delta) > tol:
            diffs.append(
                {
                    "asset": asset,
                    "booked": round(booked, 8),
                    "exchange_free": round(free, 8),
                    "exchange_locked": round(locked, 8),
                    "exchange_held": round(held, 8),
                    "delta": round(delta, 8),
                    "tol": round(tol, 8),
                }
            )

    for asset, row in asset_rows.items():
        if asset in covered or asset in STABLES:
            continue
        free = _as_float(row.get("free"), _as_float(row.get("amount")))
        locked = _as_float(row.get("locked")) if "locked" in row else 0.0
        held = free + locked
        val = _as_float(row.get("value_usdt"))
        if val <= 0:
            price = _as_float(row.get("price")) or _as_float(px.get(asset))
            val = held * price
        if val < dust_usdt or held <= 0:
            continue
        missing_legs.append(
            {
                "asset": asset,
                "exchange_free": round(free, 8),
                "exchange_locked": round(locked, 8),
                "value_usdt": round(val, 4),
            }
        )

    ok = not diffs and not missing_legs
    return {
        "ok": ok,
        "legs": legs_detail,
        "booked_by_asset": {k: round(v, 8) for k, v in sorted(by_asset.items())},
        "diffs": diffs,
        "exchange_without_leg": missing_legs,
    }
