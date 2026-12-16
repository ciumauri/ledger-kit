"""Conciliação pura com dados inventados."""

from __future__ import annotations

from ledger_kit.reconcile import reconcile_account, reconcile_books


def test_reconcile_account_detects_diff_and_orphan():
    opens = {
        "slot-a": [
            {"symbol": "AAA/USDT", "amount": 0.10, "entry": 100.0, "side": "buy"}
        ]
    }
    assets = [
        {"asset": "USDT", "free": 500.0, "price": 1.0, "value_usdt": 500.0},
        {"asset": "AAA", "free": 0.02, "price": 100.0, "value_usdt": 2.0},
        {"asset": "BBB", "free": 1.0, "price": 50.0, "value_usdt": 50.0},
    ]
    report = reconcile_account(
        opens=opens, assets=assets, dust_usdt=1.0, rel_tol=0.01
    )
    assert report["ok"] is False
    assert any(d["asset"] == "AAA" for d in report["diffs"])
    assert any(o["asset"] == "BBB" for o in report["exchange_without_leg"])


def test_reconcile_account_ok_when_matched():
    opens = {
        "slot-a": [{"symbol": "AAA/USDT", "amount": 0.10, "entry": 100.0}]
    }
    assets = [
        {"asset": "USDT", "free": 500.0, "price": 1.0, "value_usdt": 500.0},
        {"asset": "AAA", "free": 0.10, "price": 100.0, "value_usdt": 10.0},
    ]
    report = reconcile_account(opens=opens, assets=assets, dust_usdt=5.0)
    assert report["ok"] is True
    assert report["diffs"] == []
    assert report["exchange_without_leg"] == []


def test_reconcile_books_matches_journal_fills():
    journal = [
        {
            "strategy_id": "slot-a",
            "event": "intent",
            "symbol": "AAA/USDT",
            "side": "buy",
            "amount": 2.0,
        },
        {
            "strategy_id": "slot-a",
            "event": "entry",
            "symbol": "AAA/USDT",
            "side": "buy",
            "amount": 2.0,
        },
    ]
    opens = {"slot-a": [{"symbol": "AAA/USDT", "amount": 2.0, "side": "buy"}]}
    report = reconcile_books(journal=journal, opens=opens)
    assert report["ok"] is True
    assert report["diffs"] == []


def test_reconcile_books_flags_open_without_journal():
    journal = [
        {
            "strategy_id": "slot-a",
            "event": "order_unknown",
            "symbol": "AAA/USDT",
            "side": "buy",
            "amount": 2.0,
        }
    ]
    opens = {"slot-a": [{"symbol": "AAA/USDT", "amount": 2.0, "side": "buy"}]}
    report = reconcile_books(journal=journal, opens=opens)
    assert report["ok"] is False
    assert report["diffs"]
    assert any(x["symbol"] == "AAA/USDT" for x in report["open_without_journal"])


def test_reconcile_books_exit_clears_position():
    journal = [
        {
            "strategy_id": "slot-a",
            "event": "entry",
            "symbol": "AAA/USDT",
            "side": "buy",
            "amount": 3.0,
        },
        {
            "strategy_id": "slot-a",
            "event": "exit",
            "symbol": "AAA/USDT",
            "side": "sell",
            "amount": 3.0,
        },
    ]
    report = reconcile_books(journal=journal, opens={})
    assert report["ok"] is True
