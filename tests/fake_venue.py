"""Venue inventado — fills determinísticos, sem rede."""

from __future__ import annotations

from dataclasses import dataclass, field

from ledger_kit.orders import new_client_order_id
from ledger_kit.protocol import OrderResult, Side


class RequestTimeout(Exception):
    pass


class InsufficientFunds(Exception):
    pass


class OrderNotFound(Exception):
    pass


@dataclass
class Fill:
    symbol: str
    side: str
    amount: float
    price: float
    order_id: str
    client_order_id: str


@dataclass
class FakeVenue:
    tickers: dict[str, float] = field(default_factory=dict)
    balances: dict[str, float] = field(default_factory=lambda: {"USDT": 10_000.0})
    fills: list[Fill] = field(default_factory=list)
    timeout_mode: str | None = None  # accepted | missing | persist | late_found
    late_found_after: int = 2  # consultas "não existe" antes do fill
    fail_next_order: bool = False
    create_calls: int = 0
    fetch_calls: list[str] = field(default_factory=list)
    _oid: int = 0
    _by_client: dict[str, dict] = field(default_factory=dict)

    def create_order(self, symbol, order_type, side, amount, params=None):
        self.create_calls += 1
        coid = str((params or {}).get("clientOrderId") or new_client_order_id())
        if self.fail_next_order:
            self.fail_next_order = False
            raise InsufficientFunds("account has insufficient balance")
        if amount <= 0:
            raise InsufficientFunds("amount<=0")
        px = float(self.tickers.get(symbol) or 0.0)
        mode = self.timeout_mode
        if mode == "accepted":
            filled = self._apply_fill(symbol, side, amount, px, coid)
            raise RequestTimeout("simulated_timeout")
        if mode == "missing":
            raise RequestTimeout("simulated_timeout")
        if mode == "late_found":
            self._pending_late = {
                "symbol": symbol,
                "side": side,
                "amount": amount,
                "px": px,
                "coid": coid,
            }
            raise RequestTimeout("simulated_timeout")
        if mode == "persist":
            self._by_client[coid] = {
                "id": None,
                "status": "open",
                "filled": 0.0,
                "clientOrderId": coid,
            }
            raise RequestTimeout("simulated_timeout")
        filled = self._apply_fill(symbol, side, amount, px, coid)
        return {
            "id": filled.order_id,
            "status": "closed",
            "average": px,
            "filled": amount,
            "clientOrderId": coid,
        }

    def fetch_order(self, order_id, symbol, params=None):
        coid = str((params or {}).get("clientOrderId") or "")
        self.fetch_calls.append(coid)
        if self.timeout_mode == "missing":
            raise OrderNotFound("order does not exist")
        if self.timeout_mode == "late_found":
            stored = self._by_client.get(coid)
            if stored:
                return stored
            if len(self.fetch_calls) <= self.late_found_after:
                raise OrderNotFound("order does not exist")
            pending = getattr(self, "_pending_late", None) or {}
            filled = self._apply_fill(
                pending.get("symbol") or symbol,
                pending.get("side") or "buy",
                float(pending.get("amount") or 0.0),
                float(pending.get("px") or self.tickers.get(symbol) or 0.0),
                coid,
            )
            return self._by_client[filled.client_order_id]
        if self.timeout_mode == "persist":
            stored = self._by_client.get(coid)
            if not stored:
                raise OrderNotFound("order does not exist")
            return stored
        stored = self._by_client.get(coid)
        if stored:
            return stored
        raise OrderNotFound("order does not exist")

    def _apply_fill(self, symbol, side: Side, amount, px, coid) -> Fill:
        self._oid += 1
        oid = f"fake-{self._oid}"
        base = symbol.split("/")[0]
        notional = amount * px
        if side == "buy":
            self.balances["USDT"] = self.balances.get("USDT", 0.0) - notional
            self.balances[base] = self.balances.get(base, 0.0) + amount
        else:
            self.balances[base] = self.balances.get(base, 0.0) - amount
            self.balances["USDT"] = self.balances.get("USDT", 0.0) + notional
        fill = Fill(symbol, side, amount, px, oid, coid)
        self.fills.append(fill)
        self._by_client[coid] = {
            "id": oid,
            "status": "closed",
            "average": px,
            "filled": amount,
            "clientOrderId": coid,
        }
        return fill
