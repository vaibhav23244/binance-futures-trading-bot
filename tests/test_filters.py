from decimal import Decimal

import pytest

from bot.errors import ValidationError
from bot.filters import load_symbol_filters
from tests.conftest import EXCHANGE_INFO


def test_load_parses_filters():
    filters = load_symbol_filters(EXCHANGE_INFO, "BTCUSDT")
    assert filters.step_size == Decimal("0.001")
    assert filters.tick_size == Decimal("0.10")
    assert filters.min_notional == Decimal("100")
    assert filters.market_max_qty == Decimal("120")


def test_load_unknown_symbol_rejected():
    with pytest.raises(ValidationError, match="unknown symbol DOGEZZZ"):
        load_symbol_filters(EXCHANGE_INFO, "DOGEZZZ")


def test_load_non_trading_symbol_rejected():
    with pytest.raises(ValidationError, match="not currently trading"):
        load_symbol_filters(EXCHANGE_INFO, "HALTED")


def test_quantity_below_min_rejected(btc_filters):
    with pytest.raises(ValidationError, match="0.0001 < minQty 0.001"):
        btc_filters.validate_quantity(Decimal("0.0001"), is_market_order=False)


def test_quantity_above_market_max_rejected(btc_filters):
    with pytest.raises(ValidationError, match="> maxQty 120"):
        btc_filters.validate_quantity(Decimal("500"), is_market_order=True)


def test_quantity_step_misalignment_rejected(btc_filters):
    with pytest.raises(ValidationError, match="stepSize"):
        btc_filters.validate_quantity(Decimal("0.0015"), is_market_order=False)
    with pytest.raises(ValidationError, match="nearest valid"):
        btc_filters.validate_quantity(Decimal("0.0015"), is_market_order=False)


def test_valid_quantity_accepted(btc_filters):
    btc_filters.validate_quantity(Decimal("0.002"), is_market_order=True)


def test_price_tick_misalignment_rejected(btc_filters):
    with pytest.raises(ValidationError, match="tickSize"):
        btc_filters.validate_price(Decimal("50000.05"))
    with pytest.raises(ValidationError, match="nearest valid"):
        btc_filters.validate_price(Decimal("50000.05"))


def test_price_below_min_rejected(btc_filters):
    with pytest.raises(ValidationError, match="< minPrice"):
        btc_filters.validate_price(Decimal("100"))


def test_valid_price_accepted(btc_filters):
    btc_filters.validate_price(Decimal("50000.10"))


def test_notional_below_min_rejected(btc_filters):
    with pytest.raises(ValidationError, match="notional"):
        btc_filters.validate_notional(Decimal("0.001"), Decimal("50000"))


def test_notional_at_min_accepted(btc_filters):
    btc_filters.validate_notional(Decimal("0.002"), Decimal("50000"))


def test_quantize_quantity_floors_to_step(btc_filters):
    assert btc_filters.quantize_quantity(Decimal("0.0029")) == Decimal("0.002")
