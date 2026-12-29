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
CREATE TABLE IF NOT EXISTS research_projects (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, summary TEXT NOT NULL, domain TEXT NOT NULL,
    status TEXT NOT NULL, owner_id TEXT NOT NULL, scope TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, metadata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_objectives (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES research_projects(id) ON DELETE RESTRICT,
    title TEXT NOT NULL, description TEXT NOT NULL, success_criteria TEXT NOT NULL,
    status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, metadata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_questions (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES research_projects(id) ON DELETE RESTRICT,
    question TEXT NOT NULL, rationale TEXT NOT NULL, priority TEXT NOT NULL, status TEXT NOT NULL,
    acceptance_criteria TEXT NOT NULL, outcome_summary TEXT, evidence_references TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, metadata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_methodology_versions (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES research_projects(id) ON DELETE RESTRICT,
    version INTEGER NOT NULL CHECK(version > 0), title TEXT NOT NULL, approach TEXT NOT NULL,
    assumptions TEXT NOT NULL, constraints TEXT NOT NULL, planned_methods TEXT NOT NULL,
    review_status TEXT NOT NULL, extension_data TEXT NOT NULL, created_at TEXT NOT NULL,
    created_by TEXT NOT NULL, reviewed_at TEXT, reviewed_by TEXT, metadata TEXT NOT NULL,
    UNIQUE(project_id, version)
);
CREATE TABLE IF NOT EXISTS research_milestones (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES research_projects(id) ON DELETE RESTRICT,
    title TEXT NOT NULL, description TEXT NOT NULL, target_date TEXT, status TEXT NOT NULL,
    completed_at TEXT, completion_evidence_reference TEXT, acceptance_criteria TEXT NOT NULL,
    completion_evidence_required INTEGER NOT NULL DEFAULT 0 CHECK(completion_evidence_required IN (0,1)),
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, metadata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS project_task_links (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES research_projects(id) ON DELETE RESTRICT,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE RESTRICT, relationship_type TEXT NOT NULL,
    created_at TEXT NOT NULL, created_by TEXT NOT NULL, provenance TEXT NOT NULL,
    UNIQUE(project_id, task_id)
);
CREATE TABLE IF NOT EXISTS question_task_links (
    id TEXT PRIMARY KEY, question_id TEXT NOT NULL REFERENCES research_questions(id) ON DELETE RESTRICT,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE RESTRICT, relationship_type TEXT NOT NULL,
    created_at TEXT NOT NULL, created_by TEXT NOT NULL, provenance TEXT NOT NULL,
    UNIQUE(question_id, task_id)
);
CREATE TABLE IF NOT EXISTS milestone_task_links (
    id TEXT PRIMARY KEY, milestone_id TEXT NOT NULL REFERENCES research_milestones(id) ON DELETE RESTRICT,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE RESTRICT, is_required INTEGER NOT NULL DEFAULT 1 CHECK(is_required IN (0,1)),
    created_at TEXT NOT NULL, created_by TEXT NOT NULL, provenance TEXT NOT NULL,
    UNIQUE(milestone_id, task_id)
);
CREATE TABLE IF NOT EXISTS milestone_dependencies (
    id TEXT PRIMARY KEY, milestone_id TEXT NOT NULL REFERENCES research_milestones(id) ON DELETE RESTRICT,
    depends_on_milestone_id TEXT NOT NULL REFERENCES research_milestones(id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL, created_by TEXT NOT NULL,
    CHECK(milestone_id <> depends_on_milestone_id),
    UNIQUE(milestone_id, depends_on_milestone_id)
);
CREATE TABLE IF NOT EXISTS dataset_records (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL, domain TEXT NOT NULL,
    source_reference TEXT, licence TEXT, created_at TEXT NOT NULL, created_by TEXT NOT NULL,
    metadata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dataset_versions (
    id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES dataset_records(id) ON DELETE RESTRICT,
    version TEXT NOT NULL, manifest_schema_version INTEGER NOT NULL CHECK(manifest_schema_version > 0),
    manifest_digest TEXT NOT NULL, manifest_json TEXT NOT NULL, source_reference TEXT,
    licence TEXT, retrieved_at TEXT, integrity_status TEXT NOT NULL, created_at TEXT NOT NULL,
    created_by TEXT NOT NULL, metadata TEXT NOT NULL,
    UNIQUE(dataset_id, version), UNIQUE(dataset_id, manifest_digest)
);
CREATE TABLE IF NOT EXISTS project_dataset_links (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES research_projects(id) ON DELETE RESTRICT,
    dataset_version_id TEXT NOT NULL REFERENCES dataset_versions(id) ON DELETE RESTRICT,
    purpose TEXT NOT NULL, relationship_type TEXT NOT NULL, created_at TEXT NOT NULL,
    created_by TEXT NOT NULL, provenance TEXT NOT NULL, UNIQUE(project_id, dataset_version_id)
);
CREATE TABLE IF NOT EXISTS question_dataset_links (
    id TEXT PRIMARY KEY, question_id TEXT NOT NULL REFERENCES research_questions(id) ON DELETE RESTRICT,
    dataset_version_id TEXT NOT NULL REFERENCES dataset_versions(id) ON DELETE RESTRICT,
    purpose TEXT NOT NULL, relationship_type TEXT NOT NULL, created_at TEXT NOT NULL,
    created_by TEXT NOT NULL, provenance TEXT NOT NULL, UNIQUE(question_id, dataset_version_id)
);
CREATE INDEX IF NOT EXISTS idx_research_projects_status ON research_projects(status);
CREATE INDEX IF NOT EXISTS idx_research_projects_owner ON research_projects(owner_id);
CREATE INDEX IF NOT EXISTS idx_research_objectives_project ON research_objectives(project_id);
CREATE INDEX IF NOT EXISTS idx_research_questions_project_status ON research_questions(project_id, status);
CREATE INDEX IF NOT EXISTS idx_research_methodology_project_version ON research_methodology_versions(project_id, version);
CREATE INDEX IF NOT EXISTS idx_research_milestones_project_status ON research_milestones(project_id, status);
CREATE INDEX IF NOT EXISTS idx_project_task_links_task ON project_task_links(task_id);
CREATE INDEX IF NOT EXISTS idx_question_task_links_task ON question_task_links(task_id);
CREATE INDEX IF NOT EXISTS idx_milestone_task_links_task ON milestone_task_links(task_id);
CREATE INDEX IF NOT EXISTS idx_milestone_dependencies_predecessor ON milestone_dependencies(depends_on_milestone_id);
CREATE INDEX IF NOT EXISTS idx_dataset_versions_dataset ON dataset_versions(dataset_id);
CREATE INDEX IF NOT EXISTS idx_project_dataset_links_version ON project_dataset_links(dataset_version_id);
CREATE INDEX IF NOT EXISTS idx_question_dataset_links_version ON question_dataset_links(dataset_version_id);
"""


def _statements(sql: str) -> tuple[str, ...]:
    return tuple(statement.strip() for statement in sql.split(";") if statement.strip())


SCHEMA_V1_STATEMENTS: tuple[str, ...] = _statements(V1_SCHEMA_SQL)
SCHEMA_V2_STATEMENTS: tuple[str, ...] = _statements(V2_SCHEMA_SQL)
SCHEMA_V3_STATEMENTS: tuple[str, ...] = _statements(V3_SCHEMA_SQL)
SCHEMA_V4_STATEMENTS: tuple[str, ...] = _statements(V4_SCHEMA_SQL)

SCHEMA_SQL = V1_SCHEMA_SQL + "
" + V2_SCHEMA_SQL + "
" + V3_SCHEMA_SQL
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
