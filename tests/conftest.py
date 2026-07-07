from decimal import Decimal

import pytest

from bot.filters import SymbolFilters

EXCHANGE_INFO = {
    "symbols": [
        {
            "symbol": "BTCUSDT",
            "status": "TRADING",
            "filters": [
                {
                    "filterType": "PRICE_FILTER",
                    "minPrice": "556.80",
                    "maxPrice": "4529764",
                    "tickSize": "0.10",
                },
                {
                    "filterType": "LOT_SIZE",
                    "minQty": "0.001",
                    "maxQty": "1000",
                    "stepSize": "0.001",
                },
                {
                    "filterType": "MARKET_LOT_SIZE",
                    "minQty": "0.001",
                    "maxQty": "120",
                    "stepSize": "0.001",
                },
                {"filterType": "MIN_NOTIONAL", "notional": "100"},
            ],
        },
        {"symbol": "HALTED", "status": "BREAK", "filters": []},
    ]
}


@pytest.fixture
def btc_filters() -> SymbolFilters:
    return SymbolFilters(
        symbol="BTCUSDT",
        min_qty=Decimal("0.001"),
        max_qty=Decimal("1000"),
        step_size=Decimal("0.001"),
        market_min_qty=Decimal("0.001"),
        market_max_qty=Decimal("120"),
        market_step_size=Decimal("0.001"),
        min_price=Decimal("556.80"),
        max_price=Decimal("4529764"),
        tick_size=Decimal("0.10"),
        min_notional=Decimal("100"),
    )
