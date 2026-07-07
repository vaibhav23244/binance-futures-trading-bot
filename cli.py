import logging
import os
from decimal import Decimal, InvalidOperation

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.progress import BarColumn, Progress, TaskProgressColumn, TextColumn
from rich.prompt import Confirm, Prompt
from rich.table import Table

from bot import orders, twap
from bot.client import DEFAULT_BASE_URL, BinanceFuturesClient
from bot.errors import BinanceAPIError, NetworkError, ValidationError
from bot.filters import load_symbol_filters
from bot.logging_config import new_correlation_id, setup_logging

app = typer.Typer(
    help="Simplified trading bot for Binance Futures Testnet (USDT-M).",
    add_completion=False,
)
console = Console()
logger = logging.getLogger("bot.cli")

SIDES = ("BUY", "SELL")


@app.callback(invoke_without_command=True)
def main(ctx: typer.Context):
    """Run a subcommand, or start the interactive wizard when called bare."""
    setup_logging()
    load_dotenv()
    if ctx.invoked_subcommand is None:
        run_wizard()


@app.command()
def market(
    symbol: str = typer.Argument(..., help="e.g. BTCUSDT"),
    side: str = typer.Argument(..., help="BUY or SELL"),
    quantity: str = typer.Argument(..., help="base-asset quantity, e.g. 0.002"),
    dry_run: bool = typer.Option(False, "--dry-run", help="validate only; no order placed"),
):
    """Place a MARKET order."""
    _run_order("MARKET", symbol.upper(), _parse_side(side),
               _parse_decimal(quantity, "quantity"), None, dry_run)


@app.command()
def limit(
    symbol: str = typer.Argument(..., help="e.g. BTCUSDT"),
    side: str = typer.Argument(..., help="BUY or SELL"),
    quantity: str = typer.Argument(..., help="base-asset quantity, e.g. 0.002"),
    price: str = typer.Option(None, "--price", help="limit price (required)"),
    dry_run: bool = typer.Option(False, "--dry-run", help="validate only; no order placed"),
):
    """Place a LIMIT (GTC) order."""
    parsed_side = _parse_side(side)
    parsed_qty = _parse_decimal(quantity, "quantity")
    if price is None:
        console.print("[red]✗ LIMIT orders require --price[/red]")
        raise typer.Exit(code=1)
    _run_order("LIMIT", symbol.upper(), parsed_side, parsed_qty,
               _parse_decimal(price, "price"), dry_run)


@app.command("twap")
def twap_command(
    symbol: str = typer.Argument(..., help="e.g. BTCUSDT"),
    side: str = typer.Argument(..., help="BUY or SELL"),
    quantity: str = typer.Argument(..., help="TOTAL quantity to execute"),
    slices: int = typer.Option(5, "--slices", help="number of market-order slices"),
    duration: float = typer.Option(60.0, "--duration", help="total duration in seconds"),
    dry_run: bool = typer.Option(False, "--dry-run", help="show slice plan; test first slice only"),
):
    """Execute a TWAP: total quantity split into timed MARKET slices."""
    _run_twap(symbol.upper(), _parse_side(side), _parse_decimal(quantity, "quantity"),
              slices, duration, dry_run)


def _parse_side(value: str) -> str:
    side = value.upper()
    if side not in SIDES:
        console.print(f"[red]✗ Invalid side {value!r} — use BUY or SELL[/red]")
        raise typer.Exit(code=1)
    return side


def _parse_decimal(value: str, name: str) -> Decimal:
    try:
        number = Decimal(value)
    except InvalidOperation:
        number = None
    if number is None or not number.is_finite() or number <= 0:
        console.print(f"[red]✗ Invalid {name} {value!r} — must be a positive number[/red]")
        raise typer.Exit(code=1)
    return number


def _build_client() -> BinanceFuturesClient:
    api_key = os.environ.get("BINANCE_API_KEY")
    api_secret = os.environ.get("BINANCE_API_SECRET")
    if not api_key or not api_secret:
        console.print(
            "[red]✗ Set BINANCE_API_KEY and BINANCE_API_SECRET "
            "(copy .env.example to .env).[/red]"
        )
        raise typer.Exit(code=1)
    return BinanceFuturesClient(
        api_key, api_secret,
        base_url=os.environ.get("BINANCE_BASE_URL", DEFAULT_BASE_URL),
    )


def _run_order(order_type, symbol, side, quantity, price, dry_run):
    corr_id = new_correlation_id()
    logger.info("command: %s %s %s qty=%s price=%s dry_run=%s",
                order_type, symbol, side, quantity, price, dry_run)
    _print_request_summary(order_type, symbol, side, quantity, price, dry_run, corr_id)
    client = _build_client()
    try:
        filters = load_symbol_filters(client.get_exchange_info(), symbol)
        if order_type == "MARKET":
            result = orders.place_market(client, filters, symbol, side, quantity, dry_run)
        else:
            result = orders.place_limit(client, filters, symbol, side, quantity, price, dry_run)
    except ValidationError as exc:
        console.print(f"[red]✗ Rejected before sending:[/red] {exc}")
        raise typer.Exit(code=1)
    except (BinanceAPIError, NetworkError) as exc:
        console.print(f"[red]✗ Order failed:[/red] {exc}")
        raise typer.Exit(code=2)
    _print_result(result, dry_run)


def _run_twap(symbol, side, quantity, num_slices, duration, dry_run):
    corr_id = new_correlation_id()
    logger.info("command: TWAP %s %s total=%s slices=%s duration=%ss dry_run=%s",
                symbol, side, quantity, num_slices, duration, dry_run)
    client = _build_client()
    try:
        filters = load_symbol_filters(client.get_exchange_info(), symbol)
        plan = twap.plan_slices(quantity, num_slices, duration, filters)
        _print_twap_plan(plan, symbol, side, duration, dry_run, corr_id)
        if dry_run:
            twap.execute_twap(client, filters, symbol, side, quantity,
                              num_slices, duration, dry_run=True)
            console.print(Panel(
                "[yellow]DRY RUN — slice plan validated; first slice accepted by "
                "exchange test endpoint; nothing was executed[/yellow]",
                border_style="yellow",
            ))
            return
        with Progress(
            TextColumn("[progress.description]{task.description}"),
            BarColumn(), TaskProgressColumn(), console=console,
        ) as progress:
            task = progress.add_task(f"TWAP {side} {symbol}", total=len(plan))

            def on_slice(planned_slice, result):
                progress.advance(task)
                progress.console.print(
                    f"  slice {planned_slice.index}/{len(plan)}: {result.status} "
                    f"qty={result.executed_qty} avg={result.avg_price}"
                )

            report = twap.execute_twap(client, filters, symbol, side, quantity,
                                       num_slices, duration, on_slice=on_slice)
    except ValidationError as exc:
        console.print(f"[red]✗ Rejected before sending:[/red] {exc}")
        raise typer.Exit(code=1)
    except (BinanceAPIError, NetworkError) as exc:
        console.print(f"[red]✗ TWAP failed:[/red] {exc}")
        raise typer.Exit(code=2)
    _print_twap_summary(report)
    if report.error is not None:
        console.print(f"[red]✗ TWAP aborted:[/red] {report.error}")
        raise typer.Exit(code=2)
    console.print("[green]✓ TWAP completed[/green]")


def _print_request_summary(order_type, symbol, side, quantity, price, dry_run, corr_id):
    table = Table(show_header=False, box=None)
    table.add_row("Symbol", symbol)
    table.add_row("Side", side)
    table.add_row("Type", order_type)
    table.add_row("Quantity", str(quantity))
    if price is not None:
        table.add_row("Price", str(price))
    table.add_row("Log id", corr_id)
    title = "Order request" + (" — DRY RUN" if dry_run else "")
    console.print(Panel(table, title=title,
                        border_style="yellow" if dry_run else "cyan"))


def _print_result(result, dry_run):
    if dry_run:
        console.print(Panel(
            "[yellow]DRY RUN — passed local filter validation and the exchange "
            "order/test endpoint; nothing was executed[/yellow]",
            border_style="yellow",
        ))
        return
    table = Table(title="Order response")
    table.add_column("orderId")
    table.add_column("status")
    table.add_column("executedQty")
    table.add_column("avgPrice")
    table.add_row(str(result.order_id), result.status,
                  result.executed_qty, result.avg_price)
    console.print(table)
    console.print("[green]✓ Order placed successfully[/green]")


def _print_twap_plan(plan, symbol, side, duration, dry_run, corr_id):
    table = Table(title=f"TWAP plan — {side} {symbol} over {duration:g}s"
                        + (" — DRY RUN" if dry_run else ""))
    table.add_column("slice")
    table.add_column("at +seconds")
    table.add_column("quantity")
    for planned_slice in plan:
        table.add_row(str(planned_slice.index), f"{planned_slice.offset_seconds:g}",
                      str(planned_slice.quantity))
    console.print(table)
    console.print(f"Log id: {corr_id}")


def _print_twap_summary(report):
    table = Table(title="TWAP summary")
    table.add_column("slices filled")
    table.add_column("total executed")
    table.add_column("avg price")
    avg = report.average_price
    table.add_row(f"{len(report.results)}/{len(report.planned)}",
                  str(report.total_executed), f"{avg:.2f}" if avg is not None else "-")
    console.print(table)


def _prompt_decimal(label: str) -> Decimal:
    while True:
        raw = Prompt.ask(label)
        try:
            number = Decimal(raw)
        except InvalidOperation:
            number = None
        if number is not None and number.is_finite() and number > 0:
            return number
        console.print(f"[red]{raw!r} is not a positive number — try again[/red]")


def _prompt_number(label: str, caster, default: str):
    while True:
        raw = Prompt.ask(label, default=default)
        try:
            value = caster(raw)
        except ValueError:
            value = None
        if value is not None and value > 0:
            return value
        console.print(f"[red]{raw!r} is not a valid positive number — try again[/red]")


def run_wizard():
    console.print(Panel(
        "Binance Futures Testnet — interactive mode\n"
        "Orders go to the [bold]testnet[/bold] only. Dry-run validates without executing.",
        border_style="cyan",
    ))
    order_type = Prompt.ask("Order type", choices=["market", "limit", "twap"],
                            default="market")
    symbol = Prompt.ask("Symbol", default="BTCUSDT").upper()
    side = Prompt.ask("Side", choices=["BUY", "SELL"])
    quantity = _prompt_decimal("Quantity" if order_type != "twap" else "Total quantity")
    if order_type == "twap":
        slices = _prompt_number("Number of slices", int, "5")
        duration = _prompt_number("Duration in seconds", float, "60")
        dry_run = Confirm.ask("Dry run (validate only, nothing executed)?", default=True)
        _run_twap(symbol, side, quantity, slices, duration, dry_run)
        return
    price = _prompt_decimal("Limit price") if order_type == "limit" else None
    dry_run = Confirm.ask("Dry run (validate only, nothing executed)?", default=True)
    _run_order(order_type.upper(), symbol, side, quantity, price, dry_run)


if __name__ == "__main__":
    app()
