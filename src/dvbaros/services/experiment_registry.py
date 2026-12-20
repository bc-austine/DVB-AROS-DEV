"""Application service for the persistent experiment registry.

The service owns lifecycle transitions, timestamp assignment and input
validation. All persistence is parameterised and each state change is performed
inside a single transaction so a failed operation leaves no partial record.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any

from dvbaros.domain.enums import ExperimentStatus, VerificationStatus
from dvbaros.domain.experiment import (
    TERMINAL_EXPERIMENT_STATUSES,
    ExperimentLifecycleError,
    ExperimentRecord,
    validate_transition,
)
from dvbaros.domain.models import (
    ExperimentResult,
    ExperimentSpecification,
    JsonObject,
    _to_utc,
    utc_now,
)
from dvbaros.persistence.database import Database
from dvbaros.persistence.experiment_repository import ExperimentRepository


class ExperimentRegistryService:
    """Create, retrieve, filter and transition persisted experiments."""

    def __init__(
        self,
        database: Database,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._database = database
        self._clock = clock
        self._repository = ExperimentRepository(database)
        ExperimentRepository.ensure_schema(database)

    @property
    def repository(self) -> ExperimentRepository:
        return self._repository

    def _now(self) -> datetime:
        return _to_utc(self._clock())

    def create(self, specification: ExperimentSpecification) -> ExperimentRecord:
        """Persist a new experiment, which must begin in the planned state."""
        if specification.status is not ExperimentStatus.PLANNED:
            raise ExperimentLifecycleError(
                "a new experiment must start in the planned state"
            )
        record = ExperimentRecord(
            specification=specification,
            updated_at=specification.created_at,
            started_at=None,
            ended_at=None,
            evidence_metadata={},
        )
        return self._repository.add(record)

    def get(self, experiment_id: str) -> ExperimentRecord | None:
        return self._repository.get(experiment_id)

    def get_or_raise(self, experiment_id: str) -> ExperimentRecord:
        return self._repository.get_or_raise(experiment_id)

    def list(
        self,
        *,
        status: ExperimentStatus | str | None = None,
        dataset_reference: str | None = None,
        dataset_version: str | None = None,
        environment_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ExperimentRecord]:
        return self._repository.list(
            status=status,
            dataset_reference=dataset_reference,
            dataset_version=dataset_version,
            environment_id=environment_id,
            limit=limit,
            offset=offset,
        )

    def update(self, record: ExperimentRecord) -> ExperimentRecord:
        """Replace only descriptive fields of a stored experiment.

        This is deliberately *not* a lifecycle API. Identity, creation metadata,
        status, run-window timestamps and evidence metadata are immutable here;
        attempting to change any of them raises ``ImmutableExperimentFieldError``
        and leaves the database unchanged. Use :meth:`transition` for every
        status change so the forward-only rules, timestamps and result record
        are written together in one validated transaction.
        """
        return self._repository.update(record)

    def delete(self, experiment_id: str) -> None:
        return self._repository.delete(experiment_id)

    def _record_result(
        self,
        record: ExperimentRecord,
        *,
        status: ExperimentStatus,
        started_at: datetime,
        ended_at: datetime | None,
        metrics: dict[str, int | float | str] | None,
        evidence_locations: Sequence[str] | None,
        verification_status: VerificationStatus,
        verified_by: str | None,
        metadata: JsonObject | None,
        created_at: datetime,
        connection: Any,
    ) -> None:
        existing = self._repository.get_result(
            record.specification.id, connection=connection
        )
        if existing is None:
            result = ExperimentResult(
                id=f"{record.specification.id}-result",
                experiment_id=record.specification.id,
                status=status,
                metrics=metrics or {},
                evidence_locations=list(evidence_locations or []),
                started_at=started_at,
                ended_at=ended_at,
                verification_status=verification_status,
                verified_by=verified_by,
                created_at=created_at,
                metadata=metadata or {},
            )
            self._repository.add_result(result, connection=connection)
            return

        updated = ExperimentResult(
            **{
                **existing.model_dump(mode="python"),
                "status": status,
                "metrics": (
                    existing.metrics if metrics is None else metrics
                ),
                "evidence_locations": (
                    existing.evidence_locations
                    if evidence_locations is None
                    else list(evidence_locations)
                ),
                "ended_at": ended_at,
                "verification_status": verification_status,
                "verified_by": verified_by,
                "metadata": existing.metadata if metadata is None else metadata,
            }
        )
        self._repository.update_result(updated, connection=connection)

    def transition(
        self,
        experiment_id: str,
        target: ExperimentStatus,
        *,
        metrics: dict[str, int | float | str] | None = None,
        evidence_locations: Sequence[str] | None = None,
        metadata: JsonObject | None = None,
        verification_status: VerificationStatus = VerificationStatus.NOT_REVIEWED,
        verified_by: str | None = None,
    ) -> ExperimentRecord:
        """Apply one validated lifecycle transition as a single transaction."""
        with self._repository.transaction() as connection:
            current = self._repository.get_or_raise(
                experiment_id, connection=connection
            )
            validate_transition(current.specification.status, target)

            now = self._now()
            started_at = current.started_at
            if target is ExperimentStatus.RUNNING and started_at is None:
                started_at = now
            ended_at = current.ended_at
            if target in TERMINAL_EXPERIMENT_STATUSES and ended_at is None:
                # A cancellation from "planned" has no run window; record the
                # cancellation instant for both bounds so the record stays
                # internally consistent and the result remains well formed.
                if started_at is None:
                    started_at = now
                ended_at = now

            self._repository.update_status(
                experiment_id,
                target,
                updated_at=now,
                started_at=started_at,
                ended_at=ended_at,
                connection=connection,
            )
            evidence_metadata = dict(current.evidence_metadata)
            evidence_metadata["last_transition"] = (
                f"{current.specification.status.value}->{target.value}"
            )
            self._repository.update_evidence_metadata(
                experiment_id, evidence_metadata, connection=connection
            )
            self._record_result(
                current,
                status=target,
                started_at=started_at or now,
                ended_at=ended_at,
                metrics=metrics,
                evidence_locations=evidence_locations,
                verification_status=verification_status,
                verified_by=verified_by,
                metadata=metadata,
                created_at=now,
                connection=connection,
            )
            return self._repository.get_or_raise(
                experiment_id, connection=connection
            )

    def record_evidence(
        self,
        experiment_id: str,
        *,
        metrics: dict[str, int | float | str],
        evidence_locations: Sequence[str] = (),
        metadata: JsonObject | None = None,
        verification_status: VerificationStatus = VerificationStatus.NOT_REVIEWED,
        verified_by: str | None = None,
    ) -> ExperimentResult:
        """Attach non-secret evidence to an existing experiment atomically."""
        with self._repository.transaction() as connection:
            record = self._repository.get_or_raise(
                experiment_id, connection=connection
            )
            existing = self._repository.get_result(
                experiment_id, connection=connection
            )
            now = self._now()
            self._record_result(
                record,
                status=record.specification.status,
                started_at=record.started_at or now,
                ended_at=record.ended_at,
                metrics=metrics,
                evidence_locations=evidence_locations,
                verification_status=verification_status,
                verified_by=verified_by,
                metadata=metadata,
                created_at=existing.created_at if existing is not None else now,
                connection=connection,
            )
            if metadata:
                evidence_metadata = dict(record.evidence_metadata)
                evidence_metadata.update(metadata)
                self._repository.update_evidence_metadata(
                    experiment_id, evidence_metadata, connection=connection
                )
            return self._repository.get_result(
                experiment_id, connection=connection
            )  # type: ignore[return-value]
