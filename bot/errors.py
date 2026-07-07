class TradingBotError(Exception):
    """Base for all trading bot failures."""


class ValidationError(TradingBotError):
    """Input rejected before any order was sent."""


class NetworkError(TradingBotError):
    """Could not reach the exchange."""


class BinanceAPIError(TradingBotError):
    """Binance rejected the request."""

    HINTS = {
        -1021: "local clock out of sync with server, or recvWindow too small",
        -1111: "quantity/price precision exceeds what the symbol allows",
        -1121: "symbol does not exist on futures testnet",
        -2015: "check API key, IP restrictions, and futures permissions",
        -2019: "insufficient margin in the testnet wallet",
        -4164: "order notional is below the symbol minimum",
    }

    def __init__(self, code: int, message: str):
        self.code = code
        self.message = message
        hint = self.HINTS.get(code)
        text = f"Binance error {code}: {message}"
        if hint:
            text += f" ({hint})"
        super().__init__(text)
