"""SQLite connection management and migration-ready schema initialisation."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from dvbaros.persistence.errors import SchemaVersionError

SCHEMA_VERSION = 1

SCHEMA_SQL = """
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

SCHEMA_STATEMENTS: tuple[str, ...] = tuple(
    statement.strip() for statement in SCHEMA_SQL.split(";") if statement.strip()
)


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
        if current != SCHEMA_VERSION:
            raise SchemaVersionError(
                f"unsupported schema version {current}; expected {SCHEMA_VERSION}"
            )
        return current

    def initialize(self) -> None:
        """Initialise an empty database; never run DDL on an unsupported schema."""
        connection = self.connect()
        with self.transaction() as active:
            current = self._read_schema_version(active)
            if current == SCHEMA_VERSION:
                return
            for statement in SCHEMA_STATEMENTS:
                active.execute(statement)
            active.execute(
                "INSERT INTO schema_meta(key, value) VALUES ('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None
