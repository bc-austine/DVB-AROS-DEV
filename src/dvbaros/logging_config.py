"""Minimal structured logging without external services or secret values."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from dvbaros.config import Settings
from dvbaros.redaction import redact_sensitive_text

_STANDARD_LOG_RECORD_FIELDS = frozenset(
    {
        "args",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
    }
)


class SecretRedactingFilter(logging.Filter):
    """Redact secret-like environment values from every log record field."""

    def filter(self, record: logging.LogRecord) -> bool:
        # Resolve args before redaction so %s/%r formatting cannot reveal a secret.
        record.msg = redact_sensitive_text(record.getMessage())
        record.args = ()
        if record.exc_text:
            record.exc_text = redact_sensitive_text(record.exc_text)
        if record.stack_info:
            record.stack_info = redact_sensitive_text(record.stack_info)
        for field, value in tuple(record.__dict__.items()):
            if field not in _STANDARD_LOG_RECORD_FIELDS and isinstance(value, str):
                setattr(record, field, redact_sensitive_text(value))
        return True


class JsonFormatter(logging.Formatter):
    """JSON formatter that redacts messages, exceptions and stack information."""

    def formatException(self, ei: Any) -> str:
        return redact_sensitive_text(super().formatException(ei))

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": self.formatTime(record, datefmt="%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_sensitive_text(record.getMessage()),
        }
        if record.exc_info or record.exc_text:
            if record.exc_info:
                payload["exception"] = redact_sensitive_text(
                    self.formatException(record.exc_info)
                )
            else:
                payload["exception"] = redact_sensitive_text(record.exc_text)
        if record.stack_info:
            payload["stack"] = redact_sensitive_text(record.stack_info)
        return json.dumps(payload, sort_keys=True)


def _utc_converter(secs: float | None):  # type: ignore[no-untyped-def]
    import time
    return time.gmtime(secs)


class UtcJsonFormatter(JsonFormatter):
    """JSON formatter that emits explicit UTC timestamps."""
    converter = staticmethod(_utc_converter)  # type: ignore[assignment]


def configure_logging(settings: Settings) -> None:
    """Configure root logging with a single redacting JSON handler."""
    root = logging.getLogger()
    root.setLevel(settings.log_level.value)

    for handler in list(root.handlers):
        if getattr(handler, "_dvbaros_handler", False):
            root.removeHandler(handler)

    handler = logging.StreamHandler()
    handler._dvbaros_handler = True  # type: ignore[attr-defined]
    handler.addFilter(SecretRedactingFilter())
    formatter = UtcJsonFormatter()
    formatter.converter = _utc_converter  # type: ignore[assignment]
    handler.setFormatter(formatter)
    root.addHandler(handler)


def utc_log_time() -> str:
    """Return the current UTC time in ISO 8601 form for auxiliary logging."""
    return datetime.now(timezone.utc).isoformat()
