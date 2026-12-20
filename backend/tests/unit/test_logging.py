"""Unit tests for structured JSON logging and correlation contextvars."""

import json
import logging

from app.core.logging import JsonLogFormatter, RequestContextFilter, request_id_ctx, user_id_ctx


def test_json_log_formatter_includes_request_and_user_context() -> None:
    formatter = JsonLogFormatter()
    context_filter = RequestContextFilter()
    record = logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="Document uploaded",
        args=(),
        exc_info=None,
    )
    record.document_id = "doc-123"

    req_token = request_id_ctx.set("req-abc")
    user_token = user_id_ctx.set("user-xyz")
    try:
        assert context_filter.filter(record) is True
        formatted = formatter.format(record)
    finally:
        request_id_ctx.reset(req_token)
        user_id_ctx.reset(user_token)

    payload = json.loads(formatted)
    assert payload["level"] == "INFO"
    assert payload["logger"] == "app.test"
    assert payload["message"] == "Document uploaded"
    assert payload["request_id"] == "req-abc"
    assert payload["user_id"] == "user-xyz"
    assert payload["document_id"] == "doc-123"
    assert "timestamp" in payload
