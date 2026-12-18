"""Shared helpers for keeping secrets out of logs, errors and tracebacks.

The local Phase 1 foundation does not contain secrets. If a secret-like
environment variable is present in the host environment, its value is treated as
sensitive and replaced with a fixed marker whenever text is prepared for
logging or an exception message.
"""

from __future__ import annotations

import os
import re
import traceback

_REDACTED = "[REDACTED]"
# No minimum length: short secrets must not leak. Empty values are ignored.
_SECRET_ENV_NAME_PATTERN = re.compile(
    r"(TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|APIKEY|ACCESS_KEY|ACCESSKEY|CREDENTIAL|PRIVATE_KEY|AUTH|COOKIE|SESSION)",
    re.IGNORECASE,
)


def _sensitive_environment_values() -> tuple[str, ...]:
    """Return distinct secret-like environment values, longest first."""
    values: set[str] = set()
    for name, value in os.environ.items():
        if value and _SECRET_ENV_NAME_PATTERN.search(name):
            values.add(value)
    return tuple(sorted(values, key=len, reverse=True))


def redact_sensitive_text(value: object) -> str:
    """Return text with sensitive environment values replaced."""
    result = str(value)
    for secret in _sensitive_environment_values():
        result = result.replace(secret, _REDACTED)
    return result


def redact_exception(exc: BaseException) -> str:
    """Return an exception summary with sensitive values replaced."""
    summary = "".join(traceback.format_exception_only(type(exc), exc))
    return redact_sensitive_text(summary)


class SafeMessageError(Exception):
    """Exception base class whose message is redacted at construction."""

    def __init__(self, message: object = "") -> None:
        super().__init__(redact_sensitive_text(message))
