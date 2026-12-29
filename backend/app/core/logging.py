"""Structured JSON logging configuration with sensitive data redaction."""

import contextvars
import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

request_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)

_SENSITIVE_KEYS = frozenset(
    {"authorization", "cookie", "password", "secret", "token", "api_key", "apikey"}
)

_BEARER_PATTERN = re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9\-._~+/]+=*")
_KEY_VALUE_SECRET_PATTERN = re.compile(
    r"(?i)\b(password|passwd|secret|token|api_key|apikey|authorization|cookie)"
    r"(\s*[=:]\s*)([^\s,;\"'&]+)"
)
_KNOWN_KEY_PREFIX_PATTERN = re.compile(r"\b(AIza[0-9A-Za-z\-_]{10,}|sk-[A-Za-z0-9\-_]{10,})\b")
_DSN_CREDENTIALS_PATTERN = re.compile(r"(postgresql(?:\+\w+)?://)([^:\s/]+):([^@\s]+)@")


def redact_sensitive_text(text: str) -> str:
    """Redact common secret patterns (tokens, passwords, API keys, cookies) from log text."""
    redacted = _BEARER_PATTERN.sub(r"\1 [REDACTED]", text)
    redacted = _KEY_VALUE_SECRET_PATTERN.sub(r"\1\2[REDACTED]", redacted)
    redacted = _KNOWN_KEY_PREFIX_PATTERN.sub("[REDACTED]", redacted)
    redacted = _DSN_CREDENTIALS_PATTERN.sub(r"\1[REDACTED]:[REDACTED]@", redacted)
    return redacted


class StructuredJsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON objects with safe, redacted metadata."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_sensitive_text(record.getMessage()),
        }

        req_id = getattr(record, "request_id", None) or request_id_ctx.get()
        if req_id:
            payload["request_id"] = req_id

        for field in ("method", "path", "status_code", "duration_ms"):
            val = getattr(record, field, None)
            if val is not None and field.lower() not in _SENSITIVE_KEYS:
                payload[field] = redact_sensitive_text(val) if isinstance(val, str) else val

        return json.dumps(payload, default=str)


def configure_logging(log_level: str = "INFO") -> None:
    """Configure root and application loggers to emit structured JSON to stdout."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(StructuredJsonFormatter())

    root_logger = logging.getLogger()
    root_logger.handlers = [
        h for h in root_logger.handlers if type(h).__name__ == "LogCaptureHandler"
    ]
    root_logger.addHandler(handler)
    root_logger.setLevel(log_level.upper())

    for uvicorn_logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uv_logger = logging.getLogger(uvicorn_logger_name)
        uv_logger.handlers.clear()
        uv_logger.propagate = True
