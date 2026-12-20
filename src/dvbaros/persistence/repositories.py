"""Repository classes for tasks, approvals and immutable audit events."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from typing import Any, Generic, Iterator, TypeVar

from dvbaros.domain.enums import ApprovalStatus, AuditEventType
from dvbaros.domain.models import (
    ApprovalDecisionRecord,
    ApprovalRequest,
    AuditEvent,
    Task,
)
from dvbaros.persistence.database import Database
from dvbaros.persistence.errors import DuplicateRecordError, RecordNotFoundError

T = TypeVar("T")


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True)


def _load_json(value: str) -> Any:
    return json.loads(value)


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {key: row[key] for key in row.keys()}


class BaseRepository(Generic[T]):
    def __init__(self, database: Database) -> None:
        self._database = database

    def transaction(self):
        """Expose one unit-of-work transaction for coordinated repository writes."""
        return self._database.transaction()

    @contextmanager
    def _transaction(
        self, connection: sqlite3.Connection | None
    ) -> Iterator[sqlite3.Connection]:
        if connection is not None:
            yield connection
        else:
            with self._database.transaction() as active:
                yield active


class TaskRepository(BaseRepository[Task]):
    _COLUMNS = (
        "id",
        "title",
        "description",
        "status",
        "priority",
        "owner_specialist_id",
        "acceptance_criteria",
        "code_commit",
        "created_at",
        "updated_at",
        "metadata",
    )

    def _params(self, task: Task) -> dict[str, Any]:
        data = task.model_dump(mode="json")
        data["acceptance_criteria"] = _json(data["acceptance_criteria"])
        data["metadata"] = _json(data["metadata"])
        return {column: data[column] for column in self._COLUMNS}

    def _model(self, row: sqlite3.Row) -> Task:
        data = _row_to_dict(row)
        data["acceptance_criteria"] = _load_json(data["acceptance_criteria"])
        data["metadata"] = _load_json(data["metadata"])
        return Task.model_validate(data)

    def add(self, task: Task, *, connection: sqlite3.Connection | None = None) -> Task:
        columns = ", ".join(self._COLUMNS)
        placeholders = ", ".join(f":{column}" for column in self._COLUMNS)
        sql = f"INSERT INTO tasks ({columns}) VALUES ({placeholders})"
        with self._transaction(connection) as active:
            try:
                active.execute(sql, self._params(task))
            except sqlite3.IntegrityError as exc:
                raise DuplicateRecordError(f"task {task.id!r} already exists") from exc
        return task

    def get(
        self, task_id: str, *, connection: sqlite3.Connection | None = None
    ) -> Task | None:
        with self._transaction(connection) as active:
            row = active.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return self._model(row) if row is not None else None

    def get_or_raise(
        self, task_id: str, *, connection: sqlite3.Connection | None = None
    ) -> Task:
        task = self.get(task_id, connection=connection)
        if task is None:
            raise RecordNotFoundError(f"task {task_id!r} not found")
        return task

    def list(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        connection: sqlite3.Connection | None = None,
    ) -> list[Task]:
        with self._transaction(connection) as active:
            rows = active.execute(
                "SELECT * FROM tasks ORDER BY created_at DESC, id ASC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        return [self._model(row) for row in rows]

    def update(self, task: Task, *, connection: sqlite3.Connection | None = None) -> Task:
        assignments = ", ".join(f"{column} = :{column}" for column in self._COLUMNS[1:])
        sql = f"UPDATE tasks SET {assignments} WHERE id = :id"
        with self._transaction(connection) as active:
            cursor = active.execute(sql, self._params(task))
            if cursor.rowcount == 0:
                raise RecordNotFoundError(f"task {task.id!r} not found")
        return task

    def delete(
        self, task_id: str, *, connection: sqlite3.Connection | None = None
    ) -> None:
        with self._transaction(connection) as active:
            cursor = active.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            if cursor.rowcount == 0:
                raise RecordNotFoundError(f"task {task_id!r} not found")


class ApprovalRequestRepository(BaseRepository[ApprovalRequest]):
    _COLUMNS = (
        "id",
        "action_type",
        "action_reference",
        "requested_by",
        "reason",
        "status",
        "created_at",
        "expires_at",
        "metadata",
    )

    def _params(self, request: ApprovalRequest) -> dict[str, Any]:
        data = request.model_dump(mode="json")
        data["metadata"] = _json(data["metadata"])
        return {column: data.get(column) for column in self._COLUMNS}

    def _model(self, row: sqlite3.Row) -> ApprovalRequest:
        data = _row_to_dict(row)
        data["metadata"] = _load_json(data["metadata"])
        return ApprovalRequest.model_validate(data)

    def add(
        self, request: ApprovalRequest, *, connection: sqlite3.Connection | None = None
    ) -> ApprovalRequest:
        columns = ", ".join(self._COLUMNS)
        placeholders = ", ".join(f":{column}" for column in self._COLUMNS)
        sql = f"INSERT INTO approval_requests ({columns}) VALUES ({placeholders})"
        with self._transaction(connection) as active:
            try:
                active.execute(sql, self._params(request))
            except sqlite3.IntegrityError as exc:
                raise DuplicateRecordError(
                    f"approval request {request.id!r} already exists"
                ) from exc
        return request

    def get(
        self, request_id: str, *, connection: sqlite3.Connection | None = None
    ) -> ApprovalRequest | None:
        with self._transaction(connection) as active:
            row = active.execute(
                "SELECT * FROM approval_requests WHERE id = ?", (request_id,)
            ).fetchone()
        return self._model(row) if row is not None else None

    def get_or_raise(
        self, request_id: str, *, connection: sqlite3.Connection | None = None
    ) -> ApprovalRequest:
        request = self.get(request_id, connection=connection)
        if request is None:
            raise RecordNotFoundError(f"approval request {request_id!r} not found")
        return request

    def list(
        self,
        *,
        status: ApprovalStatus | None = None,
        limit: int = 100,
        offset: int = 0,
        connection: sqlite3.Connection | None = None,
    ) -> list[ApprovalRequest]:
        sql = "SELECT * FROM approval_requests"
        params: list[Any] = []
        if status is not None:
            sql += " WHERE status = ?"
            params.append(status.value)
        sql += " ORDER BY created_at DESC, id ASC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        with self._transaction(connection) as active:
            rows = active.execute(sql, params).fetchall()
        return [self._model(row) for row in rows]

    def update_status(
        self,
        request_id: str,
        status: ApprovalStatus,
        *,
        connection: sqlite3.Connection | None = None,
    ) -> None:
        with self._transaction(connection) as active:
            cursor = active.execute(
                "UPDATE approval_requests SET status = ? WHERE id = ?",
                (status.value, request_id),
            )
            if cursor.rowcount == 0:
                raise RecordNotFoundError(f"approval request {request_id!r} not found")


class ApprovalDecisionRepository(BaseRepository[ApprovalDecisionRecord]):
    _COLUMNS = (
        "id",
        "request_id",
        "decision",
        "decided_by",
        "reason",
        "decided_at",
        "metadata",
    )

    def _params(self, decision: ApprovalDecisionRecord) -> dict[str, Any]:
        data = decision.model_dump(mode="json")
        data["metadata"] = _json(data["metadata"])
        return {column: data[column] for column in self._COLUMNS}

    def _model(self, row: sqlite3.Row) -> ApprovalDecisionRecord:
        data = _row_to_dict(row)
        data["metadata"] = _load_json(data["metadata"])
        return ApprovalDecisionRecord.model_validate(data)

    def add(
        self,
        decision: ApprovalDecisionRecord,
        *,
        connection: sqlite3.Connection | None = None,
    ) -> ApprovalDecisionRecord:
        columns = ", ".join(self._COLUMNS)
        placeholders = ", ".join(f":{column}" for column in self._COLUMNS)
        sql = f"INSERT INTO approval_decisions ({columns}) VALUES ({placeholders})"
        with self._transaction(connection) as active:
            try:
                active.execute(sql, self._params(decision))
            except sqlite3.IntegrityError as exc:
                raise DuplicateRecordError(
                    f"approval decision {decision.id!r} or request already recorded"
                ) from exc
        return decision

    def get_for_request(
        self, request_id: str, *, connection: sqlite3.Connection | None = None
    ) -> ApprovalDecisionRecord | None:
        with self._transaction(connection) as active:
            row = active.execute(
                "SELECT * FROM approval_decisions WHERE request_id = ?", (request_id,)
            ).fetchone()
        return self._model(row) if row is not None else None


class AuditEventRepository(BaseRepository[AuditEvent]):
    _COLUMNS = (
        "id",
        "occurred_at",
        "event_type",
        "actor_id",
        "actor_type",
        "entity_type",
        "entity_id",
        "metadata",
        "correlation_id",
    )

    def _params(self, event: AuditEvent) -> dict[str, Any]:
        data = event.model_dump(mode="json")
        data["metadata"] = _json(data["metadata"])
        return {column: data.get(column) for column in self._COLUMNS}

    def _model(self, row: sqlite3.Row) -> AuditEvent:
        data = _row_to_dict(row)
        data["metadata"] = _load_json(data["metadata"])
        return AuditEvent.model_validate(data)

    def append(
        self, event: AuditEvent, *, connection: sqlite3.Connection | None = None
    ) -> AuditEvent:
        columns = ", ".join(self._COLUMNS)
        placeholders = ", ".join(f":{column}" for column in self._COLUMNS)
        sql = f"INSERT INTO audit_events ({columns}) VALUES ({placeholders})"
        with self._transaction(connection) as active:
            try:
                active.execute(sql, self._params(event))
            except sqlite3.IntegrityError as exc:
                raise DuplicateRecordError(f"audit event {event.id!r} already exists") from exc
        return event

    def list(
        self,
        *,
        event_type: AuditEventType | None = None,
        entity_type: str | None = None,
        entity_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
        connection: sqlite3.Connection | None = None,
    ) -> list[AuditEvent]:
        clauses: list[str] = []
        params: list[Any] = []
        if event_type is not None:
            clauses.append("event_type = ?")
            params.append(event_type.value)
        if entity_type is not None:
            clauses.append("entity_type = ?")
            params.append(entity_type)
        if entity_id is not None:
            clauses.append("entity_id = ?")
            params.append(entity_id)
        sql = "SELECT * FROM audit_events"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY occurred_at DESC, id ASC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        with self._transaction(connection) as active:
            rows = active.execute(sql, params).fetchall()
        return [self._model(row) for row in rows]

    def list_after(
        self,
        *,
        occurred_at: str,
        event_id: str,
        limit: int = 100,
        connection: sqlite3.Connection | None = None,
    ) -> list[AuditEvent]:
        """Read the next chronological page after a stable (timestamp, ID) cursor."""
        if limit < 1:
            raise ValueError("limit must be positive")
        with self._transaction(connection) as active:
            rows = active.execute(
                """
                SELECT * FROM audit_events
                WHERE occurred_at > ?
                   OR (occurred_at = ? AND id > ?)
                ORDER BY occurred_at ASC, id ASC
                LIMIT ?
                """,
                (occurred_at, occurred_at, event_id, limit),
            ).fetchall()
        return [self._model(row) for row in rows]

    def count(
        self,
        *,
        event_type: AuditEventType | None = None,
        connection: sqlite3.Connection | None = None,
    ) -> int:
        sql = "SELECT COUNT(*) FROM audit_events"
        params: list[Any] = []
        if event_type is not None:
            sql += " WHERE event_type = ?"
            params.append(event_type.value)
        with self._transaction(connection) as active:
            row = active.execute(sql, params).fetchone()
        return int(row[0])
