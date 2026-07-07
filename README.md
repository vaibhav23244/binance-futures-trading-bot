# Binance Futures Testnet Trading Bot

A simplified trading bot CLI for **Binance Futures Testnet (USDT-M)**: MARKET,
LIMIT, and TWAP orders over raw signed REST (no `python-binance`), with
pre-flight validation against live exchange filters, a dry-run mode, and an
interactive wizard.

## Features

- **MARKET / LIMIT orders**, BUY and SELL, via `POST /fapi/v1/order`
- **TWAP** (bonus order type): splits a total quantity into timed market-order
  slices, reports per-slice fills and the weighted average price
- **Raw REST + HMAC-SHA256** request signing implemented from the official
  API docs — no exchange SDK
- **Pre-flight validation**: quantity/price/notional are checked against the
  symbol's live `exchangeInfo` filters (LOT_SIZE, MARKET_LOT_SIZE,
  PRICE_FILTER, MIN_NOTIONAL) *before* anything is sent, so you get
  "quantity 0.0001 < minQty 0.001 for BTCUSDT" instead of a cryptic `-1111`
- **`--dry-run`** on every command: local validation plus the exchange's
  `POST /fapi/v1/order/test` endpoint, zero side effects (TWAP dry-run
  validates the whole slice plan locally and sends the first slice to the
  test endpoint)
- **Interactive wizard**: run with no arguments for menus and prompts
- **Structured file logging** (`logs/trading_bot.log`): every request,
  response, and error, tagged with a per-command correlation id
- **Offline test suite**: 40+ pytest cases, all HTTP mocked

## Setup

```bash
git clone <this-repo> && cd trading-bot
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then paste your testnet API key/secret into .env
```

Get credentials at https://testnet.binancefuture.com (log in, then
API Key tab). Keys never leave your machine and are never logged.

## Usage

```bash
# Interactive wizard
python cli.py

# Market order
python cli.py market BTCUSDT BUY 0.002

# Limit order (GTC)
python cli.py limit BTCUSDT SELL 0.002 --price 120000.10

# TWAP: 0.01 BTC in 5 market slices over 60 seconds
python cli.py twap BTCUSDT BUY 0.01 --slices 5 --duration 60

# Dry run — validate locally + via the exchange test endpoint, execute nothing
python cli.py market BTCUSDT BUY 0.002 --dry-run
```

Exit codes: `0` success · `1` rejected by validation (nothing sent) ·
`2` exchange/network error.

## Architecture

```
cli.py            Typer commands + Rich wizard/output (UI only)
bot/orders.py     order construction → OrderResult
bot/twap.py       slice planning + timed execution (UI-free, callback-based)
bot/filters.py    pre-flight validation against exchangeInfo (Decimal-exact)
bot/client.py     signed REST client: HMAC-SHA256, error mapping
bot/errors.py     ValidationError / BinanceAPIError / NetworkError
bot/logging_config.py  file logging with correlation ids
```

Every user action gets a correlation id, printed as "Log id" and attached to
each related line in `logs/trading_bot.log` — grep it to trace one order
end-to-end.

## Tests

```bash
python -m pytest
```

All tests run offline: HTTP is mocked with `respx`, the signing
implementation is verified against the worked example in Binance's official
API documentation.

## Assumptions

- Base URL defaults to `https://testnet.binancefuture.com` as required by the
  task. Binance's current docs list the futures testnet REST host as
  `demo-fapi.binance.com`; both serve the same API, and the host is
  overridable via `BINANCE_BASE_URL`.
- `MIN_NOTIONAL` for market orders officially uses the mark price; the bot
  approximates with the last traded price for its pre-flight check (the
  exchange still enforces the real rule).
- LIMIT orders use `timeInForce=GTC`.
- One-way position mode (the testnet default) is assumed; `positionSide` is
  not sent.
- Quantities/prices are handled as `Decimal` end-to-end; step/tick alignment
  is validated rather than silently rounded — the CLI tells you the nearest
  valid value instead of trading a different amount than you asked for.
- The demo testnet sometimes omits avgPrice in the immediate order response
  despite newOrderRespType=RESULT; when that happens the bot fetches the
  fill price via a follow-up order query.

## Sample logs

`logs/trading_bot.log` is committed with real testnet runs of one MARKET
order, one LIMIT order, and one TWAP execution, as required by the task.
