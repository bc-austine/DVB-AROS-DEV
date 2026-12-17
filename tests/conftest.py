"""Shared deterministic fixtures for Phase 1 tests."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from dvbaros.persistence.database import Database

FIXED_NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def memory_database() -> Database:
    database = Database(":memory:")
    database.initialize()
    yield database
    database.close()
