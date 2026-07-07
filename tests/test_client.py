import logging
from decimal import Decimal

import httpx
import pytest
import respx

from bot.client import DEFAULT_BASE_URL, BinanceFuturesClient
from bot.errors import BinanceAPIError, NetworkError

# Official HMAC example from Binance API docs
DOCS_SECRET = "NhqPtmdSJYdKjVHjA7PZj4Mge3R5YNiP1e3UZjInClVN65XAbvqqM6A7H5fATj0j"
DOCS_QUERY = (
    "symbol=LTCBTC&side=BUY&type=LIMIT&timeInForce=GTC"
    "&quantity=1&price=0.1&recvWindow=5000&timestamp=1499827319559"
)
DOCS_SIGNATURE = "c8db56825ae71d6d79447849e617115f4a920fa2acdcab2b053c4b2838bd6b71"


def make_client() -> BinanceFuturesClient:
    return BinanceFuturesClient(api_key="test-key", api_secret="test-secret")


def test_signature_matches_binance_docs_vector():
    client = BinanceFuturesClient(api_key="k", api_secret=DOCS_SECRET)
    params = {
        "symbol": "LTCBTC",
        "side": "BUY",
        "type": "LIMIT",
        "timeInForce": "GTC",
        "quantity": 1,
        "price": "0.1",
        "recvWindow": 5000,
        "timestamp": 1499827319559,
    }
    assert client.sign(params) == f"{DOCS_QUERY}&signature={DOCS_SIGNATURE}"


@respx.mock
def test_signed_post_includes_timestamp_recvwindow_and_api_key_header():
    route = respx.post(url__regex=r".*/fapi/v1/order\?.*").respond(
        json={"orderId": 1, "status": "NEW"}
    )
    make_client().place_order({"symbol": "BTCUSDT", "side": "BUY", "type": "MARKET"})
    request = route.calls.last.request
    assert request.headers["X-MBX-APIKEY"] == "test-key"
    query = str(request.url.query, "utf-8")
    assert "timestamp=" in query
    assert "recvWindow=5000" in query
    assert "&signature=" in query


@respx.mock
def test_api_error_mapped_with_code_and_message():
    respx.post(url__regex=r".*/fapi/v1/order\?.*").respond(
        status_code=400, json={"code": -2019, "msg": "Margin is insufficient."}
    )
    with pytest.raises(BinanceAPIError) as excinfo:
        make_client().place_order({"symbol": "BTCUSDT", "side": "BUY", "type": "MARKET"})
    assert excinfo.value.code == -2019
    assert "Margin is insufficient." in str(excinfo.value)


@respx.mock
def test_network_failure_raises_network_error():
    respx.get(url__regex=r".*/fapi/v1/exchangeInfo.*").mock(
        side_effect=httpx.ConnectError("boom")
    )
    with pytest.raises(NetworkError):
        make_client().get_exchange_info()


@respx.mock
def test_get_ticker_price_returns_decimal():
    respx.get(url__regex=r".*/fapi/v1/ticker/price.*").respond(
        json={"symbol": "BTCUSDT", "price": "50000.10"}
    )
    assert make_client().get_ticker_price("BTCUSDT") == Decimal("50000.10")


@respx.mock
def test_test_order_hits_test_endpoint():
    route = respx.post(url__regex=r".*/fapi/v1/order/test\?.*").respond(json={})
    make_client().test_order({"symbol": "BTCUSDT", "side": "BUY", "type": "MARKET"})
    assert route.called


@respx.mock
def test_non_json_error_body_still_maps_to_api_error():
    respx.post(url__regex=r".*/fapi/v1/order\?.*").respond(
        status_code=502, content=b"<html>Bad Gateway</html>", content_type="text/html"
    )
    with pytest.raises(BinanceAPIError) as excinfo:
        make_client().place_order({"symbol": "BTCUSDT", "side": "BUY", "type": "MARKET"})
    assert excinfo.value.code == 502
    assert "Bad Gateway" in str(excinfo.value)


@respx.mock
def test_large_response_body_truncated_in_log(caplog):
    large_body = {"symbols": [{"symbol": f"S{i}"} for i in range(2000)]}
    respx.get(url__regex=r".*/fapi/v1/exchangeInfo.*").respond(json=large_body)
    with caplog.at_level(logging.INFO, logger="bot"):
        make_client().get_exchange_info()
    messages = [record.getMessage() for record in caplog.records]
    assert all(len(message) <= 700 for message in messages)
    assert any("chars total" in message for message in messages)
