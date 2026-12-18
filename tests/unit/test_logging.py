"""Structured logging must not echo secret-like environment values."""

from __future__ import annotations

import logging

import pytest

from dvbaros.config import Settings
from dvbaros.logging_config import JsonFormatter, SecretRedactingFilter, configure_logging
from dvbaros.redaction import SafeMessageError, redact_exception


def test_secret_environment_values_are_redacted(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DVB_AROS_MOCK_TOKEN", "redact-this-value")
    configure_logging(Settings())
    logging.getLogger("dvbaros.test").info("using %s", "redact-this-value")
    captured = capsys.readouterr()
    assert "redact-this-value" not in captured.err
    assert "[REDACTED]" in captured.err


def test_exception_traceback_is_redacted(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    secret = "traceback-only-value"
    monkeypatch.setenv("DVB_AROS_TRACE_TOKEN", secret)
    configure_logging(Settings())
    try:
        raise RuntimeError(f"failure carrying {secret}")
    except RuntimeError:
        logging.getLogger("dvbaros.test").exception("operation failed")
    captured = capsys.readouterr()
    assert secret not in captured.err
    assert "[REDACTED]" in captured.err


def test_short_secret_and_access_key_are_redacted_in_message_and_exception(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    short_secret = "abc"  # shorter than 6 chars; must still be redacted
    access_secret = "access-secret-value"
    monkeypatch.setenv("DVB_AROS_ACCESS_KEY", access_secret)
    monkeypatch.setenv("DVB_AROS_API_TOKEN", short_secret)
    configure_logging(Settings())
    logging.getLogger("dvbaros.test").info("token=%s access=%s", short_secret, access_secret)
    try:
        raise RuntimeError(f"boom {short_secret} {access_secret}")
    except RuntimeError:
        logging.getLogger("dvbaros.test").exception("failed")
    captured = capsys.readouterr().err
    assert short_secret not in captured
    assert access_secret not in captured
    assert "[REDACTED]" in captured


def test_custom_string_log_fields_are_redacted(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "custom-field-value"
    monkeypatch.setenv("DVB_AROS_CONTEXT_SECRET", secret)
    record = logging.LogRecord(
        name="dvbaros.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="ordinary message",
        args=(),
        exc_info=None,
    )
    record.request_context = secret
    assert SecretRedactingFilter().filter(record) is True
    assert record.request_context == "[REDACTED]"


def test_safe_error_messages_and_exception_summaries_are_redacted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "exception-message-value"
    monkeypatch.setenv("DVB_AROS_TEST_PASSWORD", secret)
    assert secret not in str(SafeMessageError(f"failed with {secret}"))
    assert secret not in redact_exception(RuntimeError(f"failed with {secret}"))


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
