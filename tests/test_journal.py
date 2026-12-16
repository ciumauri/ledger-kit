"""intent e order_unknown no journal CSV."""

from __future__ import annotations

import os

from ledger_kit.journal import (
    Journal,
    JournalRow,
    write_intent,
    write_order_unknown,
)
from ledger_kit.reconcile import journal_net_by_symbol


def test_journal_writes_intent_then_unknown(tmp_path):
    path = tmp_path / "journal.csv"
    j = Journal(path)
    write_intent(
        j,
        strategy_id="slot-a",
        symbol="AAA/USDT",
        side="buy",
        amount=1.5,
        price=10.0,
        client_order_id="lk-intent-1",
        trade_id="t-aaaa0001",
    )
    write_order_unknown(
        j,
        strategy_id="slot-a",
        symbol="AAA/USDT",
        side="buy",
        amount=1.5,
        price=10.0,
        client_order_id="lk-intent-1",
        trade_id="t-aaaa0001",
        error="simulated_timeout",
    )
    rows = j.read_rows()
    events = [r["event"] for r in rows]
    assert events == ["intent", "order_unknown"]
    assert rows[0]["order_id"] == "lk-intent-1"
    assert rows[1]["order_id"] == "lk-intent-1"


def test_intent_and_unknown_do_not_change_book():
    rows = [
        {
            "strategy_id": "slot-a",
            "event": "intent",
            "symbol": "AAA/USDT",
            "side": "buy",
            "amount": "1.5",
        },
        {
            "strategy_id": "slot-a",
            "event": "order_unknown",
            "symbol": "AAA/USDT",
            "side": "buy",
            "amount": "1.5",
        },
        {
            "strategy_id": "slot-a",
            "event": "entry",
            "symbol": "AAA/USDT",
            "side": "buy",
            "amount": "1.5",
        },
    ]
    net = journal_net_by_symbol(rows)
    assert net["slot-a"]["AAA/USDT"] == 1.5


def test_trade_id_column_migrates(tmp_path):
    path = tmp_path / "j.csv"
    path.write_text(
        "ts,strategy_id,event,symbol,side,amount,price,sl,tp,order_id,note\n"
        "2026-01-01T00:00:00+00:00,slot-a,entry,AAA/USDT,buy,1,10,0,0,oid1,ok\n"
    )
    j = Journal(path)
    assert "trade_id" in path.read_text().splitlines()[0]
    j.write(
        JournalRow(
            ts=Journal.now(),
            strategy_id="slot-a",
            event="exit",
            symbol="AAA/USDT",
            side="sell",
            amount=1,
            price=11,
            sl=None,
            tp=None,
            order_id="oid2",
            note="exit",
            trade_id="t-bbbb0002",
        )
    )
    assert "t-bbbb0002" in path.read_text()


def test_intent_and_unknown_fsync(tmp_path, monkeypatch):
    calls: list[int] = []
    real_fsync = os.fsync

    def spy(fd: int) -> None:
        calls.append(fd)
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", spy)
    path = tmp_path / "journal.csv"
    j = Journal(path)
    write_intent(
        j,
        strategy_id="slot-a",
        symbol="AAA/USDT",
        side="buy",
        amount=1.0,
        price=10.0,
        client_order_id="lk-sync-1",
        trade_id="t-cccc0003",
    )
    write_order_unknown(
        j,
        strategy_id="slot-a",
        symbol="AAA/USDT",
        side="buy",
        amount=1.0,
        price=10.0,
        client_order_id="lk-sync-1",
        trade_id="t-cccc0003",
        error="timeout",
    )
    assert len(calls) == 2
    # entry comum não exige fsync neste kit
    before = len(calls)
    j.write(
        JournalRow(
            ts=Journal.now(),
            strategy_id="slot-a",
            event="entry",
            symbol="AAA/USDT",
            side="buy",
            amount=1.0,
            price=10.0,
            sl=None,
            tp=None,
            order_id="ex-1",
            note="fill",
            trade_id="t-cccc0003",
        )
    )
    assert len(calls) == before
