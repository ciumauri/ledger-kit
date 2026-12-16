"""Contrato mínimo de ordem — estados filled / rejected / unknown / partial."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable

Side = Literal["buy", "sell"]
OrderStatus = Literal["filled", "rejected", "unknown", "partial"]


@dataclass(frozen=True)
class OrderResult:
    ok: bool
    order_id: str | None
    filled_price: float | None
    raw: dict | None = None
    error: str | None = None
    client_order_id: str | None = None
    status: OrderStatus = "rejected"
    not_found: bool = False
    filled_amount: float = 0.0
    requested_amount: float = 0.0


@runtime_checkable
class OrderVenue(Protocol):
    def create_market_order(
        self,
        symbol: str,
        side: Side,
        amount: float,
        *,
        client_order_id: str | None = None,
    ) -> OrderResult: ...

    def fetch_order_by_client_id(
        self, symbol: str, client_order_id: str
    ) -> OrderResult: ...
