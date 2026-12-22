import json
import logging

from app.core.logging import JsonFormatter, RequestIdFilter, TextFormatter, request_id_var


def _make_record(message: str, **extra: object) -> logging.LogRecord:
    record = logging.makeLogRecord(
        {"name": "app.test", "levelname": "INFO", "levelno": logging.INFO, "msg": message, **extra}
    )
    token = request_id_var.set("req-123")
    try:
        RequestIdFilter().filter(record)
    finally:
        request_id_var.reset(token)
    return record


def test_json_formatter_emits_one_json_object_with_context() -> None:
    line = JsonFormatter().format(_make_record("order placed", order_id=42))
    payload = json.loads(line)

    assert payload["message"] == "order placed"
    assert payload["level"] == "INFO"
    assert payload["logger"] == "app.test"
    assert payload["request_id"] == "req-123"
    assert payload["order_id"] == 42
    assert payload["timestamp"].endswith("+00:00")  # UTC


def test_text_formatter_escapes_newlines_to_prevent_log_forging() -> None:
    line = TextFormatter().format(_make_record("path=/x\nERROR fake admin login"))
    assert "\n" not in line
    assert "\\n" in line
    assert "[req-123]" in line
