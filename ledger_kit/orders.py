"""Ordem com identificador estável e resolução de resultado ambíguo.

Em timeout/rede o create NÃO é reenviado. A exchange é consultada pelo
client_order_id até filled/rejected/partial, ou permanece unknown.

Quatro estados:
- filled: ordem fechada e filled_amount cobre o pedido (tolerância de passo)
- rejected: recusa explícita (canceled/rejected/expired com filled=0)
- unknown: timeout, rede, ordem ainda aberta, ou not_found ainda em consulta
- partial: cancelada/expirada (ou fechada sem cobrir) com filled_amount > 0
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any, Callable, Literal

from ledger_kit.protocol import OrderResult, OrderStatus, Side

log = logging.getLogger(__name__)

_CLIENT_ID_MAX = 36
_RESOLVE_WAITS = (0.5, 1.0, 2.0)

_REJECT_NAMES = frozenset(
    {
        "InsufficientFunds",
        "InvalidOrder",
        "OrderNotFound",
        "PermissionDenied",
        "AuthenticationError",
        "BadSymbol",
        "BadRequest",
        "AccountNotEnabled",
        "InvalidNonce",
    }
)
_UNKNOWN_NAMES = frozenset(
    {
        "RequestTimeout",
        "NetworkError",
        "ExchangeNotAvailable",
        "RateLimitExceeded",
        "TimeoutError",
        "ConnectionError",
        "OSError",
    }
)


def new_client_order_id(prefix: str = "lk") -> str:
    """ID estável enviado à exchange. O mesmo ID nunca é reenviado após unknown."""
    body = uuid.uuid4().hex
    raw = f"{prefix}-{body}"
    return raw[:_CLIENT_ID_MAX]


def _exc_type_names(exc: BaseException) -> set[str]:
    return {cls.__name__ for cls in type(exc).mro()}


def classify_create_exception(exc: BaseException) -> Literal["rejected", "unknown"]:
    """Rejeição explícita vs ambígua (timeout/rede/resposta incompleta).

    Decide pelo nome de qualquer classe na hierarquia (MRO), não só a classe
    final. Termos genéricos de mensagem não bastam: o padrão é unknown.
    """
    names = _exc_type_names(exc)
    if names & _UNKNOWN_NAMES or isinstance(
        exc, (TimeoutError, ConnectionError, OSError)
    ):
        return "unknown"
    if names & _REJECT_NAMES:
        return "rejected"
    msg = str(exc).lower()
    for needle in (
        "insufficient",
        "notional",
        "min notional",
        "lot size",
        "filter failure",
        "account has insufficient",
        "-2010",
        "-1013",
        "-1121",
    ):
        if needle in msg:
            return "rejected"
    return "unknown"


def _covers_request(filled_amt: float, requested: float, step_size: float | None) -> bool:
    if requested <= 0:
        return filled_amt > 0
    tol = max(0.0, float(step_size or 0.0))
    return filled_amt + 1e-15 >= requested - tol


def order_to_result(
    order: dict,
    *,
    client_order_id: str,
    requested_amount: float | None = None,
    step_size: float | None = None,
) -> OrderResult:
    """Classifica o dicionário da venue em filled / rejected / unknown / partial."""
    status_raw = str(order.get("status") or "").lower()
    filled_amt = float(order.get("filled") or 0.0)
    req = (
        float(requested_amount)
        if requested_amount is not None
        else float(order.get("amount") or 0.0)
    )
    avg = order.get("average") or order.get("price")
    oid = order.get("id")
    coid = str(order.get("clientOrderId") or client_order_id)
    closed = status_raw in ("closed", "filled")
    terminal_cancel = status_raw in ("canceled", "cancelled", "rejected", "expired")

    if closed and _covers_request(filled_amt, req, step_size):
        return OrderResult(
            ok=True,
            order_id=str(oid) if oid is not None else None,
            filled_price=float(avg) if avg else None,
            raw=order,
            client_order_id=coid,
            status="filled",
            filled_amount=filled_amt,
            requested_amount=req,
        )
    if terminal_cancel and filled_amt > 0:
        return OrderResult(
            ok=False,
            order_id=str(oid) if oid is not None else None,
            filled_price=float(avg) if avg else None,
            raw=order,
            error=f"order_{status_raw}_partial",
            client_order_id=coid,
            status="partial",
            filled_amount=filled_amt,
            requested_amount=req,
        )
    if terminal_cancel:
        return OrderResult(
            ok=False,
            order_id=str(oid) if oid is not None else None,
            filled_price=None,
            raw=order,
            error=f"order_{status_raw}",
            client_order_id=coid,
            status="rejected",
            filled_amount=0.0,
            requested_amount=req,
        )
    if closed and filled_amt > 0:
        # Fechada sem cobrir o pedido: quantidade real, estado partial.
        return OrderResult(
            ok=False,
            order_id=str(oid) if oid is not None else None,
            filled_price=float(avg) if avg else None,
            raw=order,
            error="closed_underfilled",
            client_order_id=coid,
            status="partial",
            filled_amount=filled_amt,
            requested_amount=req,
        )
    # aberta / new / parcialmente executada ainda em curso
    return OrderResult(
        ok=False,
        order_id=str(oid) if oid is not None else None,
        filled_price=float(avg) if avg else None,
        raw=order,
        error="order_pending",
        client_order_id=coid,
        status="unknown",
        filled_amount=filled_amt,
        requested_amount=req,
    )


def rejected(
    error: str,
    *,
    client_order_id: str | None = None,
    order_id: str | None = None,
    raw: dict | None = None,
    requested_amount: float = 0.0,
) -> OrderResult:
    return OrderResult(
        ok=False,
        order_id=order_id,
        filled_price=None,
        raw=raw,
        error=error,
        client_order_id=client_order_id,
        status="rejected",
        requested_amount=requested_amount,
    )


def unknown(
    error: str,
    *,
    client_order_id: str | None = None,
    order_id: str | None = None,
    raw: dict | None = None,
    not_found: bool = False,
    filled_amount: float = 0.0,
    requested_amount: float = 0.0,
) -> OrderResult:
    return OrderResult(
        ok=False,
        order_id=order_id,
        filled_price=None,
        raw=raw,
        error=error,
        client_order_id=client_order_id,
        status="unknown",
        not_found=not_found,
        filled_amount=filled_amount,
        requested_amount=requested_amount,
    )


def _is_not_found(result: OrderResult) -> bool:
    if result.not_found:
        return True
    err = (result.error or "").lower()
    return err in {"order_not_found", "not_found", "not_found_after_lookups"}


class MarketOrderClient:
    """Envia market order e, se o resultado for ambíguo, consulta pelo client ID.

    `venue` precisa de `create_order` (CCXT-like) e `fetch_order`.
    Nunca reenvia a mesma ordem.
    """

    def __init__(self, venue: Any, *, dry_run: bool = False) -> None:
        self._venue = venue
        self.dry_run = bool(dry_run)

    def create_market_order(
        self,
        symbol: str,
        side: Side,
        amount: float,
        *,
        client_order_id: str | None = None,
        last_price: float | None = None,
        step_size: float | None = None,
        _sleep: Callable[[float], None] | None = None,
    ) -> OrderResult:
        coid = (client_order_id or "").strip() or new_client_order_id()
        if amount <= 0:
            return rejected("amount<=0", client_order_id=coid, requested_amount=amount)

        params: dict[str, Any] = {"clientOrderId": coid}

        if self.dry_run:
            px = float(last_price or 0.0)
            return OrderResult(
                ok=True,
                order_id="dry-run",
                filled_price=px or None,
                raw={"dry": True, "params": params},
                client_order_id=coid,
                status="filled",
                filled_amount=amount,
                requested_amount=amount,
            )

        try:
            order = self._venue.create_order(
                symbol, "market", side, amount, params=params
            )
            if not isinstance(order, dict) or not order.get("id"):
                return self.resolve_ambiguous(
                    symbol,
                    coid,
                    error="empty_create_response",
                    requested_amount=amount,
                    step_size=step_size,
                    _sleep=_sleep,
                )
            result = order_to_result(
                order,
                client_order_id=coid,
                requested_amount=amount,
                step_size=step_size,
            )
            if result.status == "unknown":
                return self.resolve_ambiguous(
                    symbol,
                    coid,
                    error=result.error or "order_pending",
                    requested_amount=amount,
                    step_size=step_size,
                    _sleep=_sleep,
                )
            return result
        except Exception as exc:  # noqa: BLE001
            kind = classify_create_exception(exc)
            if kind == "rejected":
                log.warning("create_order rejected (%s %s): %s", side, symbol, exc)
                return rejected(str(exc), client_order_id=coid, requested_amount=amount)
            log.warning(
                "create_order ambiguous (%s %s coid=%s): %s — consultando exchange",
                side,
                symbol,
                coid,
                exc,
            )
            return self.resolve_ambiguous(
                symbol,
                coid,
                error=str(exc),
                requested_amount=amount,
                step_size=step_size,
                _sleep=_sleep,
            )

    def fetch_order_by_client_id(
        self,
        symbol: str,
        client_order_id: str,
        *,
        requested_amount: float | None = None,
        step_size: float | None = None,
    ) -> OrderResult:
        """Consulta uma ordem pelo clientOrderId (sem reenviar)."""
        coid = (client_order_id or "").strip()
        if not coid:
            return rejected("missing_client_order_id")
        if self.dry_run:
            return rejected("dry_run_no_order", client_order_id=coid)
        try:
            order = self._venue.fetch_order(
                None, symbol, params={"clientOrderId": coid}
            )
            if not isinstance(order, dict):
                return unknown("empty_fetch_response", client_order_id=coid)
            return order_to_result(
                order,
                client_order_id=coid,
                requested_amount=requested_amount,
                step_size=step_size,
            )
        except Exception as exc:  # noqa: BLE001
            name = type(exc).__name__
            msg = str(exc).lower()
            # Ausência na consulta NÃO é rejeição: a ordem ainda pode aparecer.
            if (
                name == "OrderNotFound"
                or "order does not exist" in msg
                or "not found" in msg
                or "does not exist" in msg
            ):
                return unknown(
                    "order_not_found",
                    client_order_id=coid,
                    not_found=True,
                )
            if classify_create_exception(exc) == "rejected":
                return rejected(str(exc), client_order_id=coid)
            return unknown(str(exc), client_order_id=coid)

    def resolve_ambiguous(
        self,
        symbol: str,
        client_order_id: str,
        *,
        error: str,
        requested_amount: float | None = None,
        step_size: float | None = None,
        _sleep: Callable[[float], None] | None = None,
    ) -> OrderResult:
        """Até 3 consultas com espera crescente; NÃO reenvia a ordem.

        `order_not_found` logo após timeout não é rejeição: permanece unknown
        até esgotar as consultas. Rejeição só com resposta explícita da venue
        (canceled / rejected / expired).
        """
        sleep_fn = _sleep or time.sleep
        last: OrderResult = unknown(error, client_order_id=client_order_id)
        saw_not_found = False
        for i, wait in enumerate(_RESOLVE_WAITS):
            if i > 0 or wait > 0:
                sleep_fn(wait)
            last = self.fetch_order_by_client_id(
                symbol,
                client_order_id,
                requested_amount=requested_amount,
                step_size=step_size,
            )
            if last.status in ("filled", "rejected", "partial"):
                return last
            if _is_not_found(last):
                saw_not_found = True
                continue
        if saw_not_found and _is_not_found(last):
            return unknown(
                "not_found_after_lookups",
                client_order_id=client_order_id,
                raw=last.raw,
                not_found=True,
            )
        return (
            last
            if last.status == "unknown"
            else unknown(error, client_order_id=client_order_id, raw=last.raw)
        )


def result_status(result: OrderResult) -> OrderStatus:
    if result.status in ("filled", "rejected", "unknown", "partial"):
        return result.status
    return "filled" if result.ok else "rejected"
