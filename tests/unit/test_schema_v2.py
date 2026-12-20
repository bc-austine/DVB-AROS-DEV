"""Version-gated additive migrations through the current CRCE schema."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from dvbaros.persistence import database as database_module
from dvbaros.persistence.database import (
    SCHEMA_VERSION,
    V1_SCHEMA_SQL,
    V2_SCHEMA_SQL,
    V3_SCHEMA_SQL,
    V4_SCHEMA_SQL,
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
    assert SCHEMA_VERSION == 5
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
        "notification_outbox",
        "notification_bridge_cursors",
    ):
        assert Database._table_exists(connection, table) is True
    row = connection.execute(
        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    ).fetchone()
    assert row[0] == "5"
    columns = {item[1] for item in connection.execute("PRAGMA table_info(handover_packages)")}
    assert "checkpoint_ids" in columns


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
    assert row[0] == "4"
    assert Database._table_exists(connection, "evidence_records") is True
    task = connection.execute("SELECT title FROM tasks WHERE id = 'T-V1'").fetchone()
    assert task[0] == "v1 task"
    database.close()



def test_v4_database_migrates_durable_notification_cursor_additively(
    tmp_path: Path,
) -> None:
    path = tmp_path / "v4.sqlite3"
    connection = sqlite3.connect(path)
    connection.executescript(V1_SCHEMA_SQL + V2_SCHEMA_SQL + V3_SCHEMA_SQL + V4_SCHEMA_SQL)
    connection.execute(
        "INSERT INTO schema_meta(key, value) VALUES ('schema_version', '4')"
    )
    connection.commit()
    connection.close()

    database = Database(path)
    database.initialize()
    active = database.connect()
    version = active.execute(
        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    ).fetchone()[0]
    assert version == "5"
    assert Database._table_exists(active, "notification_bridge_cursors") is True
    columns = {
        row[1] for row in active.execute(
            "PRAGMA table_info(notification_bridge_cursors)"
        )
    }
    assert columns == {
        "bridge_name", "last_occurred_at", "last_event_id", "updated_at"
    }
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


def test_v2_database_migrates_checkpoint_links_without_losing_handovers(
    tmp_path: Path,
) -> None:
    path = tmp_path / "v2.sqlite3"
    connection = sqlite3.connect(path)
    connection.executescript(V1_SCHEMA_SQL + V2_SCHEMA_SQL)
    connection.execute(
        "INSERT INTO schema_meta(key, value) VALUES ('schema_version', '2')"
    )
    connection.execute(
        "INSERT INTO handover_packages "
        "(id, task_id, from_specialist_id, to_specialist_id, status, summary, "
        "context_reference, created_at, metadata) "
        "VALUES ('H-V2', 'T-V2', 'opencode', 'reviewer', 'valid', "
        "'Existing handover', 'report.json', '2026-12-19T12:00:00+00:00', '{}')"
    )
    connection.commit()
    connection.close()

    database = Database(path)
    database.initialize()
    active = database.connect()
    version = active.execute(
        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    ).fetchone()[0]
    row = active.execute(
        "SELECT summary, checkpoint_ids FROM handover_packages WHERE id = 'H-V2'"
    ).fetchone()
    assert version == "5"
    assert row[0] == "Existing handover"
    assert row[1] == "[]"
    database.close()


def test_failed_v2_to_v3_migration_rolls_back_column_and_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "v2-failure.sqlite3"
    connection = sqlite3.connect(path)
    connection.executescript(V1_SCHEMA_SQL + V2_SCHEMA_SQL)
    connection.execute(
        "INSERT INTO schema_meta(key, value) VALUES ('schema_version', '2')"
    )
    connection.execute(
        "INSERT INTO handover_packages "
        "(id, task_id, from_specialist_id, to_specialist_id, status, summary, "
        "context_reference, created_at, metadata) "
        "VALUES ('H-ROLLBACK', 'T-ROLLBACK', 'opencode', 'reviewer', 'valid', "
        "'Preserve this handover', 'report.json', "
        "'2026-12-19T12:00:00+00:00', '{}')"
    )
    connection.commit()
    connection.close()

    monkeypatch.setattr(
        database_module,
        "MIGRATION_V3_STATEMENTS",
        (
            "ALTER TABLE handover_packages ADD COLUMN temporary_column TEXT;",
            "THIS IS NOT VALID SQL;",
        ),
    )
    database = Database(path)
    with pytest.raises(sqlite3.OperationalError):
        database.initialize()

    active = database.connect()
    version = active.execute(
        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    ).fetchone()[0]
    columns = {
        row[1] for row in active.execute("PRAGMA table_info(handover_packages)")
    }
    handover = active.execute(
        "SELECT summary FROM handover_packages WHERE id = 'H-ROLLBACK'"
    ).fetchone()
    assert version == "2"
    assert "temporary_column" not in columns
    assert "checkpoint_ids" not in columns
    assert handover[0] == "Preserve this handover"
    database.close()


def test_unversioned_database_is_left_untouched(tmp_path: Path) -> None:
    path = tmp_path / "unversioned.sqlite3"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE legacy_data (id TEXT PRIMARY KEY)")
    connection.execute("INSERT INTO legacy_data(id) VALUES ('preserve-me')")
    connection.commit()
    connection.close()

    database = Database(path)
    with pytest.raises(SchemaVersionError, match="unversioned tables"):
        database.initialize()

    active = database.connect()
    assert Database._table_exists(active, "schema_meta") is False
    assert active.execute(
        "SELECT id FROM legacy_data"
    ).fetchone()[0] == "preserve-me"
    assert Database._table_exists(active, "checkpoints") is False
    database.close()


def test_initialise_current_schema_is_idempotent(memory_database: Database) -> None:
    memory_database.initialize()
    connection = memory_database.connect()
    version = connection.execute(
        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    ).fetchone()[0]
    assert version == str(SCHEMA_VERSION)
    assert Database._table_exists(connection, "handover_packages") is True
