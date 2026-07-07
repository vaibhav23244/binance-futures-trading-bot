from decimal import Decimal

import pytest

from bot.errors import BinanceAPIError, ValidationError
from bot.twap import execute_twap, plan_slices


class FakeClient:
    def __init__(self, fail_at: int | None = None):
        self.orders = []
        self.test_orders = []
        self.fail_at = fail_at

    def get_ticker_price(self, symbol):
        return Decimal("50000")

    def place_order(self, params):
        if self.fail_at is not None and len(self.orders) + 1 == self.fail_at:
            raise BinanceAPIError(code=-2019, message="Margin is insufficient.")
        self.orders.append(params)
        return {
            "orderId": len(self.orders),
            "status": "FILLED",
            "executedQty": params["quantity"],
            "avgPrice": "50000.0",
        }

    def test_order(self, params):
        self.test_orders.append(params)
        return {}


def test_plan_splits_evenly(btc_filters):
    slices = plan_slices(Decimal("0.010"), 5, 60.0, btc_filters)
    assert [s.quantity for s in slices] == [Decimal("0.002")] * 5
    assert [s.index for s in slices] == [1, 2, 3, 4, 5]
    assert slices[0].offset_seconds == 0.0
    assert slices[1].offset_seconds == 12.0


def test_plan_puts_remainder_in_last_slice(btc_filters):
    slices = plan_slices(Decimal("0.011"), 5, 60.0, btc_filters)
    assert [s.quantity for s in slices] == [Decimal("0.002")] * 4 + [Decimal("0.003")]


def test_plan_rejects_total_not_aligned_to_step(btc_filters):
    with pytest.raises(ValidationError, match="align"):
        plan_slices(Decimal("0.0105"), 5, 60.0, btc_filters)


def test_plan_rejects_too_many_slices_for_quantity(btc_filters):
    with pytest.raises(ValidationError, match="too small"):
        plan_slices(Decimal("0.002"), 5, 60.0, btc_filters)


def test_plan_rejects_fewer_than_two_slices(btc_filters):
    with pytest.raises(ValidationError, match="at least 2"):
        plan_slices(Decimal("0.010"), 1, 60.0, btc_filters)


def test_plan_rejects_negative_duration(btc_filters):
    with pytest.raises(ValidationError, match="positive"):
        plan_slices(Decimal("0.010"), 5, -30.0, btc_filters)


def test_plan_rejects_zero_duration(btc_filters):
    with pytest.raises(ValidationError, match="positive"):
        plan_slices(Decimal("0.010"), 5, 0.0, btc_filters)


def test_execute_places_all_slices_and_reports(btc_filters):
    client = FakeClient()
    sleeps = []
    report = execute_twap(
        client, btc_filters, "BTCUSDT", "BUY", Decimal("0.010"), 5, 60.0,
        sleep_fn=sleeps.append,
    )
    assert len(client.orders) == 5
    assert sleeps == [12.0] * 4
    assert report.error is None
    assert report.total_executed == Decimal("0.010")
    assert report.average_price == Decimal("50000.0")


def test_execute_reports_slices_via_callback(btc_filters):
    seen = []
    execute_twap(
        FakeClient(), btc_filters, "BTCUSDT", "BUY", Decimal("0.010"), 5, 60.0,
        on_slice=lambda s, r: seen.append((s.index, r.status)),
        sleep_fn=lambda _: None,
    )
    assert seen == [(1, "FILLED"), (2, "FILLED"), (3, "FILLED"), (4, "FILLED"), (5, "FILLED")]


def test_execute_aborts_on_failed_slice_keeping_partial_fills(btc_filters):
    client = FakeClient(fail_at=3)
    report = execute_twap(
        client, btc_filters, "BTCUSDT", "BUY", Decimal("0.010"), 5, 60.0,
        sleep_fn=lambda _: None,
    )
    assert len(report.results) == 2
    assert isinstance(report.error, BinanceAPIError)
    assert report.total_executed == Decimal("0.004")


def test_execute_dry_run_tests_first_slice_only_no_sleep(btc_filters):
    client = FakeClient()
    sleeps = []
    report = execute_twap(
        client, btc_filters, "BTCUSDT", "BUY", Decimal("0.010"), 5, 60.0,
        dry_run=True, sleep_fn=sleeps.append,
    )
    assert len(client.test_orders) == 1
    assert client.orders == []
    assert sleeps == []
    assert report.error is None
    assert report.total_executed == Decimal("0")
