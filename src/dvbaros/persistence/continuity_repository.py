"""Persistence for checkpoints and handover packages (schema version 3)."""

from __future__ import annotations

import sqlite3
from typing import Any

from dvbaros.domain.enums import CheckpointStatus, HandoverStatus
from dvbaros.domain.models import Checkpoint, HandoverPackage
from dvbaros.persistence.database import Database
from dvbaros.persistence.errors import DuplicateRecordError, RecordNotFoundError
from dvbaros.persistence.repositories import (
    BaseRepository,
    _json,
    _load_json,
    _row_to_dict,
)


class CheckpointRepository(BaseRepository[Checkpoint]):
    _COLUMNS = (
        "id",
        "job_id",
        "task_id",
        "status",
        "location",
        "code_commit",
        "created_at",
        "metadata",
    )

    def _params(self, checkpoint: Checkpoint) -> dict[str, Any]:
        data = checkpoint.model_dump(mode="json")
        data["metadata"] = _json(data["metadata"])
        return {column: data[column] for column in self._COLUMNS}

    def _model(self, row: sqlite3.Row) -> Checkpoint:
        data = _row_to_dict(row)
        data["metadata"] = _load_json(data["metadata"])
        return Checkpoint.model_validate(data)

    def add(
        self, checkpoint: Checkpoint, *, connection: sqlite3.Connection | None = None
    ) -> Checkpoint:
        columns = ", ".join(self._COLUMNS)
        placeholders = ", ".join(f":{column}" for column in self._COLUMNS)
        sql = f"INSERT INTO checkpoints ({columns}) VALUES ({placeholders})"
        with self._transaction(connection) as active:
            try:
                active.execute(sql, self._params(checkpoint))
            except sqlite3.IntegrityError as exc:
                raise DuplicateRecordError(
                    f"checkpoint {checkpoint.id!r} already exists"
                ) from exc
        return checkpoint

    def get(
        self, checkpoint_id: str, *, connection: sqlite3.Connection | None = None
    ) -> Checkpoint | None:
        with self._transaction(connection) as active:
            row = active.execute(
                "SELECT * FROM checkpoints WHERE id = ?", (checkpoint_id,)
            ).fetchone()
        return self._model(row) if row is not None else None

    def list_for_task(
        self,
        task_id: str,
        *,
        status: CheckpointStatus | None = None,
        connection: sqlite3.Connection | None = None,
    ) -> list[Checkpoint]:
        sql = "SELECT * FROM checkpoints WHERE task_id = ?"
        params: list[Any] = [task_id]
        if status is not None:
            sql += " AND status = ?"
            params.append(status.value)
        sql += " ORDER BY created_at DESC, id ASC"
        with self._transaction(connection) as active:
            rows = active.execute(sql, params).fetchall()
        return [self._model(row) for row in rows]

    def latest_valid(
        self, task_id: str, *, connection: sqlite3.Connection | None = None
    ) -> Checkpoint | None:
        records = self.list_for_task(
            task_id, status=CheckpointStatus.CREATED, connection=connection
        )
        return records[0] if records else None

    def update_status(
        self,
        checkpoint_id: str,
        status: CheckpointStatus,
        *,
        connection: sqlite3.Connection | None = None,
    ) -> None:
        with self._transaction(connection) as active:
            cursor = active.execute(
                "UPDATE checkpoints SET status = ? WHERE id = ?",
                (status.value, checkpoint_id),
            )
            if cursor.rowcount == 0:
                raise RecordNotFoundError(f"checkpoint {checkpoint_id!r} not found")


class HandoverPackageRepository(BaseRepository[HandoverPackage]):
    _COLUMNS = (
        "id",
        "task_id",
        "from_specialist_id",
        "to_specialist_id",
        "status",
        "summary",
        "context_reference",
        "checkpoint_ids",
        "created_at",
        "metadata",
    )

    def _params(self, package: HandoverPackage) -> dict[str, Any]:
        data = package.model_dump(mode="json")
        data["metadata"] = _json(data["metadata"])
        data["checkpoint_ids"] = _json(data["checkpoint_ids"])
        return {column: data.get(column) for column in self._COLUMNS}

    def _model(self, row: sqlite3.Row) -> HandoverPackage:
        data = _row_to_dict(row)
        data["metadata"] = _load_json(data["metadata"])
        data["checkpoint_ids"] = _load_json(data["checkpoint_ids"])
        return HandoverPackage.model_validate(data)

    def add(
        self, package: HandoverPackage, *, connection: sqlite3.Connection | None = None
    ) -> HandoverPackage:
        columns = ", ".join(self._COLUMNS)
        placeholders = ", ".join(f":{column}" for column in self._COLUMNS)
        sql = f"INSERT INTO handover_packages ({columns}) VALUES ({placeholders})"
        with self._transaction(connection) as active:
            try:
                active.execute(sql, self._params(package))
            except sqlite3.IntegrityError as exc:
                raise DuplicateRecordError(
                    f"handover package {package.id!r} already exists"
                ) from exc
        return package

    def list_for_task(
        self,
        task_id: str,
        *,
        status: HandoverStatus | None = None,
        connection: sqlite3.Connection | None = None,
    ) -> list[HandoverPackage]:
        sql = "SELECT * FROM handover_packages WHERE task_id = ?"
        params: list[Any] = [task_id]
        if status is not None:
            sql += " AND status = ?"
            params.append(status.value)
        sql += " ORDER BY created_at DESC, id ASC"
        with self._transaction(connection) as active:
            rows = active.execute(sql, params).fetchall()
        return [self._model(row) for row in rows]
