"""Persistence for non-secret verification evidence (schema version 2)."""

from __future__ import annotations

import sqlite3
from typing import Any

from dvbaros.domain.enums import EvidenceStatus
from dvbaros.domain.models import EvidenceRecord
from dvbaros.persistence.database import Database
from dvbaros.persistence.errors import DuplicateRecordError
from dvbaros.persistence.repositories import (
    BaseRepository,
    _json,
    _load_json,
    _row_to_dict,
)


class EvidenceRepository(BaseRepository[EvidenceRecord]):
    _COLUMNS = (
        "id",
        "task_id",
        "evidence_type",
        "status",
        "command",
        "exit_code",
        "output_digest",
        "artefact_reference",
        "captured_at",
        "metadata",
    )

    def _params(self, record: EvidenceRecord) -> dict[str, Any]:
        data = record.model_dump(mode="json")
        data["metadata"] = _json(data["metadata"])
        return {column: data.get(column) for column in self._COLUMNS}

    def _model(self, row: sqlite3.Row) -> EvidenceRecord:
        data = _row_to_dict(row)
        data["metadata"] = _load_json(data["metadata"])
        return EvidenceRecord.model_validate(data)

    def add(
        self, record: EvidenceRecord, *, connection: sqlite3.Connection | None = None
    ) -> EvidenceRecord:
        columns = ", ".join(self._COLUMNS)
        placeholders = ", ".join(f":{column}" for column in self._COLUMNS)
        sql = f"INSERT INTO evidence_records ({columns}) VALUES ({placeholders})"
        with self._transaction(connection) as active:
            try:
                active.execute(sql, self._params(record))
            except sqlite3.IntegrityError as exc:
                raise DuplicateRecordError(f"evidence {record.id!r} already exists") from exc
        return record

    def list_for_task(
        self,
        task_id: str,
        *,
        evidence_type: str | None = None,
        status: EvidenceStatus | None = None,
        connection: sqlite3.Connection | None = None,
    ) -> list[EvidenceRecord]:
        sql = "SELECT * FROM evidence_records WHERE task_id = ?"
        params: list[Any] = [task_id]
        if evidence_type is not None:
            sql += " AND evidence_type = ?"
            params.append(evidence_type)
        if status is not None:
            sql += " AND status = ?"
            params.append(status.value)
        # Use rowid as a stable insertion-order tie-breaker when two
        # records share the same captured_at timestamp (e.g. fixed test clocks).
        sql += " ORDER BY captured_at DESC, rowid DESC"
        with self._transaction(connection) as active:
            rows = active.execute(sql, params).fetchall()
        return [self._model(row) for row in rows]

    def latest_for_task(
        self,
        task_id: str,
        *,
        evidence_type: str | None = None,
        status: EvidenceStatus | None = None,
        connection: sqlite3.Connection | None = None,
    ) -> EvidenceRecord | None:
        records = self.list_for_task(
            task_id,
            evidence_type=evidence_type,
            status=status,
            connection=connection,
        )
        return records[0] if records else None

    def list_recent(
        self, *, limit: int = 20, connection: sqlite3.Connection | None = None
    ) -> list[EvidenceRecord]:
        with self._transaction(connection) as active:
            rows = active.execute(
                "SELECT * FROM evidence_records ORDER BY captured_at DESC, id ASC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._model(row) for row in rows]
