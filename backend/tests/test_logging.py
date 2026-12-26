"""Tests for structured logging security, redaction, and request ID correlation."""

import json
import logging

import pytest
from app.core.logging import StructuredJsonFormatter, request_id_ctx
from fastapi.testclient import TestClient


def test_structured_logger_redacts_synthetic_secrets() -> None:
    """Verify passwords, tokens, API keys, cookies, and auth headers are redacted."""
    formatter = StructuredJsonFormatter()
    token_ctx = request_id_ctx.set("req-log-test-1")
    try:
        record = logging.LogRecord(
            name="supportiq.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=10,
            msg=(
                "Auth failed password=synthetic_pass_123 "
                "Authorization: Bearer synthetic.jwt.token "
                "api_key=AIzaSyntheticKey1234567890 "
                "cookie=session_synthetic_abc "
                "token=synthetic_tok_999"
            ),
            args=(),
            exc_info=None,
        )
        formatted = formatter.format(record)
    finally:
        request_id_ctx.reset(token_ctx)

    parsed = json.loads(formatted)
    assert parsed["request_id"] == "req-log-test-1"
    msg = parsed["message"]
    assert "synthetic_pass_123" not in msg
    assert "synthetic.jwt.token" not in msg
    assert "AIzaSyntheticKey1234567890" not in msg
    assert "session_synthetic_abc" not in msg
    assert "synthetic_tok_999" not in msg
    assert "[REDACTED]" in msg


def test_request_middleware_omits_query_strings_and_headers_from_logs(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Verify HTTP logs include path and request_id without leaking query strings or headers."""
    with caplog.at_level(logging.INFO, logger="supportiq.http"):
        response = client.get(
            "/health?token=synthetic_query_secret",
            headers={
                "X-Request-ID": "req-safe-99",
                "Authorization": "Bearer synthetic_header_secret",
                "Cookie": "sid=synthetic_cookie_secret",
            },
        )

    assert response.status_code == 200
    http_records = [r for r in caplog.records if r.name == "supportiq.http"]
    assert len(http_records) >= 1
    last_record = http_records[-1]
    assert getattr(last_record, "request_id", None) == "req-safe-99"
    assert getattr(last_record, "path", None) == "/health"

    formatter = StructuredJsonFormatter()
    serialized = formatter.format(last_record)
    assert "synthetic_query_secret" not in serialized
    assert "synthetic_header_secret" not in serialized
    assert "synthetic_cookie_secret" not in serialized
