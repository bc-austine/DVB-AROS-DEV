"""Structured logging must not echo secret-like environment values."""

from __future__ import annotations

import logging

import pytest

from dvbaros.config import Settings
from dvbaros.logging_config import JsonFormatter, SecretRedactingFilter, configure_logging


def test_secret_environment_values_are_redacted(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DVB_AROS_MOCK_TOKEN", "redact-this-value")
    configure_logging(Settings())
    logging.getLogger("dvbaros.test").info("using redact-this-value")
    captured = capsys.readouterr()
    assert "redact-this-value" not in captured.err
    assert "[REDACTED]" in captured.err


def test_json_formatter_emits_structured_fields() -> None:
    record = logging.LogRecord(
        name="dvbaros.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="event occurred",
        args=(),
        exc_info=None,
    )
    output = JsonFormatter().format(record)
    assert '"message": "event occurred"' in output
    assert '"level": "INFO"' in output


def test_filter_does_not_alter_non_secret_messages() -> None:
    record = logging.LogRecord(
        name="dvbaros.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="ordinary message",
        args=(),
        exc_info=None,
    )
    assert SecretRedactingFilter().filter(record) is True
    assert record.getMessage() == "ordinary message"
