import json
import logging

from app.core.logging import JSONLogFormatter, configure_logging, request_id_var


def test_json_log_formatter_includes_request_id_and_extra():
    formatter = JSONLogFormatter()
    token = request_id_var.set("req-123")
    try:
        record = logging.LogRecord(
            name="app.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="hello %s",
            args=("world",),
            exc_info=None,
        )
        record.custom_field = "value"
        output = json.loads(formatter.format(record))
    finally:
        request_id_var.reset(token)

    assert output["level"] == "INFO"
    assert output["logger"] == "app.test"
    assert output["message"] == "hello world"
    assert output["request_id"] == "req-123"
    assert output["custom_field"] == "value"
    assert "timestamp" in output


def test_configure_logging_sets_level():
    configure_logging("WARNING")
    logger = logging.getLogger("app")

    assert logger.level == logging.WARNING
    assert len(logger.handlers) == 1
    assert isinstance(logger.handlers[0].formatter, JSONLogFormatter)
