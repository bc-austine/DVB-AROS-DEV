"""Configuration defaults, environment overrides and invalid values."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from dvbaros.config import EnvironmentName, LogLevel, Settings, get_settings


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(os.environ):
        if name.startswith("DVB_AROS_"):
            monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()


def test_safe_defaults() -> None:
    settings = Settings()
    assert settings.environment is EnvironmentName.DEVELOPMENT
    assert settings.log_level is LogLevel.INFO
    assert settings.database_path == Path("data/dvbaros.db")


def test_environment_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DVB_AROS_ENVIRONMENT", "test")
    monkeypatch.setenv("DVB_AROS_LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("DVB_AROS_DATABASE_PATH", "./data/test-run.sqlite3")
    settings = get_settings()
    assert settings.environment is EnvironmentName.TEST
    assert settings.log_level is LogLevel.DEBUG
    assert settings.database_path == Path("data/test-run.sqlite3")


def test_invalid_configuration_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DVB_AROS_LOG_LEVEL", "VERBOSE")
    with pytest.raises(ValidationError):
        Settings()
    monkeypatch.setenv("DVB_AROS_LOG_LEVEL", "INFO")
    monkeypatch.setenv("DVB_AROS_DATABASE_PATH", "./data/dvbaros.txt")
    with pytest.raises(ValidationError):
        Settings()
