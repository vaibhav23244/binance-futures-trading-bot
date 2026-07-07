from bot.errors import BinanceAPIError, NetworkError, TradingBotError, ValidationError


def test_hierarchy():
    assert issubclass(ValidationError, TradingBotError)
    assert issubclass(NetworkError, TradingBotError)
    assert issubclass(BinanceAPIError, TradingBotError)


def test_api_error_includes_hint_for_known_code():
    err = BinanceAPIError(code=-2019, message="Margin is insufficient.")
    assert err.code == -2019
    assert "Margin is insufficient." in str(err)
    assert "(insufficient margin" in str(err)


def test_api_error_without_hint():
    err = BinanceAPIError(code=-9999, message="whatever")
    assert str(err) == "Binance error -9999: whatever"
