"""Persistence for task dependency edges (schema version 2)."""

from __future__ import annotations

import sqlite3
from typing import Any

from dvbaros.domain.enums import DependencyKind
from dvbaros.domain.models import TaskDependency
from dvbaros.persistence.database import Database
from dvbaros.persistence.errors import DuplicateRecordError, RecordNotFoundError
from dvbaros.persistence.repositories import (
    BaseRepository,
    _json,
    _load_json,
    _row_to_dict,
)


class TaskDependencyRepository(BaseRepository[TaskDependency]):
    _COLUMNS = (
        "id",
        "task_id",
        "depends_on_task_id",
        "kind",
        "created_at",
        "metadata",
    )

    def _params(self, edge: TaskDependency) -> dict[str, Any]:
        data = edge.model_dump(mode="json")
        data["metadata"] = _json(data["metadata"])
        return {column: data[column] for column in self._COLUMNS}

    def _model(self, row: sqlite3.Row) -> TaskDependency:
        data = _row_to_dict(row)
        data["metadata"] = _load_json(data["metadata"])
        return TaskDependency.model_validate(data)

    def add(
        self, edge: TaskDependency, *, connection: sqlite3.Connection | None = None
    ) -> TaskDependency:
        columns = ", ".join(self._COLUMNS)
        placeholders = ", ".join(f":{column}" for column in self._COLUMNS)
        sql = f"INSERT INTO task_dependencies ({columns}) VALUES ({placeholders})"
        with self._transaction(connection) as active:
            try:
                active.execute(sql, self._params(edge))
            except sqlite3.IntegrityError as exc:
                raise DuplicateRecordError(
                    f"dependency {edge.id!r} or edge already exists"
                ) from exc
        return edge

    def get(
        self, dependency_id: str, *, connection: sqlite3.Connection | None = None
    ) -> TaskDependency | None:
        with self._transaction(connection) as active:
            row = active.execute(
                "SELECT * FROM task_dependencies WHERE id = ?", (dependency_id,)
            ).fetchone()
        return self._model(row) if row is not None else None

    def list_for_task(
        self,
        task_id: str,
        *,
        kind: DependencyKind | None = None,
        connection: sqlite3.Connection | None = None,
    ) -> list[TaskDependency]:
        sql = "SELECT * FROM task_dependencies WHERE task_id = ?"
        params: list[Any] = [task_id]
        if kind is not None:
            sql += " AND kind = ?"
            params.append(kind.value)
        sql += " ORDER BY created_at ASC, id ASC"
        with self._transaction(connection) as active:
            rows = active.execute(sql, params).fetchall()
        return [self._model(row) for row in rows]

    def list_all(
        self, *, connection: sqlite3.Connection | None = None
    ) -> list[TaskDependency]:
        with self._transaction(connection) as active:
            rows = active.execute(
                "SELECT * FROM task_dependencies ORDER BY created_at ASC, id ASC"
            ).fetchall()
        return [self._model(row) for row in rows]

    def delete(
        self, dependency_id: str, *, connection: sqlite3.Connection | None = None
    ) -> None:
        with self._transaction(connection) as active:
            cursor = active.execute(
                "DELETE FROM task_dependencies WHERE id = ?", (dependency_id,)
            )
            if cursor.rowcount == 0:
                raise RecordNotFoundError(f"dependency {dependency_id!r} not found")
