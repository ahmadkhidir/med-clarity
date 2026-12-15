"""Structured JSON logging with correlation IDs and patient-content redaction.

Application logs carry the active correlation ID and only safe metadata. Audio, transcript,
prescription-photo, explanation text, credentials, and patient identity fields are redacted before
serialization (NFR-019, NFR-020, NFR-023, NFR-040).
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any, TextIO

from app.core.correlation import get_correlation_id

APP_LOGGER_NAME = "medclarity"
REDACTED = "[REDACTED]"

# Any extra-field key containing one of these tokens is replaced before the record is emitted.
_SENSITIVE_KEY_TOKENS: tuple[str, ...] = (
    "audio",
    "transcript",
    "transcription",
    "photo",
    "prescription",
    "explanation",
    "patient",
    "identity",
    "email",
    "phone",
    "secret",
    "password",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "pepper",
    "signing_key",
    "session_key",
    "database_url",
    "access_key",
    "content",
    "body",
    "payload",
    "text",
)

_STANDARD_RECORD_ATTRS = frozenset(
    {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "taskName",
        "message",
        "asctime",
        "correlation_id",
    }
)


def is_sensitive_key(key: str) -> bool:
    """Return whether a log payload key names patient content, identity, or a credential."""
    normalized = key.lower().replace("-", "_")
    return any(token in normalized for token in _SENSITIVE_KEY_TOKENS)


def redact_value(key: str, value: Any) -> Any:
    """Recursively redact sensitive keys and convert non-primitive objects to type labels."""
    if is_sensitive_key(key):
        return REDACTED
    if isinstance(value, dict):
        return {
            str(item_key): redact_value(str(item_key), item)
            for item_key, item in value.items()
        }
    if isinstance(value, (list, tuple, set)):
        return [redact_value(key, item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    # Unknown objects may carry secrets or patient text in their repr; never serialize that repr.
    return f"<{type(value).__name__}>"


class SensitiveDataFilter(logging.Filter):
    """Attach the active correlation ID and redact sensitive structured fields."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "correlation_id"):
            record.correlation_id = get_correlation_id()
        for key in list(record.__dict__):
            if key in _STANDARD_RECORD_ATTRS:
                continue
            value = record.__dict__[key]
            if key == "correlation_id":
                continue
            setattr(record, key, redact_value(key, value))
        return True


class JsonFormatter(logging.Formatter):
    """Emit one JSON object per log record with stable structured fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
        }
        correlation_id = getattr(record, "correlation_id", None)
        if isinstance(correlation_id, str) and correlation_id:
            payload["correlation_id"] = correlation_id
        for key, value in record.__dict__.items():
            if key in _STANDARD_RECORD_ATTRS:
                continue
            payload[key] = redact_value(key, value)
        if record.exc_info and record.exc_info[0] is not None:
            # Exception messages and tracebacks may embed patient content; log only the class.
            payload["exception_type"] = record.exc_info[0].__name__
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def configure_logging(level: str, *, stream: TextIO | None = None) -> None:
    """Configure the application logger with JSON formatting and redaction."""
    logger = logging.getLogger(APP_LOGGER_NAME)
    logger.setLevel(level.upper())
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
    handler = logging.StreamHandler(stream if stream is not None else sys.stdout)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(SensitiveDataFilter())
    logger.addHandler(handler)
    logger.propagate = False
