"""Local SQLite repository behaviour, including rollback and explicit failures."""

from __future__ import annotations

import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest

from dvbaros.domain.enums import (
    ApprovalDecision,
    AuditActorType,
    AuditEventType,
    GatedActionType,
)
from dvbaros.domain.models import (
    ApprovalDecisionRecord,
    ApprovalRequest,
    AuditEvent,
    Task,
)
from dvbaros.persistence import database as database_module
from dvbaros.persistence.database import SCHEMA_VERSION, Database
from dvbaros.persistence.errors import (
    DuplicateRecordError,
    RecordNotFoundError,
    SchemaVersionError,
)
from dvbaros.persistence.repositories import (
    ApprovalDecisionRepository,
    ApprovalRequestRepository,
    AuditEventRepository,
    TaskRepository,
)
from tests.conftest import FIXED_NOW


def make_task(task_id: str = "task-1") -> Task:
    return Task(
        id=task_id,
        title=f"Task {task_id}",
        description="Deterministic fixture",
        created_at=FIXED_NOW,
        updated_at=FIXED_NOW,
    )


def test_database_initialises_with_expected_schema(memory_database: Database) -> None:
    memory_database.initialize()
    row = memory_database.connect().execute(
        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    ).fetchone()
    assert row is not None
    assert row["value"] == str(SCHEMA_VERSION)


def test_task_repository_crud(memory_database: Database) -> None:
    repository = TaskRepository(memory_database)
    task = make_task()
    repository.add(task)

    fetched = repository.get(task.id)
    assert fetched == task
    assert [item.id for item in repository.list()] == [task.id]

    updated = Task(
        **{**task.model_dump(mode="python"), "title": "Updated", "updated_at": FIXED_NOW + timedelta(minutes=1)}
    )
    repository.update(updated)
    assert repository.get(task.id) == updated

    repository.delete(task.id)
    assert repository.get(task.id) is None


def test_duplicate_and_missing_records_fail_explicitly(memory_database: Database) -> None:
    tasks = TaskRepository(memory_database)
    tasks.add(make_task())
    with pytest.raises(DuplicateRecordError):
        tasks.add(make_task())

    with pytest.raises(RecordNotFoundError):
        tasks.get_or_raise("missing-task")
    with pytest.raises(RecordNotFoundError):
        tasks.delete("missing-task")

    approvals = ApprovalRequestRepository(memory_database)
    with pytest.raises(RecordNotFoundError):
        approvals.get_or_raise("missing-request")


def test_transaction_rollback_discards_repository_writes(memory_database: Database) -> None:
    repository = TaskRepository(memory_database)
    with pytest.raises(RuntimeError, match="abort"):
        with memory_database.transaction() as connection:
            repository.add(make_task("rollback-task"), connection=connection)
            raise RuntimeError("abort")
    assert repository.get("rollback-task") is None


def test_approval_and_audit_records_are_persisted(memory_database: Database) -> None:
    requests = ApprovalRequestRepository(memory_database)
    decisions = ApprovalDecisionRepository(memory_database)
    audit = AuditEventRepository(memory_database)

    request = ApprovalRequest(
        id="approval-1",
        action_type=GatedActionType.GITHUB_MERGE,
        action_reference="pr-7",
        requested_by="coding-agent",
        reason="Implementation complete",
        created_at=FIXED_NOW,
    )
    requests.add(request)
    assert requests.list(status=request.status) == [request]

    decision = ApprovalDecisionRecord(
        id="decision-1",
        request_id=request.id,
        decision=ApprovalDecision.APPROVED,
        decided_by="director",
        reason="Reviewed",
        decided_at=FIXED_NOW + timedelta(minutes=5),
    )
    decisions.add(decision)
    with pytest.raises(DuplicateRecordError):
        decisions.add(decision)
    assert decisions.get_for_request(request.id) == decision

    event = AuditEvent(
        id="audit-1",
        event_type=AuditEventType.APPROVAL_DECISION_RECORDED,
        actor_id="director",
        actor_type=AuditActorType.PROJECT_DIRECTOR,
        entity_type="approval_request",
        entity_id=request.id,
        occurred_at=FIXED_NOW,
    )
    audit.append(event)
    with pytest.raises(DuplicateRecordError):
        audit.append(event)
    assert audit.list(entity_type="approval_request", entity_id=request.id) == [event]
    assert audit.count(event_type=AuditEventType.APPROVAL_DECISION_RECORDED) == 1


def test_unsupported_schema_version_rejects_before_ddl(
    memory_database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    connection = memory_database.connect()
    connection.execute(
        "UPDATE schema_meta SET value = '99' WHERE key = 'schema_version'"
    )
    connection.commit()
    monkeypatch.setattr(
        database_module,
        "SCHEMA_STATEMENTS",
        ("CREATE TABLE ddl_was_executed (id TEXT);",),
    )

    with pytest.raises(SchemaVersionError):
        memory_database.initialize()

    assert Database._table_exists(connection, "ddl_was_executed") is False
    row = connection.execute(
        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    ).fetchone()
    assert row["value"] == "99"


def test_unversioned_database_rejects_before_ddl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "legacy.sqlite3"
    legacy = sqlite3.connect(path)
    legacy.execute("CREATE TABLE legacy_records (id TEXT)")
    legacy.commit()
    legacy.close()
    database = Database(path)
    monkeypatch.setattr(
        database_module,
        "SCHEMA_STATEMENTS",
        ("CREATE TABLE ddl_was_executed (id TEXT);",),
    )

    with pytest.raises(SchemaVersionError):
        database.initialize()

    connection = database.connect()
    assert Database._table_exists(connection, "ddl_was_executed") is False
    assert Database._table_exists(connection, "legacy_records") is True
    database.close()


def test_current_schema_version_does_not_repeat_ddl(
    memory_database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        database_module,
        "SCHEMA_STATEMENTS",
        ("CREATE TABLE unexpected_ddl (id TEXT);",),
    )
    memory_database.initialize()
    assert (
        Database._table_exists(memory_database.connect(), "unexpected_ddl")
        is False
    )
