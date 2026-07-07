from decimal import Decimal

import pytest
import respx

from bot.client import BinanceFuturesClient
from bot.errors import ValidationError
from bot.orders import DRY_RUN_STATUS, place_limit, place_market


def make_client() -> BinanceFuturesClient:
    return BinanceFuturesClient(api_key="k", api_secret="s")


def mock_ticker(price: str = "50000.00"):
    return respx.get(url__regex=r".*/fapi/v1/ticker/price.*").respond(
        json={"symbol": "BTCUSDT", "price": price}
    )


@respx.mock
def test_market_order_sends_expected_params(btc_filters):
    mock_ticker()
    route = respx.post(url__regex=r".*/fapi/v1/order\?.*").respond(
        json={"orderId": 42, "status": "FILLED", "executedQty": "0.002", "avgPrice": "50001.0"}
    )
    result = place_market(make_client(), btc_filters, "BTCUSDT", "BUY", Decimal("0.002"))
    query = str(route.calls.last.request.url.query, "utf-8")
    assert "symbol=BTCUSDT" in query
    assert "side=BUY" in query
    assert "type=MARKET" in query
    assert "quantity=0.002" in query
    assert "newOrderRespType=RESULT" in query
    assert result.order_id == 42
    assert result.status == "FILLED"
    assert result.executed_qty == "0.002"
    assert result.avg_price == "50001.0"


@respx.mock
def test_limit_order_sends_price_and_gtc(btc_filters):
    route = respx.post(url__regex=r".*/fapi/v1/order\?.*").respond(
        json={"orderId": 7, "status": "NEW", "executedQty": "0", "avgPrice": "0.00"}
    )
    result = place_limit(
        make_client(), btc_filters, "BTCUSDT", "SELL", Decimal("0.002"), Decimal("60000.10")
    )
    query = str(route.calls.last.request.url.query, "utf-8")
    assert "type=LIMIT" in query
    assert "timeInForce=GTC" in query
    assert "price=60000.10" in query
    assert result.order_id == 7
    assert result.status == "NEW"


@respx.mock
def test_market_rejects_bad_quantity_before_any_order_call(btc_filters):
    order_route = respx.post(url__regex=r".*/fapi/v1/order.*").respond(json={})
    with pytest.raises(ValidationError):
        place_market(make_client(), btc_filters, "BTCUSDT", "BUY", Decimal("0.0001"))
    assert not order_route.called


@respx.mock
def test_market_rejects_low_notional_using_ticker_price(btc_filters):
    mock_ticker(price="50000.00")
    order_route = respx.post(url__regex=r".*/fapi/v1/order.*").respond(json={})
    with pytest.raises(ValidationError, match="notional"):
        place_market(make_client(), btc_filters, "BTCUSDT", "BUY", Decimal("0.001"))
    assert not order_route.called


@respx.mock
def test_market_order_backfills_avg_price_when_response_omits_it(btc_filters):
    mock_ticker()
    respx.post(url__regex=r".*/fapi/v1/order\?.*").respond(
        json={"orderId": 42, "status": "FILLED", "executedQty": "0.002"}
    )
    query_route = respx.get(url__regex=r".*/fapi/v1/order\?.*orderId.*").respond(
        json={
            "orderId": 42,
            "status": "FILLED",
            "executedQty": "0.002",
            "avgPrice": "50001.0",
        }
    )
    result = place_market(make_client(), btc_filters, "BTCUSDT", "BUY", Decimal("0.002"))
    assert query_route.called
    assert result.avg_price == "50001.0"
    assert result.executed_qty == "0.002"


@respx.mock
def test_market_order_skips_query_when_avg_price_present(btc_filters):
    mock_ticker()
    respx.post(url__regex=r".*/fapi/v1/order\?.*").respond(
        json={"orderId": 42, "status": "FILLED", "executedQty": "0.002", "avgPrice": "50001.0"}
    )
    query_route = respx.get(url__regex=r".*/fapi/v1/order\?.*orderId.*").respond(
        json={"orderId": 42, "status": "FILLED", "executedQty": "0.002", "avgPrice": "999999"}
    )
    result = place_market(make_client(), btc_filters, "BTCUSDT", "BUY", Decimal("0.002"))
    assert not query_route.called
    assert result.avg_price == "50001.0"


@respx.mock
def test_dry_run_hits_test_endpoint_only(btc_filters):
    mock_ticker()
    test_route = respx.post(url__regex=r".*/fapi/v1/order/test\?.*").respond(json={})
    real_route = respx.post(url__regex=r".*/fapi/v1/order\?(?!.*test).*").respond(json={})
    result = place_market(
        make_client(), btc_filters, "BTCUSDT", "BUY", Decimal("0.002"), dry_run=True
    )
    assert test_route.called
    assert not real_route.called
    assert result.order_id is None
    assert result.status == DRY_RUN_STATUS
