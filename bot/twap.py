import logging
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Callable

from bot import orders
from bot.errors import TradingBotError, ValidationError
from bot.filters import SymbolFilters
from bot.orders import OrderResult

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TwapSlice:
    index: int  # 1-based
    quantity: Decimal
    offset_seconds: float


@dataclass
class TwapReport:
    planned: list[TwapSlice]
    results: list[OrderResult] = field(default_factory=list)
    error: TradingBotError | None = None

    @property
    def total_executed(self) -> Decimal:
        return sum(
            (Decimal(r.executed_qty) for r in self.results if r.order_id is not None),
            Decimal("0"),
        )

    @property
    def average_price(self) -> Decimal | None:
        fills = [
            (Decimal(r.executed_qty), Decimal(r.avg_price))
            for r in self.results
            if r.order_id is not None and Decimal(r.executed_qty) > 0
        ]
        total = sum((qty for qty, _ in fills), Decimal("0"))
        if total == 0:
            return None
        return sum((qty * price for qty, price in fills), Decimal("0")) / total


def plan_slices(
    total_quantity: Decimal,
    num_slices: int,
    duration_seconds: float,
    filters: SymbolFilters,
) -> list[TwapSlice]:
    if num_slices < 2:
        raise ValidationError("TWAP needs at least 2 slices")
    if duration_seconds <= 0:
        raise ValidationError("TWAP duration must be positive")
    step = filters.market_step_size
    if total_quantity % step != 0:
        raise ValidationError(
            f"total quantity {total_quantity} does not align to stepSize {step} "
            f"for {filters.symbol}"
        )
    base = filters.quantize_quantity(total_quantity / num_slices, is_market_order=True)
    if base < filters.market_min_qty:
        raise ValidationError(
            f"total quantity {total_quantity} is too small to split into {num_slices} "
            f"slices of at least {filters.market_min_qty} {filters.symbol}"
        )
    last = total_quantity - base * (num_slices - 1)
    quantities = [base] * (num_slices - 1) + [last]
    interval = duration_seconds / num_slices
    return [
        TwapSlice(index=i + 1, quantity=qty, offset_seconds=i * interval)
        for i, qty in enumerate(quantities)
    ]


def execute_twap(
    client,
    filters: SymbolFilters,
    symbol: str,
    side: str,
    total_quantity: Decimal,
    num_slices: int,
    duration_seconds: float,
    dry_run: bool = False,
    on_slice: Callable[[TwapSlice, OrderResult], None] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> TwapReport:
    slices = plan_slices(total_quantity, num_slices, duration_seconds, filters)
    for planned_slice in slices:
        filters.validate_quantity(planned_slice.quantity, is_market_order=True)
    report = TwapReport(planned=slices)
    logger.info(
        "TWAP start: %s %s total=%s slices=%d duration=%ss dry_run=%s",
        side, symbol, total_quantity, num_slices, duration_seconds, dry_run,
    )
    if dry_run:
        result = orders.place_market(
            client, filters, symbol, side, slices[0].quantity, dry_run=True
        )
        report.results.append(result)
        if on_slice:
            on_slice(slices[0], result)
        return report
    interval = duration_seconds / num_slices
    for planned_slice in slices:
        if planned_slice.index > 1:
            sleep_fn(interval)
        try:
            result = orders.place_market(
                client, filters, symbol, side, planned_slice.quantity
            )
        except TradingBotError as exc:
            logger.error(
                "TWAP aborted at slice %d/%d: %s", planned_slice.index, len(slices), exc
            )
            report.error = exc
            break
        report.results.append(result)
        if on_slice:
            on_slice(planned_slice, result)
    logger.info(
        "TWAP done: executed=%s avg_price=%s slices_filled=%d/%d",
        report.total_executed, report.average_price, len(report.results), len(slices),
    )
    return report
