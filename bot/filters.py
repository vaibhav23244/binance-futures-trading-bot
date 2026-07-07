from dataclasses import dataclass
from decimal import Decimal

from bot.errors import ValidationError


@dataclass(frozen=True)
class SymbolFilters:
    """Parsed exchange filters for one symbol, used for pre-flight validation."""

    symbol: str
    min_qty: Decimal
    max_qty: Decimal
    step_size: Decimal
    market_min_qty: Decimal
    market_max_qty: Decimal
    market_step_size: Decimal
    min_price: Decimal
    max_price: Decimal
    tick_size: Decimal
    min_notional: Decimal

    def validate_quantity(self, quantity: Decimal, is_market_order: bool) -> None:
        if is_market_order:
            min_qty, max_qty, step = self.market_min_qty, self.market_max_qty, self.market_step_size
        else:
            min_qty, max_qty, step = self.min_qty, self.max_qty, self.step_size
        if quantity < min_qty:
            raise ValidationError(
                f"quantity {quantity} < minQty {min_qty} for {self.symbol}"
            )
        if quantity > max_qty:
            raise ValidationError(
                f"quantity {quantity} > maxQty {max_qty} for {self.symbol}"
            )
        if (quantity - min_qty) % step != 0:
            nearest = self.quantize_quantity(quantity, is_market_order)
            raise ValidationError(
                f"quantity {quantity} does not align to stepSize {step} for {self.symbol} "
                f"(nearest valid: {nearest})"
            )

    def validate_price(self, price: Decimal) -> None:
        if price < self.min_price:
            raise ValidationError(
                f"price {price} < minPrice {self.min_price} for {self.symbol}"
            )
        if price > self.max_price:
            raise ValidationError(
                f"price {price} > maxPrice {self.max_price} for {self.symbol}"
            )
        if (price - self.min_price) % self.tick_size != 0:
            nearest = price - ((price - self.min_price) % self.tick_size)
            raise ValidationError(
                f"price {price} does not align to tickSize {self.tick_size} for {self.symbol} "
                f"(nearest valid: {nearest})"
            )

    def validate_notional(self, quantity: Decimal, price: Decimal) -> None:
        notional = quantity * price
        if notional < self.min_notional:
            raise ValidationError(
                f"order notional {notional} USDT < minimum {self.min_notional} USDT "
                f"for {self.symbol} (increase quantity)"
            )

    def quantize_quantity(self, quantity: Decimal, is_market_order: bool = False) -> Decimal:
        step = self.market_step_size if is_market_order else self.step_size
        return (quantity // step) * step


def load_symbol_filters(exchange_info: dict, symbol: str) -> SymbolFilters:
    for entry in exchange_info["symbols"]:
        if entry["symbol"] == symbol:
            break
    else:
        raise ValidationError(f"unknown symbol {symbol} on Binance futures testnet")
    if entry["status"] != "TRADING":
        raise ValidationError(
            f"{symbol} is not currently trading (status {entry['status']})"
        )
    by_type = {f["filterType"]: f for f in entry["filters"]}
    lot = by_type["LOT_SIZE"]
    market_lot = by_type.get("MARKET_LOT_SIZE", lot)
    price_filter = by_type["PRICE_FILTER"]
    notional = by_type["MIN_NOTIONAL"]
    return SymbolFilters(
        symbol=symbol,
        min_qty=Decimal(lot["minQty"]),
        max_qty=Decimal(lot["maxQty"]),
        step_size=Decimal(lot["stepSize"]),
        market_min_qty=Decimal(market_lot["minQty"]),
        market_max_qty=Decimal(market_lot["maxQty"]),
        market_step_size=Decimal(market_lot["stepSize"]),
        min_price=Decimal(price_filter["minPrice"]),
        max_price=Decimal(price_filter["maxPrice"]),
        tick_size=Decimal(price_filter["tickSize"]),
        min_notional=Decimal(notional["notional"]),
    )
