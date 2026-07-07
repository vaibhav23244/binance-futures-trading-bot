import pytest
import respx
from typer.testing import CliRunner

from cli import app
from tests.conftest import EXCHANGE_INFO

runner = CliRunner()


@pytest.fixture
def api_env(monkeypatch):
    monkeypatch.setenv("BINANCE_API_KEY", "test-key")
    monkeypatch.setenv("BINANCE_API_SECRET", "test-secret")


def test_limit_requires_price():
    result = runner.invoke(app, ["limit", "BTCUSDT", "BUY", "0.002"])
    assert result.exit_code == 1
    assert "require --price" in result.output


def test_invalid_side_rejected():
    result = runner.invoke(app, ["market", "BTCUSDT", "HOLD", "0.002"])
    assert result.exit_code == 1
    assert "Invalid side" in result.output


def test_invalid_quantity_rejected():
    result = runner.invoke(app, ["market", "BTCUSDT", "BUY", "banana"])
    assert result.exit_code == 1
    assert "Invalid quantity" in result.output


def test_non_positive_quantity_rejected():
    result = runner.invoke(app, ["market", "BTCUSDT", "BUY", "0"])
    assert result.exit_code == 1
    assert "Invalid quantity" in result.output


def test_nan_quantity_rejected():
    result = runner.invoke(app, ["market", "BTCUSDT", "BUY", "nan"])
    assert result.exit_code == 1
    assert "Invalid quantity" in result.output


def test_infinite_quantity_rejected():
    result = runner.invoke(app, ["market", "BTCUSDT", "BUY", "inf"])
    assert result.exit_code == 1
    assert "Invalid quantity" in result.output


def test_missing_credentials_reported(monkeypatch):
    monkeypatch.delenv("BINANCE_API_KEY", raising=False)
    monkeypatch.delenv("BINANCE_API_SECRET", raising=False)
    # a developer's real .env must not leak into this test via load_dotenv
    monkeypatch.setattr("cli.load_dotenv", lambda: None)
    result = runner.invoke(app, ["market", "BTCUSDT", "BUY", "0.002"])
    assert result.exit_code == 1
    assert "BINANCE_API_KEY" in result.output


@respx.mock
def test_market_dry_run_end_to_end(api_env):
    respx.get(url__regex=r".*/fapi/v1/exchangeInfo.*").respond(json=EXCHANGE_INFO)
    respx.get(url__regex=r".*/fapi/v1/ticker/price.*").respond(
        json={"symbol": "BTCUSDT", "price": "50000.00"}
    )
    respx.post(url__regex=r".*/fapi/v1/order/test\?.*").respond(json={})
    result = runner.invoke(app, ["market", "BTCUSDT", "BUY", "0.002", "--dry-run"])
    assert result.exit_code == 0
    assert "DRY RUN" in result.output


@respx.mock
def test_limit_order_success_output(api_env):
    respx.get(url__regex=r".*/fapi/v1/exchangeInfo.*").respond(json=EXCHANGE_INFO)
    respx.post(url__regex=r".*/fapi/v1/order\?.*").respond(
        json={"orderId": 123, "status": "NEW", "executedQty": "0", "avgPrice": "0.00"}
    )
    result = runner.invoke(
        app, ["limit", "BTCUSDT", "SELL", "0.002", "--price", "60000.10"]
    )
    assert result.exit_code == 0
    assert "123" in result.output
    assert "NEW" in result.output
    assert "placed successfully" in result.output


@respx.mock
def test_validation_failure_exits_1_without_order(api_env):
    respx.get(url__regex=r".*/fapi/v1/exchangeInfo.*").respond(json=EXCHANGE_INFO)
    order_route = respx.post(url__regex=r".*/fapi/v1/order.*").respond(json={})
    result = runner.invoke(
        app, ["limit", "BTCUSDT", "BUY", "0.0015", "--price", "50000.10"]
    )
    assert result.exit_code == 1
    assert "stepSize" in result.output
    assert not order_route.called


@respx.mock
def test_api_error_exits_2_with_message(api_env):
    respx.get(url__regex=r".*/fapi/v1/exchangeInfo.*").respond(json=EXCHANGE_INFO)
    respx.post(url__regex=r".*/fapi/v1/order\?.*").respond(
        status_code=400, json={"code": -2019, "msg": "Margin is insufficient."}
    )
    result = runner.invoke(
        app, ["limit", "BTCUSDT", "BUY", "0.002", "--price", "50000.10"]
    )
    assert result.exit_code == 2
    assert "-2019" in result.output or "Margin is insufficient" in result.output


@respx.mock
def test_wizard_market_dry_run_flow(api_env):
    respx.get(url__regex=r".*/fapi/v1/exchangeInfo.*").respond(json=EXCHANGE_INFO)
    respx.get(url__regex=r".*/fapi/v1/ticker/price.*").respond(
        json={"symbol": "BTCUSDT", "price": "50000.00"}
    )
    respx.post(url__regex=r".*/fapi/v1/order/test\?.*").respond(json={})
    # order type, symbol, side, quantity, dry-run confirm
    result = runner.invoke(app, [], input="market\nBTCUSDT\nBUY\n0.002\ny\n")
    assert result.exit_code == 0
    assert "DRY RUN" in result.output


@respx.mock
def test_wizard_twap_retries_on_invalid_slices(api_env):
    respx.get(url__regex=r".*/fapi/v1/exchangeInfo.*").respond(json=EXCHANGE_INFO)
    respx.get(url__regex=r".*/fapi/v1/ticker/price.*").respond(
        json={"symbol": "BTCUSDT", "price": "50000.00"}
    )
    respx.post(url__regex=r".*/fapi/v1/order/test\?.*").respond(json={})
    # order type, symbol, side, quantity, slices (invalid then valid), duration, dry-run confirm
    result = runner.invoke(
        app, [], input="twap\nBTCUSDT\nBUY\n0.004\nabc\n2\n10\ny\n"
    )
    assert result.exit_code == 0
    assert "try again" in result.output
