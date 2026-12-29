"""SQLite connection management and version-gated, additive schema migration."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from dvbaros.persistence.errors import SchemaVersionError

SCHEMA_VERSION = 4
"""Current schema version. Versions 1, 2 and 3 are migrated additively to version 4."""

SUPPORTED_SCHEMA_VERSIONS = frozenset({1, 2, 3, SCHEMA_VERSION})
"""Versions this code can open and migrate without destructive changes."""

V1_SCHEMA_SQL = V1_SCHEMA_SQL + "\n" + V2_SCHEMA_SQL + "\n" + V3_SCHEMA_SQL + "\n" + V4_SCHEMA_SQL
SCHEMA_STATEMENTS: tuple[str, ...] = (
    SCHEMA_V1_STATEMENTS + SCHEMA_V2_STATEMENTS + SCHEMA_V3_STATEMENTS + SCHEMA_V4_STATEMENTS
)
"""All statements for a fresh schema. Kept as a module attribute for test isolation."""

MIGRATION_STATEMENTS: tuple[str, ...] = SCHEMA_V2_STATEMENTS + SCHEMA_V3_STATEMENTS + SCHEMA_V4_STATEMENTS
"""All additive statements applied when migrating a verified version 1 database."""

MIGRATION_V3_STATEMENTS: tuple[str, ...] = SCHEMA_V3_STATEMENTS
MIGRATION_V4_STATEMENTS: tuple[str, ...] = SCHEMA_V4_STATEMENTS
"""Additive statements applied when migrating a verified version 2 database."""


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

        A fresh database receives all schema statements in one transaction. Legacy versions
        1, 2 and 3 receive only their missing additive migrations. A failure leaves the
        existing data and version marker unchanged. A current or unsupported database
        receives no DDL.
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
                statements = MIGRATION_V3_STATEMENTS + MIGRATION_V4_STATEMENTS
            elif current == 3:
                statements = MIGRATION_V4_STATEMENTS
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
