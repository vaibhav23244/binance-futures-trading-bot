import hashlib
import hmac
import logging
import time
from decimal import Decimal
from urllib.parse import urlencode

import httpx

from bot.errors import BinanceAPIError, NetworkError

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://testnet.binancefuture.com"
RECV_WINDOW_MS = 5000


class BinanceFuturesClient:
    """Thin signed-REST wrapper for Binance USDT-M futures (testnet by default)."""

    def __init__(
        self,
        api_key: str,
        api_secret: str,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 10.0,
    ):
        self._api_secret = api_secret
        self._http = httpx.Client(
            base_url=base_url,
            headers={"X-MBX-APIKEY": api_key},
            timeout=timeout,
        )

    def sign(self, params: dict) -> str:
        """Return the urlencoded params with the HMAC-SHA256 signature appended last."""
        query = urlencode(params)
        signature = hmac.new(
            self._api_secret.encode(), query.encode(), hashlib.sha256
        ).hexdigest()
        return f"{query}&signature={signature}"

    def get_exchange_info(self) -> dict:
        return self._request("GET", "/fapi/v1/exchangeInfo", {}, signed=False)

    def get_ticker_price(self, symbol: str) -> Decimal:
        body = self._request(
            "GET", "/fapi/v1/ticker/price", {"symbol": symbol}, signed=False
        )
        return Decimal(body["price"])

    def place_order(self, params: dict) -> dict:
        return self._request("POST", "/fapi/v1/order", params, signed=True)

    def test_order(self, params: dict) -> dict:
        return self._request("POST", "/fapi/v1/order/test", params, signed=True)

    def query_order(self, symbol: str, order_id: int) -> dict:
        return self._request(
            "GET", "/fapi/v1/order", {"symbol": symbol, "orderId": order_id}, signed=True
        )

    def _request(self, method: str, path: str, params: dict, signed: bool) -> dict:
        if signed:
            params = {
                **params,
                "recvWindow": RECV_WINDOW_MS,
                "timestamp": int(time.time() * 1000),
            }
            url = f"{path}?{self.sign(params)}"
        else:
            url = f"{path}?{urlencode(params)}" if params else path
        # params never contains the secret or signature, so it is safe to log
        logger.info("request %s %s params=%s", method, path, params)
        try:
            response = self._http.request(method, url)
        except httpx.HTTPError as exc:
            logger.error("network failure on %s %s: %s", method, path, exc)
            raise NetworkError(f"could not reach {self._http.base_url}: {exc}") from exc
        try:
            body = response.json() if response.content else {}
        except ValueError:
            body = {}
        body_repr = repr(body)
        if len(body_repr) > 500:
            body_repr = body_repr[:500] + f"... ({len(body_repr)} chars total)"
        logger.info("response %s %s -> HTTP %s %s", method, path, response.status_code, body_repr)
        if response.is_success:
            return body
        error = BinanceAPIError(
            code=body.get("code", response.status_code),
            message=body.get("msg", response.text),
        )
        logger.error("API error on %s %s: %s", method, path, error)
        raise error
