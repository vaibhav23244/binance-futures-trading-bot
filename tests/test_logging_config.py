import logging

from bot.logging_config import new_correlation_id, setup_logging


def test_log_lines_carry_correlation_id(tmp_path):
    # setup_logging is idempotent per process; clear handlers so this test
    # controls the log file regardless of test order
    bot_logger = logging.getLogger("bot")
    for handler in list(bot_logger.handlers):
        bot_logger.removeHandler(handler)
    log_file = tmp_path / "test.log"
    setup_logging(log_file)
    corr_id = new_correlation_id()
    logging.getLogger("bot.test").info("hello order")
    for handler in logging.getLogger("bot").handlers:
        handler.flush()
    content = log_file.read_text()
    assert "hello order" in content
    assert corr_id in content
    assert "INFO" in content
