"""Environment-driven configuration for the local Phase 1 foundation."""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class EnvironmentName(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class Settings(BaseSettings):
    """Safe-by-default settings loaded from DVB_AROS_* environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="DVB_AROS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="forbid",
        validate_assignment=True,
    )

    environment: EnvironmentName = EnvironmentName.DEVELOPMENT
    log_level: LogLevel = LogLevel.INFO
    database_path: Path = Field(default=Path("./data/dvbaros.db"))

    @field_validator("database_path")
    @classmethod
    def validate_database_path(cls, value: Path) -> Path:
        if str(value).strip() == "":
            raise ValueError("database_path must not be empty")
        if value.suffix.lower() not in {".db", ".sqlite", ".sqlite3"}:
            raise ValueError("database_path must use .db, .sqlite or .sqlite3")
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
