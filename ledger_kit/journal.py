"""Journal CSV — fonte de verdade dos eventos de execução.

`intent` grava a tentativa ANTES do envio (client_order_id).
`order_unknown` grava resultado ambíguo: a ordem pode ter sido aceita.

Um escritor por arquivo: este CSV não coordena processos concorrentes.
Use a trava de instância se mais de um processo puder gravar.
"""

from __future__ import annotations

import csv
import logging
import os
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

EVENT_INTENT = "intent"
EVENT_ORDER_UNKNOWN = "order_unknown"
EVENT_ENTRY = "entry"
EVENT_EXIT = "exit"

# Eventos que NÃO alteram o livro: tentativas e ambiguidade.
NON_BOOK_EVENTS = frozenset(
    {EVENT_INTENT, EVENT_ORDER_UNKNOWN, "entry_fail", "exit_fail"}
)


@dataclass
class JournalRow:
    ts: str
    strategy_id: str
    event: str
    symbol: str
    side: str
    amount: float
    price: float
    sl: float | None
    tp: float | None
    order_id: str | None
    note: str = ""
    trade_id: str = ""


class CsvJournalSink:
    FIELDS = list(JournalRow.__dataclass_fields__)

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._write_header()
        else:
            self._migrate_header_if_needed()

    def _migrate_header_if_needed(self) -> None:
        with self.path.open(newline="") as f:
            reader = csv.reader(f)
            header = next(reader, [])
            rows = list(reader)
        if not header:
            self._write_header()
            return
        if "trade_id" in header:
            return
        backup = self.path.with_suffix(".csv.bak_trade_id")
        self.path.replace(backup)
        with self.path.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=self.FIELDS, extrasaction="ignore")
            w.writeheader()
            for raw in rows:
                row = {h: (raw[i] if i < len(raw) else "") for i, h in enumerate(header)}
                row.setdefault("trade_id", "")
                w.writerow({k: row.get(k, "") for k in self.FIELDS})

    def _write_header(self) -> None:
        with self.path.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=self.FIELDS)
            w.writeheader()

    def write(self, row: JournalRow, *, durable: bool = False) -> None:
        with self.path.open("a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=self.FIELDS)
            w.writerow(asdict(row))
            f.flush()
            if durable:
                os.fsync(f.fileno())


class Journal:
    """CSV append-only. Um escritor por arquivo."""

    FIELDS = list(JournalRow.__dataclass_fields__)

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._csv = CsvJournalSink(self.path)

    def write(self, row: JournalRow, *, durable: bool = False) -> None:
        self._csv.write(row, durable=durable)

    def read_rows(self) -> list[dict[str, str]]:
        if not self.path.exists():
            return []
        with self.path.open(newline="") as f:
            return list(csv.DictReader(f))

    @staticmethod
    def now() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def new_trade_id() -> str:
        return "t-" + uuid.uuid4().hex[:8]


def write_intent(
    journal: Journal,
    *,
    strategy_id: str,
    symbol: str,
    side: str,
    amount: float,
    price: float,
    client_order_id: str,
    trade_id: str,
    sl: float | None = None,
    tp: float | None = None,
    note: str = "",
) -> JournalRow:
    row = JournalRow(
        ts=Journal.now(),
        strategy_id=strategy_id,
        event=EVENT_INTENT,
        symbol=symbol,
        side=side,
        amount=amount,
        price=price,
        sl=sl,
        tp=tp,
        order_id=client_order_id,
        note=note or f"coid={client_order_id}",
        trade_id=trade_id,
    )
    journal.write(row, durable=True)
    return row


def write_order_unknown(
    journal: Journal,
    *,
    strategy_id: str,
    symbol: str,
    side: str,
    amount: float,
    price: float,
    client_order_id: str,
    trade_id: str,
    error: str | None = None,
    sl: float | None = None,
    tp: float | None = None,
) -> JournalRow:
    row = JournalRow(
        ts=Journal.now(),
        strategy_id=strategy_id,
        event=EVENT_ORDER_UNKNOWN,
        symbol=symbol,
        side=side,
        amount=amount,
        price=price,
        sl=sl,
        tp=tp,
        order_id=client_order_id,
        note=error or "unknown",
        trade_id=trade_id,
    )
    journal.write(row, durable=True)
    return row
