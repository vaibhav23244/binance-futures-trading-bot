import os
import tempfile

# Keep test runs from writing into the committed deliverable logs/trading_bot.log.
# Must be set before bot.logging_config is imported.
os.environ.setdefault(
    "TRADING_BOT_LOG_FILE",
    os.path.join(tempfile.mkdtemp(prefix="trading-bot-tests-"), "trading_bot.log"),
)
