"""Minimal structured logging without external services or secret values."""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import timezone
from typing import Any

from dvbaros.config import Settings

_SECRET_ENV_NAME_PATTERN = re.compile(
    r"(TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|APIKEY|CREDENTIAL|PRIVATE_KEY|AUTH)",
    re.IGNORECASE,
)


class SecretRedactingFilter(logging.Filter):
    """Redact values of secret-like environment variables from log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        for name, value in os.environ.items():
            if _SECRET_ENV_NAME_PATTERN.search(name) and len(value) >= 6:
                message = message.replace(value, "[REDACTED]")
        record.msg = message
        record.args = ()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": self.formatTime(record, datefmt="%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, sort_keys=True)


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
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)


def utc_log_time() -> str:
    """Return the current UTC time in ISO 8601 form for auxiliary logging."""
    from datetime import datetime

    return datetime.now(timezone.utc).isoformat()
