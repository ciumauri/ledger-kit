"""client_order_id estável + filled / rejected / unknown / partial."""

from __future__ import annotations

from ledger_kit.orders import (
    MarketOrderClient,
    classify_create_exception,
    new_client_order_id,
    order_to_result,
)
from tests.fake_venue import FakeVenue, InsufficientFunds, RequestTimeout


def test_client_order_id_length_and_unique():
    a = new_client_order_id()
    b = new_client_order_id()
    assert a != b
    assert len(a) <= 36
    assert a.startswith("lk-")


def test_classify_timeout_vs_funds():
    assert classify_create_exception(RequestTimeout("t")) == "unknown"
    assert classify_create_exception(TimeoutError("t")) == "unknown"
    assert classify_create_exception(InsufficientFunds("no bal")) == "rejected"
    assert classify_create_exception(ValueError("min notional")) == "rejected"


def test_classify_uses_mro_subclass_names():
    class VenueTimeout(RequestTimeout):
        pass

    class VenueFunds(InsufficientFunds):
        pass

    class Wrapper(Exception):
        pass

    assert classify_create_exception(VenueTimeout("late")) == "unknown"
    assert classify_create_exception(VenueFunds("no cash")) == "rejected"
    # termos genéricos não classificam mais como rejected
    assert classify_create_exception(Wrapper("invalid symbol")) == "unknown"
    assert classify_create_exception(Wrapper("check balance later")) == "unknown"
    assert classify_create_exception(Wrapper("permission unclear")) == "unknown"
    assert classify_create_exception(Wrapper("something odd")) == "unknown"


def test_order_dict_filled():
    r = order_to_result(
        {
            "id": "ex-1",
            "status": "closed",
            "average": 100.0,
            "filled": 0.01,
            "amount": 0.01,
        },
        client_order_id="lk-abc",
        requested_amount=0.01,
    )
    assert r.ok and r.status == "filled"
    assert r.client_order_id == "lk-abc"
    assert r.filled_price == 100.0
    assert r.filled_amount == 0.01
    assert r.requested_amount == 0.01


def test_closed_covers_request_within_step():
    r = order_to_result(
        {"id": "ex-2", "status": "closed", "average": 10.0, "filled": 0.999, "amount": 1.0},
        client_order_id="lk-step",
        requested_amount=1.0,
        step_size=0.001,
    )
    assert r.status == "filled"
    assert r.filled_amount == 0.999


def test_open_with_partial_fill_is_unknown():
    r = order_to_result(
        {"id": "ex-3", "status": "open", "average": 10.0, "filled": 0.4, "amount": 1.0},
        client_order_id="lk-open",
        requested_amount=1.0,
    )
    assert r.status == "unknown"
    assert r.ok is False
    assert r.filled_amount == 0.4
    assert r.requested_amount == 1.0


def test_canceled_with_fill_is_partial():
    r = order_to_result(
        {
            "id": "ex-4",
            "status": "canceled",
            "average": 10.0,
            "filled": 0.4,
            "amount": 1.0,
        },
        client_order_id="lk-part",
        requested_amount=1.0,
    )
    assert r.status == "partial"
    assert r.ok is False
    assert r.filled_amount == 0.4
    assert r.requested_amount == 1.0


def test_expired_zero_fill_is_rejected():
    r = order_to_result(
        {"id": "ex-5", "status": "expired", "filled": 0.0, "amount": 1.0},
        client_order_id="lk-exp",
        requested_amount=1.0,
    )
    assert r.status == "rejected"
    assert r.filled_amount == 0.0


def test_rejected_does_not_lookup():
    venue = FakeVenue(tickers={"AAA/USDT": 10.0})
    venue.fail_next_order = True
    client = MarketOrderClient(venue)
    r = client.create_market_order(
        "AAA/USDT", "buy", 1.0, client_order_id="lk-rej", _sleep=lambda _s: None
    )
    assert r.status == "rejected"
    assert venue.fills == []
    assert venue.fetch_calls == []
    assert venue.create_calls == 1


def test_timeout_accepted_lookup_no_duplicate_fill():
    venue = FakeVenue(tickers={"AAA/USDT": 100.0})
    venue.timeout_mode = "accepted"
    client = MarketOrderClient(venue)
    r1 = client.create_market_order(
        "AAA/USDT", "buy", 0.1, client_order_id="lk-acc1", _sleep=lambda _s: None
    )
    assert r1.status == "filled"
    assert len(venue.fills) == 1
    assert venue.create_calls == 1
    r2 = client.fetch_order_by_client_id("AAA/USDT", "lk-acc1")
    assert r2.status == "filled"
    assert r2.order_id == venue.fills[0].order_id
    assert len(venue.fills) == 1
    assert venue.create_calls == 1


def test_timeout_missing_stays_unknown_after_lookups():
    venue = FakeVenue(tickers={"BBB/USDT": 50.0})
    venue.timeout_mode = "missing"
    client = MarketOrderClient(venue)
    r1 = client.create_market_order(
        "BBB/USDT", "buy", 1.0, client_order_id="lk-miss", _sleep=lambda _s: None
    )
    assert r1.status == "unknown"
    assert r1.error == "not_found_after_lookups"
    assert r1.not_found is True
    assert venue.fills == []
    assert venue.create_calls == 1
    assert len(venue.fetch_calls) == 3


def test_direct_fetch_not_found_is_unknown():
    venue = FakeVenue(tickers={"BBB/USDT": 50.0})
    venue.timeout_mode = "missing"
    client = MarketOrderClient(venue)
    r = client.fetch_order_by_client_id("BBB/USDT", "lk-miss")
    assert r.status == "unknown"
    assert r.not_found is True
    assert r.error == "order_not_found"
    assert venue.create_calls == 0


def test_late_found_on_third_lookup_is_filled():
    venue = FakeVenue(tickers={"BBB/USDT": 50.0})
    venue.timeout_mode = "late_found"
    venue.late_found_after = 2
    client = MarketOrderClient(venue)
    r1 = client.create_market_order(
        "BBB/USDT", "buy", 1.0, client_order_id="lk-late", _sleep=lambda _s: None
    )
    assert r1.status == "filled"
    assert venue.create_calls == 1
    assert len(venue.fetch_calls) == 3
    assert len(venue.fills) == 1


def test_persist_stays_unknown_without_resend():
    venue = FakeVenue(tickers={"CCC/USDT": 20.0})
    venue.timeout_mode = "persist"
    client = MarketOrderClient(venue)
    r1 = client.create_market_order(
        "CCC/USDT", "buy", 2.0, client_order_id="lk-p", _sleep=lambda _s: None
    )
    assert r1.status == "unknown"
    r2 = client.fetch_order_by_client_id("CCC/USDT", "lk-p")
    assert r2.status == "unknown"
    assert venue.create_calls == 1
    assert venue.fills == []
