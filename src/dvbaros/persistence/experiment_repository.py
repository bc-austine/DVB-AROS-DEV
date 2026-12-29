"""SQLite persistence for the persistent experiment registry.

The tables are added with an idempotent, version-gated additive schema step that
does not alter the core ``schema_meta`` version. This keeps existing databases
and their recorded schema version untouched while adding new tables safely.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from dvbaros.domain.enums import ExperimentStatus
from dvbaros.domain.experiment import ExperimentRecord, validate_transition
from dvbaros.domain.models import ExperimentResult, ExperimentSpecification, _to_utc
from dvbaros.persistence.database import Database
from dvbaros.persistence.errors import (
    DuplicateRecordError,
    ImmutableExperimentFieldError,
    RecordNotFoundError,
)
from dvbaros.persistence.repositories import (
    BaseRepository,
    _json,
    _load_json,
    _row_to_dict,
)

def _utc_text(value: datetime | str | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return _to_utc(value).isoformat()
    return _to_utc(value).isoformat()


def _status_value(status: ExperimentStatus | str) -> str:
    return status.value if isinstance(status, ExperimentStatus) else str(status)


class ExperimentRepository(BaseRepository[ExperimentRecord]):
    """Repository for experiment lifecycle records and their result metadata."""

    _SPEC_COLUMNS = (
        "id",
        "objective",
        "code_commit",
        "dataset_reference",
        "dataset_version_id",
        "dataset_version",
        "dataset_hash",
        "dependency_specification_reference",
        "environment_id",
        "seed",
        "configuration",
        "status",
        "created_at",
        "metadata",
    )
    _LIFECYCLE_COLUMNS = (
        "updated_at",
        "started_at",
        "ended_at",
        "evidence_metadata",
    )
    _ARCHIVE_COLUMNS = ("archived_at", "archived_by", "archive_reason")
    _COLUMNS = _SPEC_COLUMNS + _LIFECYCLE_COLUMNS + _ARCHIVE_COLUMNS

    # Only descriptive fields may be replaced by the general update path.
    # Identity, creation metadata and every lifecycle column are reserved for
    # the validated transition path in ExperimentRegistryService.
    _DETAIL_COLUMNS = tuple(
        column
        for column in _SPEC_COLUMNS
        if column not in {"id", "created_at", "status"}
    )
    _PROTECTED_COLUMNS = (
        "id",
        "created_at",
        "status",
        "updated_at",
        "started_at",
        "ended_at",
        "evidence_metadata",
        "archived_at",
        "archived_by",
        "archive_reason",
    )

    _RESULT_COLUMNS = (
        "id",
        "experiment_id",
        "status",
        "metrics",
        "evidence_locations",
        "started_at",
        "ended_at",
        "verification_status",
        "verified_by",
        "created_at",
        "metadata",
    )

    @classmethod
    def ensure_schema(cls, database: Database) -> None:
        """Initialise only the central versioned schema; no side-channel DDL."""
        database.initialize()

    def _params(self, record: ExperimentRecord) -> dict[str, Any]:
        data = record.specification.model_dump(mode="json")
        params = {column: data[column] for column in self._SPEC_COLUMNS}
        params["configuration"] = _json(params["configuration"])
        params["metadata"] = _json(params["metadata"])
        params["updated_at"] = _utc_text(record.updated_at)
        params["started_at"] = _utc_text(record.started_at)
        params["ended_at"] = _utc_text(record.ended_at)
        params["evidence_metadata"] = _json(record.evidence_metadata)
        params["archived_at"] = _utc_text(record.archived_at)
        params["archived_by"] = record.archived_by
        params["archive_reason"] = record.archive_reason
        return params

    def _model(self, row: sqlite3.Row) -> ExperimentRecord:
        data = _row_to_dict(row)
        spec_data = {column: data[column] for column in self._SPEC_COLUMNS}
        spec_data["configuration"] = _load_json(spec_data["configuration"])
        spec_data["metadata"] = _load_json(spec_data["metadata"])
        return ExperimentRecord(
            specification=ExperimentSpecification.model_validate(spec_data),
            updated_at=data["updated_at"],
            started_at=data["started_at"],
            ended_at=data["ended_at"],
            evidence_metadata=_load_json(data["evidence_metadata"]),
            archived_at=data["archived_at"],
            archived_by=data["archived_by"],
            archive_reason=data["archive_reason"],
        )

    def add(
        self, record: ExperimentRecord, *, connection: sqlite3.Connection | None = None
    ) -> ExperimentRecord:
        record=ExperimentRecord.model_validate(record.model_dump(mode="python"))
        columns = ", ".join(self._COLUMNS)
        placeholders = ", ".join(f":{column}" for column in self._COLUMNS)
        sql = f"INSERT INTO experiment_records ({columns}) VALUES ({placeholders})"
        with self._transaction(connection) as active:
            try:
                active.execute(sql, self._params(record))
            except sqlite3.IntegrityError as exc:
                raise DuplicateRecordError(
                    f"experiment {record.specification.id!r} already exists"
                ) from exc
        return record

    def get(
        self, experiment_id: str, *, connection: sqlite3.Connection | None = None
    ) -> ExperimentRecord | None:
        with self._transaction(connection) as active:
            row = active.execute(
                "SELECT * FROM experiment_records WHERE id = ?", (experiment_id,)
            ).fetchone()
        return self._model(row) if row is not None else None

    def get_or_raise(
        self, experiment_id: str, *, connection: sqlite3.Connection | None = None
    ) -> ExperimentRecord:
        record = self.get(experiment_id, connection=connection)
        if record is None:
            raise RecordNotFoundError(f"experiment {experiment_id!r} not found")
        return record

    def list(
        self,
        *,
        status: ExperimentStatus | str | None = None,
        dataset_reference: str | None = None,
        dataset_version: str | None = None,
        environment_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
        connection: sqlite3.Connection | None = None,
    ) -> list[ExperimentRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if status is not None:
            clauses.append("status = ?")
            params.append(_status_value(status))
        if dataset_reference is not None:
            clauses.append("dataset_reference = ?")
            params.append(dataset_reference)
        if dataset_version is not None:
            clauses.append("dataset_version = ?")
            params.append(dataset_version)
        if environment_id is not None:
            clauses.append("environment_id = ?")
            params.append(environment_id)
        sql = "SELECT * FROM experiment_records"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC, id ASC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        with self._transaction(connection) as active:
            rows = active.execute(sql, params).fetchall()
        return [self._model(row) for row in rows]

    def update(
        self, record: ExperimentRecord, *, connection: sqlite3.Connection | None = None
    ) -> ExperimentRecord:
        """Replace only descriptive fields of an existing experiment.

        Identity, creation metadata and all lifecycle state (status, run-window
        timestamps and evidence metadata) are immutable on this path. Protected
        values are compared with the persisted record inside one transaction,
        and the generated SQL never lists them in its SET clause. Lifecycle
        changes must go through :meth:`update_status`, which validates them, or
        the service's ``transition()`` method.
        """
        record=ExperimentRecord.model_validate(record.model_dump(mode="python"))
        record=ExperimentRecord.model_validate(record.model_dump(mode="python"))
        experiment_id = record.specification.id
        with self._transaction(connection) as active:
            row = active.execute(
                "SELECT * FROM experiment_records WHERE id = ?", (experiment_id,)
            ).fetchone()
            if row is None:
                raise RecordNotFoundError(f"experiment {experiment_id!r} not found")
            persisted = self._params(self._model(row))
            if persisted["archived_at"] is not None:
                raise ImmutableExperimentFieldError("archived experiments are immutable")
            proposed = self._params(record)
            if any(
                persisted[column] != proposed[column]
                for column in self._PROTECTED_COLUMNS
            ):
                raise ImmutableExperimentFieldError(
                    "update() cannot change experiment identity, creation metadata "
                    "or lifecycle fields"
                )
            assignments = ", ".join(
                f"{column} = :{column}" for column in self._DETAIL_COLUMNS
            )
            sql = f"UPDATE experiment_records SET {assignments} WHERE id = :id"
            active.execute(sql, proposed)
        return self.get(experiment_id, connection=connection)  # type: ignore[return-value]

    def update_status(
        self,
        experiment_id: str,
        status: ExperimentStatus,
        *,
        updated_at: datetime,
        started_at: datetime | None = None,
        ended_at: datetime | None = None,
        connection: sqlite3.Connection | None = None,
    ) -> None:
        """Update lifecycle columns atomically with explicit, bound parameters.

        Both the forward transition rule and the resulting status/window
        consistency are validated against the persisted record before any write,
        so direct repository use cannot bypass the service's guarantees.
        """
        with self._transaction(connection) as active:
            row = active.execute(
                "SELECT * FROM experiment_records WHERE id = ?", (experiment_id,)
            ).fetchone()
            if row is None:
                raise RecordNotFoundError(f"experiment {experiment_id!r} not found")
            current = self._model(row)
            validate_transition(current.specification.status, status)
            ExperimentRecord(
                specification=current.specification.model_copy(update={"status": status}),
                updated_at=_utc_text(updated_at),  # type: ignore[arg-type]
                started_at=_utc_text(started_at),
                ended_at=_utc_text(ended_at),
                evidence_metadata=current.evidence_metadata,
                archived_at=current.archived_at,
                archived_by=current.archived_by,
                archive_reason=current.archive_reason,
            )
            cursor = active.execute(
                "UPDATE experiment_records SET status = ?, updated_at = ?, "
                "started_at = ?, ended_at = ? WHERE id = ?",
                (
                    status.value,
                    _utc_text(updated_at),
                    _utc_text(started_at),
                    _utc_text(ended_at),
                    experiment_id,
                ),
            )
            if cursor.rowcount == 0:
                raise RecordNotFoundError(f"experiment {experiment_id!r} not found")

    def update_evidence_metadata(
        self,
        experiment_id: str,
        evidence_metadata: dict[str, Any],
        *,
        connection: sqlite3.Connection | None = None,
    ) -> None:
        """Persist validated, non-secret evidence metadata for an experiment."""
        with self._transaction(connection) as active:
            row=active.execute("SELECT * FROM experiment_records WHERE id = ?",(experiment_id,)).fetchone()
            if row is None:raise RecordNotFoundError(f"experiment {experiment_id!r} not found")
            current=self._model(row)
            if current.archived_at is not None:raise ImmutableExperimentFieldError("archived experiments are immutable")
            validated=ExperimentRecord(specification=current.specification,updated_at=current.updated_at,started_at=current.started_at,ended_at=current.ended_at,evidence_metadata=evidence_metadata,archived_at=current.archived_at,archived_by=current.archived_by,archive_reason=current.archive_reason)
            active.execute("UPDATE experiment_records SET evidence_metadata = ? WHERE id = ?",(_json(validated.evidence_metadata),experiment_id))

    def archive(self,experiment_id:str,*,archived_at:datetime,archived_by:str,archive_reason:str,connection:sqlite3.Connection|None=None)->ExperimentRecord:
        """Archive a terminal experiment without deleting its history."""
        with self._transaction(connection) as active:
            row=active.execute("SELECT * FROM experiment_records WHERE id = ?",(experiment_id,)).fetchone()
            if row is None:raise RecordNotFoundError(f"experiment {experiment_id!r} not found")
            current=self._model(row)
            if current.archived_at is not None:raise ImmutableExperimentFieldError("experiment is already archived")
            from dvbaros.redaction import redact_sensitive_text
            archive_reason=redact_sensitive_text(archive_reason).strip()
            if not archive_reason:raise ValueError("archive reason is required")
            updated=ExperimentRecord(specification=current.specification,updated_at=current.updated_at,started_at=current.started_at,ended_at=current.ended_at,evidence_metadata=current.evidence_metadata,archived_at=archived_at,archived_by=archived_by,archive_reason=archive_reason)
            active.execute("UPDATE experiment_records SET archived_at=?,archived_by=?,archive_reason=? WHERE id=?",( _utc_text(archived_at),archived_by,archive_reason,experiment_id))
            return updated

    def _result_params(self, result: ExperimentResult) -> dict[str, Any]:
        data = result.model_dump(mode="json")
        data["metrics"] = _json(data["metrics"])
        data["evidence_locations"] = _json(data["evidence_locations"])
        data["metadata"] = _json(data["metadata"])
        return {column: data[column] for column in self._RESULT_COLUMNS}

    def _result_model(self, row: sqlite3.Row) -> ExperimentResult:
        data = _row_to_dict(row)
        data["metrics"] = _load_json(data["metrics"])
        data["evidence_locations"] = _load_json(data["evidence_locations"])
        data["metadata"] = _load_json(data["metadata"])
        return ExperimentResult.model_validate(data)

    def add_result(
        self, result: ExperimentResult, *, connection: sqlite3.Connection | None = None
    ) -> ExperimentResult:
        result=ExperimentResult.model_validate(result.model_dump(mode="python"))
        columns = ", ".join(self._RESULT_COLUMNS)
        placeholders = ", ".join(f":{column}" for column in self._RESULT_COLUMNS)
        sql = f"INSERT INTO experiment_results ({columns}) VALUES ({placeholders})"
        with self._transaction(connection) as active:
            experiment=active.execute("SELECT archived_at FROM experiment_records WHERE id=?",(result.experiment_id,)).fetchone()
            if experiment is None:raise RecordNotFoundError(f"experiment {result.experiment_id!r} not found")
            if experiment["archived_at"] is not None:raise ImmutableExperimentFieldError("archived experiments are immutable")
            try:
                active.execute(sql, self._result_params(result))
            except sqlite3.IntegrityError as exc:
                raise DuplicateRecordError(
                    f"result {result.id!r} or experiment result already exists"
                ) from exc
        return result

    def get_result(
        self, experiment_id: str, *, connection: sqlite3.Connection | None = None
    ) -> ExperimentResult | None:
        with self._transaction(connection) as active:
            row = active.execute(
                "SELECT * FROM experiment_results WHERE experiment_id = ?",
                (experiment_id,),
            ).fetchone()
        return self._result_model(row) if row is not None else None

    def update_result(
        self, result: ExperimentResult, *, connection: sqlite3.Connection | None = None
    ) -> ExperimentResult:
        result=ExperimentResult.model_validate(result.model_dump(mode="python"))
        assignments = ", ".join(
            f"{column} = :{column}" for column in self._RESULT_COLUMNS[1:]
        )
        sql = f"UPDATE experiment_results SET {assignments} WHERE id = :id"
        with self._transaction(connection) as active:
            experiment=active.execute("SELECT archived_at FROM experiment_records WHERE id=?",(result.experiment_id,)).fetchone()
            if experiment is None:raise RecordNotFoundError(f"experiment {result.experiment_id!r} not found")
            if experiment["archived_at"] is not None:raise ImmutableExperimentFieldError("archived experiments are immutable")
            cursor = active.execute(sql, self._result_params(result))
            if cursor.rowcount == 0:
                raise RecordNotFoundError(f"result {result.id!r} not found")
        return result
