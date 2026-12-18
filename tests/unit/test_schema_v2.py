"""Version-gated additive migration from the verified Phase 1 schema."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from dvbaros.persistence import database as database_module
from dvbaros.persistence.database import (
    SCHEMA_VERSION,
    V1_SCHEMA_SQL,
    Database,
)
from dvbaros.persistence.errors import SchemaVersionError


def _make_v1_database(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.executescript(V1_SCHEMA_SQL)
    connection.execute(
        "INSERT INTO schema_meta(key, value) VALUES ('schema_version', '1')"
    )
    connection.execute(
        "INSERT INTO tasks (id, title, description, status, priority, "
        "acceptance_criteria, created_at, updated_at, metadata) "
        "VALUES ('T-V1', 'v1 task', 'pre-existing', 'ready', 'normal', '[]', "
        "'2026-12-17T12:00:00+00:00', '2026-12-17T12:00:00+00:00', '{}')"
    )
    connection.commit()
    return connection


def test_fresh_database_uses_current_schema_with_all_tables(memory_database: Database) -> None:
    connection = memory_database.connect()
    assert SCHEMA_VERSION == 2
    for table in (
        "tasks",
        "approval_requests",
        "approval_decisions",
        "audit_events",
        "task_dependencies",
        "specialists",
        "evidence_records",
        "checkpoints",
        "handover_packages",
    ):
        assert Database._table_exists(connection, table) is True
    row = connection.execute(
        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    ).fetchone()
    assert row[0] == "2"


def test_v1_database_is_migrated_additively_without_data_loss(tmp_path: Path) -> None:
    path = tmp_path / "v1.sqlite3"
    legacy = _make_v1_database(path)
    legacy.close()

    database = Database(path)
    database.initialize()

    connection = database.connect()
    row = connection.execute(
        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    ).fetchone()
    assert row[0] == "2"
    assert Database._table_exists(connection, "evidence_records") is True
    task = connection.execute("SELECT title FROM tasks WHERE id = 'T-V1'").fetchone()
    assert task[0] == "v1 task"
    database.close()


def test_failed_migration_rolls_back_version_and_ddl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "v1-failure.sqlite3"
    legacy = _make_v1_database(path)
    legacy.close()

    monkeypatch.setattr(
        database_module,
        "MIGRATION_STATEMENTS",
        (
            "CREATE TABLE partial_migration (id TEXT);",
            "THIS IS NOT VALID SQL;",
        ),
    )
    database = Database(path)
    with pytest.raises(sqlite3.OperationalError):
        database.initialize()

    connection = database.connect()
    assert Database._table_exists(connection, "partial_migration") is False
    assert Database._table_exists(connection, "evidence_records") is False
    row = connection.execute(
        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    ).fetchone()
    assert row[0] == "1"
    task = connection.execute("SELECT title FROM tasks WHERE id = 'T-V1'").fetchone()
    assert task[0] == "v1 task"
    database.close()


def test_unsupported_version_receives_no_v2_ddl(tmp_path: Path) -> None:
    path = tmp_path / "future.sqlite3"
    connection = sqlite3.connect(path)
    connection.executescript(V1_SCHEMA_SQL)
    connection.execute(
        "UPDATE schema_meta SET value = '99' WHERE key = 'schema_version'"
    )
    connection.commit()
    connection.close()

    database = Database(path)
    with pytest.raises(SchemaVersionError):
        database.initialize()
    active = database.connect()
    assert Database._table_exists(active, "evidence_records") is False
    database.close()
