import logging
import os
import uuid
from contextvars import ContextVar
from pathlib import Path

LOG_FILE = Path(os.environ.get("TRADING_BOT_LOG_FILE", "logs/trading_bot.log"))

_correlation_id: ContextVar[str] = ContextVar("correlation_id", default="-")


def new_correlation_id() -> str:
    """Start a new correlation id; it tags every log line until the next call."""
    corr_id = uuid.uuid4().hex[:8]
    _correlation_id.set(corr_id)
    return corr_id


class _CorrelationIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.corr_id = _correlation_id.get()
        return True


def setup_logging(log_file: Path = LOG_FILE) -> None:
    bot_logger = logging.getLogger("bot")
    if bot_logger.handlers:
        return
    log_file.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(log_file, encoding="utf-8")
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s [%(corr_id)s] %(name)s: %(message)s")
    )
    handler.addFilter(_CorrelationIdFilter())
    bot_logger.setLevel(logging.INFO)
    bot_logger.addHandler(handler)
