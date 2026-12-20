"""SQLite connection management and version-gated, additive schema migration."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from dvbaros.persistence.errors import SchemaVersionError

SCHEMA_VERSION = 5
"""Current schema version. Versions 1–4 are migrated additively to version 5."""

SUPPORTED_SCHEMA_VERSIONS = frozenset({1, 2, 3, 4, SCHEMA_VERSION})
"""Versions this code can open and migrate without destructive changes."""

V1_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    status TEXT NOT NULL,
    priority TEXT NOT NULL,
    owner_specialist_id TEXT,
    acceptance_criteria TEXT NOT NULL,
    code_commit TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    metadata TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS approval_requests (
    id TEXT PRIMARY KEY,
    action_type TEXT NOT NULL,
    action_reference TEXT NOT NULL,
    requested_by TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT,
    metadata TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS approval_decisions (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE REFERENCES approval_requests(id) ON DELETE RESTRICT,
    decision TEXT NOT NULL,
    decided_by TEXT NOT NULL,
    reason TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    metadata TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
    id TEXT PRIMARY KEY,
    occurred_at TEXT NOT NULL,
    event_type TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    actor_type TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    metadata TEXT NOT NULL,
    correlation_id TEXT
);

CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_approval_requests_status ON approval_requests(status);
CREATE INDEX IF NOT EXISTS idx_audit_events_entity ON audit_events(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_audit_events_occurred_at ON audit_events(occurred_at);
"""

V2_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS task_dependencies (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    depends_on_task_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    created_at TEXT NOT NULL,
    metadata TEXT NOT NULL,
    UNIQUE (task_id, depends_on_task_id)
);

CREATE TABLE IF NOT EXISTS specialists (
    id TEXT PRIMARY KEY,
    role TEXT NOT NULL,
    display_name TEXT NOT NULL,
    instructions TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    metadata TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evidence_records (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    evidence_type TEXT NOT NULL,
    status TEXT NOT NULL,
    command TEXT NOT NULL,
    exit_code INTEGER NOT NULL,
    output_digest TEXT NOT NULL,
    artefact_reference TEXT,
    captured_at TEXT NOT NULL,
    metadata TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS checkpoints (
    id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    status TEXT NOT NULL,
    location TEXT NOT NULL,
    code_commit TEXT NOT NULL,
    created_at TEXT NOT NULL,
    metadata TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS handover_packages (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    from_specialist_id TEXT NOT NULL,
    to_specialist_id TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT NOT NULL,
    context_reference TEXT,
    created_at TEXT NOT NULL,
    metadata TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_task_dependencies_task ON task_dependencies(task_id);
CREATE INDEX IF NOT EXISTS idx_task_dependencies_depends ON task_dependencies(depends_on_task_id);
CREATE INDEX IF NOT EXISTS idx_evidence_records_task ON evidence_records(task_id);
CREATE INDEX IF NOT EXISTS idx_checkpoints_task ON checkpoints(task_id);
CREATE INDEX IF NOT EXISTS idx_handover_packages_task ON handover_packages(task_id);
"""

V3_SCHEMA_SQL = """
ALTER TABLE handover_packages
ADD COLUMN checkpoint_ids TEXT NOT NULL DEFAULT '[]';
"""

V4_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS notification_outbox (
    event_id TEXT PRIMARY KEY,
    event_json TEXT NOT NULL,
    delivery_status TEXT NOT NULL CHECK (
        delivery_status IN (
            'pending', 'sending', 'accepted_by_provider', 'retry_scheduled',
            'delivered_if_confirmed', 'permanently_failed'
        )
    ),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    max_attempts INTEGER NOT NULL DEFAULT 5 CHECK (max_attempts BETWEEN 1 AND 20),
    available_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    provider_name TEXT,
    provider_message_id TEXT,
    provider_response TEXT,
    last_error TEXT
);
CREATE INDEX IF NOT EXISTS idx_notification_outbox_due
ON notification_outbox(delivery_status, available_at, created_at);
"""

V5_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS notification_bridge_cursors (
    bridge_name TEXT PRIMARY KEY,
    last_occurred_at TEXT NOT NULL,
    last_event_id TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def _statements(sql: str) -> tuple[str, ...]:
    return tuple(statement.strip() for statement in sql.split(";") if statement.strip())


SCHEMA_V1_STATEMENTS: tuple[str, ...] = _statements(V1_SCHEMA_SQL)
SCHEMA_V2_STATEMENTS: tuple[str, ...] = _statements(V2_SCHEMA_SQL)
SCHEMA_V3_STATEMENTS: tuple[str, ...] = _statements(V3_SCHEMA_SQL)
SCHEMA_V4_STATEMENTS: tuple[str, ...] = _statements(V4_SCHEMA_SQL)
SCHEMA_V5_STATEMENTS: tuple[str, ...] = _statements(V5_SCHEMA_SQL)

SCHEMA_SQL = (
    V1_SCHEMA_SQL + "\n" + V2_SCHEMA_SQL + "\n" + V3_SCHEMA_SQL + "\n" + V4_SCHEMA_SQL + "\n" + V5_SCHEMA_SQL
)
SCHEMA_STATEMENTS: tuple[str, ...] = (
    SCHEMA_V1_STATEMENTS
    + SCHEMA_V2_STATEMENTS
    + SCHEMA_V3_STATEMENTS
    + SCHEMA_V4_STATEMENTS
    + SCHEMA_V5_STATEMENTS
)
"""All statements for a fresh schema. Kept as a module attribute for test isolation."""

MIGRATION_STATEMENTS: tuple[str, ...] = (
    SCHEMA_V2_STATEMENTS + SCHEMA_V3_STATEMENTS + SCHEMA_V4_STATEMENTS + SCHEMA_V5_STATEMENTS
)
"""All additive statements applied when migrating a verified version 1 database."""

MIGRATION_V3_STATEMENTS: tuple[str, ...] = SCHEMA_V3_STATEMENTS + SCHEMA_V4_STATEMENTS + SCHEMA_V5_STATEMENTS
"""Additive statements applied when migrating a verified version 2 database."""

MIGRATION_V4_STATEMENTS: tuple[str, ...] = SCHEMA_V4_STATEMENTS + SCHEMA_V5_STATEMENTS
"""Additive statements applied when migrating a verified version 3 database."""

MIGRATION_V5_STATEMENTS: tuple[str, ...] = SCHEMA_V5_STATEMENTS
"""Additive statements applied when migrating a verified version 4 database."""


class Database:
    """Own a local SQLite connection and expose explicit transactions."""

    def __init__(self, path: str | Path = "./data/dvbaros.db") -> None:
        self.path = str(path)
        self._connection: sqlite3.Connection | None = None

    def connect(self) -> sqlite3.Connection:
        if self.path != ":memory:":
            parent = Path(self.path).parent
            if str(parent) not in {"", "."}:
                parent.mkdir(parents=True, exist_ok=True)
        if self._connection is None:
            connection = sqlite3.connect(self.path)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA busy_timeout = 5000")
            self._connection = connection
        return self._connection

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        connection = self.connect()
        if connection.in_transaction:
            savepoint = f"dvbaros_sp_{id(connection)}_{connection.total_changes}"
            connection.execute(f"SAVEPOINT {savepoint}")
            try:
                yield connection
            except Exception:
                connection.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                connection.execute(f"RELEASE SAVEPOINT {savepoint}")
                raise
            else:
                connection.execute(f"RELEASE SAVEPOINT {savepoint}")
            return

        connection.execute("BEGIN IMMEDIATE")
        try:
            yield connection
        except Exception:
            connection.rollback()
            raise
        else:
            connection.commit()

    @staticmethod
    def _table_exists(connection: sqlite3.Connection, name: str) -> bool:
        row = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
        ).fetchone()
        return row is not None

    @staticmethod
    def _read_schema_version(connection: sqlite3.Connection) -> int | None:
        """Read and validate an existing version before any DDL is executed."""
        has_meta_table = Database._table_exists(connection, "schema_meta")
        user_tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        ]
        if not has_meta_table:
            if user_tables:
                raise SchemaVersionError(
                    "database contains unversioned tables; refusing to execute DDL"
                )
            return None

        row = connection.execute(
            "SELECT value FROM schema_meta WHERE key = 'schema_version'"
        ).fetchone()
        if row is None:
            raise SchemaVersionError(
                "schema_meta exists without a schema_version row; refusing to execute DDL"
            )
        try:
            current = int(row[0])
        except (TypeError, ValueError) as exc:
            raise SchemaVersionError(
                "schema_meta schema_version is not an integer; refusing to execute DDL"
            ) from exc
        if current not in SUPPORTED_SCHEMA_VERSIONS:
            raise SchemaVersionError(
                f"unsupported schema version {current}; supported versions: "
                f"{sorted(SUPPORTED_SCHEMA_VERSIONS)}"
            )
        return current

    def initialize(self) -> None:
        """Initialise or additively migrate a database, never past an unsafe state.

        A fresh database receives all schema statements in one transaction. Versions 1–4
        receive only their missing additive migrations. A failure leaves existing data
        and the version marker unchanged. A current or unsupported database receives no DDL.
        """
        connection = self.connect()
        with self.transaction() as active:
            current = self._read_schema_version(active)
            if current == SCHEMA_VERSION:
                return
            if current is None:
                statements = SCHEMA_STATEMENTS
            elif current == 1:
                statements = MIGRATION_STATEMENTS
            elif current == 2:
                statements = MIGRATION_V3_STATEMENTS
            elif current == 3:
                statements = MIGRATION_V4_STATEMENTS
            elif current == 4:
                statements = MIGRATION_V5_STATEMENTS
            else:  # Defensive: unsupported versions are rejected above.
                raise SchemaVersionError(
                    f"unsupported schema version {current}; refusing to execute DDL"
                )

            for statement in statements:
                active.execute(statement)

            if current is None:
                active.execute(
                    "INSERT INTO schema_meta(key, value) VALUES ('schema_version', ?)",
                    (str(SCHEMA_VERSION),),
                )
            else:
                active.execute(
                    "UPDATE schema_meta SET value = ? WHERE key = 'schema_version'",
                    (str(SCHEMA_VERSION),),
                )

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None
