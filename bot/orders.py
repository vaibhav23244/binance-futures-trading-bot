import logging
from dataclasses import dataclass
from decimal import Decimal

from bot.client import BinanceFuturesClient
from bot.filters import SymbolFilters

logger = logging.getLogger(__name__)

DRY_RUN_STATUS = "DRY_RUN_OK"


@dataclass
class OrderResult:
    order_id: int | None
    status: str
    executed_qty: str
    avg_price: str
    raw: dict


def place_market(
    client: BinanceFuturesClient,
    filters: SymbolFilters,
    symbol: str,
    side: str,
    quantity: Decimal,
    dry_run: bool = False,
) -> OrderResult:
    filters.validate_quantity(quantity, is_market_order=True)
    # MIN_NOTIONAL uses mark price for market orders; last price is a close proxy
    reference_price = client.get_ticker_price(symbol)
    filters.validate_notional(quantity, reference_price)
    params = {
        "symbol": symbol,
        "side": side,
        "type": "MARKET",
        "quantity": format(quantity, "f"),
        "newOrderRespType": "RESULT",
    }
    return _submit(client, params, dry_run)


def place_limit(
    client: BinanceFuturesClient,
    filters: SymbolFilters,
    symbol: str,
    side: str,
    quantity: Decimal,
    price: Decimal,
    dry_run: bool = False,
) -> OrderResult:
    filters.validate_quantity(quantity, is_market_order=False)
    filters.validate_price(price)
    filters.validate_notional(quantity, price)
    params = {
        "symbol": symbol,
        "side": side,
        "type": "LIMIT",
        "timeInForce": "GTC",
        "quantity": format(quantity, "f"),
        "price": format(price, "f"),
        "newOrderRespType": "RESULT",
    }
    return _submit(client, params, dry_run)


def _submit(client: BinanceFuturesClient, params: dict, dry_run: bool) -> OrderResult:
    logger.info("submitting order params=%s dry_run=%s", params, dry_run)
    if dry_run:
        raw = client.test_order(params)
        result = OrderResult(
            order_id=None, status=DRY_RUN_STATUS, executed_qty="0", avg_price="-", raw=raw
        )
    else:
        raw = client.place_order(params)
        result = OrderResult(
            order_id=raw.get("orderId"),
            status=raw.get("status", "UNKNOWN"),
            executed_qty=raw.get("executedQty", "0"),
            avg_price=raw.get("avgPrice", "-"),
            raw=raw,
        )
    logger.info("order outcome: %s", result)
    return result
