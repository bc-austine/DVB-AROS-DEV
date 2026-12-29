"""Acceptance tests for transaction-scoped SQLite repository composition."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest

from dvbaros.domain.enums import AuditEventType, ResearchProjectStatus
from dvbaros.domain.models import AuditEvent
from dvbaros.domain.research_project import ResearchProject
from dvbaros.persistence.database import Database
from dvbaros.persistence.repositories import AuditEventRepository
from dvbaros.persistence.research_project_repository import ResearchProjectRepository
from dvbaros.persistence.transaction_composition import SQLiteProjectAuditUnitOfWork

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)


def _unit(database: Database) -> SQLiteProjectAuditUnitOfWork:
    return SQLiteProjectAuditUnitOfWork(
        database, ResearchProjectRepository(database), AuditEventRepository(database)
    )


def _project(project_id: str = "tx-project") -> ResearchProject:
    return ResearchProject(
        id=project_id, title="Transaction study", summary="Atomicity test",
        domain="computing", owner_id="director", scope="bounded",
        created_at=NOW, updated_at=NOW,
    )


def _event(project_id: str = "tx-project") -> AuditEvent:
    return AuditEvent(
        id=f"audit-{project_id}", occurred_at=NOW,
        event_type=AuditEventType.RESEARCH_PROJECT_CREATED,
        actor_id="director", entity_type="research_project",
        entity_id=project_id, metadata={"test": True},
    )


def test_project_and_audit_commit_atomically(tmp_path) -> None:
    database = Database(tmp_path / "atomic.db")
    try:
        database.initialize()
        with _unit(database).transaction() as tx:
            tx.projects.add(_project())
            tx.audit_events.append(_event())
        with database.transaction() as connection:
            assert connection.execute(
                "SELECT id FROM research_projects WHERE id = ?", ("tx-project",)
            ).fetchone() is not None
            assert connection.execute(
                "SELECT id FROM audit_events WHERE id = ?", ("audit-tx-project",)
            ).fetchone() is not None
    finally:
        database.close()


def test_exception_rolls_back_project_and_audit_together(tmp_path) -> None:
    database = Database(tmp_path / "rollback.db")
    try:
        database.initialize()
        with pytest.raises(RuntimeError, match="rollback sentinel"):
            with _unit(database).transaction() as tx:
                tx.projects.add(_project())
                tx.audit_events.append(_event())
                raise RuntimeError("rollback sentinel")
        with database.transaction() as connection:
            assert connection.execute(
                "SELECT id FROM research_projects WHERE id = ?", ("tx-project",)
            ).fetchone() is None
            assert connection.execute(
                "SELECT id FROM audit_events WHERE id = ?", ("audit-tx-project",)
            ).fetchone() is None
    finally:
        database.close()


def test_escaped_repository_handle_is_invalid_after_exit(tmp_path) -> None:
    database = Database(tmp_path / "expired.db")
    try:
        database.initialize()
        with _unit(database).transaction() as tx:
            projects = tx.projects
            projects.add(_project())
        with pytest.raises(RuntimeError, match="after transaction exit"):
            projects.get("tx-project")
    finally:
        database.close()


def test_file_backed_transactions_own_distinct_thread_connections(tmp_path) -> None:
    database = Database(tmp_path / "threads.db")
    try:
        database.initialize()

        def connection_identity() -> int:
            with database.transaction() as connection:
                return connection

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = list(pool.map(lambda _: connection_identity(), range(2)))
        assert first is not second
    finally:
        database.close()


def test_transaction_bound_views_share_one_atomic_boundary(tmp_path) -> None:
    database = Database(tmp_path / "shared.db")
    try:
        database.initialize()
        with _unit(database).transaction() as tx:
            tx.projects.add(_project())
            assert tx.projects.get_or_raise("tx-project").status is ResearchProjectStatus.DRAFT
            tx.audit_events.append(_event())
            assert tx.audit_events.count() == 1
    finally:
        database.close()


def test_read_transaction_allows_concurrent_writer_to_begin(tmp_path) -> None:
    import threading

    database = Database(tmp_path / "read-concurrency.db")
    writer_started = threading.Event()
    release_writer = threading.Event()
    try:
        database.initialize()

        def write_record() -> None:
            with database.transaction() as connection:
                connection.execute(
                    "INSERT INTO tasks "
                    "(id,title,description,status,priority,acceptance_criteria,created_at,updated_at,metadata) "
                    "VALUES ('writer-task','Writer','Test','ready','normal','[]',?,?, '{}')",
                    (NOW.isoformat(), NOW.isoformat()),
                )
                writer_started.set()
                release_writer.wait(timeout=3)

        with ThreadPoolExecutor(max_workers=1) as pool:
            with database.read_transaction() as reader:
                reader.execute("SELECT COUNT(*) FROM tasks").fetchone()
                future = pool.submit(write_record)
                assert writer_started.wait(timeout=1), "reader reserved the SQLite writer slot"
                release_writer.set()
            future.result(timeout=3)
    finally:
        release_writer.set()
        database.close()
