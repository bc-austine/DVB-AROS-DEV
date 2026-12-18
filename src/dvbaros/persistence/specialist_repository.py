"""Persistence for stable specialist identities (schema version 2)."""

from __future__ import annotations

import sqlite3
from typing import Any

from dvbaros.domain.enums import SpecialistStatus
from dvbaros.domain.models import Specialist
from dvbaros.persistence.database import Database
from dvbaros.persistence.errors import DuplicateRecordError, RecordNotFoundError
from dvbaros.persistence.repositories import (
    BaseRepository,
    _json,
    _load_json,
    _row_to_dict,
)


class SpecialistRepository(BaseRepository[Specialist]):
    _COLUMNS = (
        "id",
        "role",
        "display_name",
        "instructions",
        "status",
        "created_at",
        "metadata",
    )

    def _params(self, specialist: Specialist) -> dict[str, Any]:
        data = specialist.model_dump(mode="json")
        data["metadata"] = _json(data["metadata"])
        return {column: data[column] for column in self._COLUMNS}

    def _model(self, row: sqlite3.Row) -> Specialist:
        data = _row_to_dict(row)
        data["metadata"] = _load_json(data["metadata"])
        return Specialist.model_validate(data)

    def add(
        self, specialist: Specialist, *, connection: sqlite3.Connection | None = None
    ) -> Specialist:
        columns = ", ".join(self._COLUMNS)
        placeholders = ", ".join(f":{column}" for column in self._COLUMNS)
        sql = f"INSERT INTO specialists ({columns}) VALUES ({placeholders})"
        with self._transaction(connection) as active:
            try:
                active.execute(sql, self._params(specialist))
            except sqlite3.IntegrityError as exc:
                raise DuplicateRecordError(
                    f"specialist {specialist.id!r} already exists"
                ) from exc
        return specialist

    def get(
        self, specialist_id: str, *, connection: sqlite3.Connection | None = None
    ) -> Specialist | None:
        with self._transaction(connection) as active:
            row = active.execute(
                "SELECT * FROM specialists WHERE id = ?", (specialist_id,)
            ).fetchone()
        return self._model(row) if row is not None else None

    def get_or_raise(
        self, specialist_id: str, *, connection: sqlite3.Connection | None = None
    ) -> Specialist:
        specialist = self.get(specialist_id, connection=connection)
        if specialist is None:
            raise RecordNotFoundError(f"specialist {specialist_id!r} not found")
        return specialist

    def list(
        self,
        *,
        status: SpecialistStatus | None = None,
        connection: sqlite3.Connection | None = None,
    ) -> list[Specialist]:
        sql = "SELECT * FROM specialists"
        params: list[Any] = []
        if status is not None:
            sql += " WHERE status = ?"
            params.append(status.value)
        sql += " ORDER BY created_at ASC, id ASC"
        with self._transaction(connection) as active:
            rows = active.execute(sql, params).fetchall()
        return [self._model(row) for row in rows]
