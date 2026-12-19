"""Portable CRCE checkpoint bundles for ephemeral GitHub Actions runners."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from dvbaros.domain.models import AuditEvent, Checkpoint, HandoverPackage
from dvbaros.persistence.continuity_repository import (
    CheckpointRepository,
    HandoverPackageRepository,
)
from dvbaros.persistence.database import Database
from dvbaros.persistence.repositories import AuditEventRepository
from dvbaros.redaction import SafeMessageError
from dvbaros.services.audit_service import AuditService
from dvbaros.services.checkpoint import CheckpointService


class CheckpointSnapshotError(SafeMessageError):
    """Raised when a portable checkpoint bundle is invalid or conflicts with CRCE."""


@dataclass(frozen=True, slots=True)
class SnapshotImportResult:
    checkpoint_imported: bool
    handover_imported: bool
    audit_events_imported: int


class CheckpointSnapshotService:
    """Export real CRCE records and import them idempotently into a local database."""

    SCHEMA_VERSION = 1

    def __init__(self, database: Database) -> None:
        self._database = database

    @classmethod
    def create_bundle(
        cls,
        database: Database,
        *,
        task_id: str,
        job_id: str,
        code_commit: str,
        location: str,
        summary: str,
        from_specialist_id: str,
        to_specialist_id: str,
        context_reference: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Use CheckpointService.save, then export its checkpoint, handover and audit."""
        database.initialize()
        audit = AuditService(database)
        checkpoint_service = CheckpointService(
            CheckpointRepository(database),
            HandoverPackageRepository(database),
            audit,
        )
        checkpoint, handover = checkpoint_service.save(
            task_id=task_id,
            job_id=job_id,
            code_commit=code_commit,
            location=location,
            summary=summary,
            from_specialist_id=from_specialist_id,
            to_specialist_id=to_specialist_id,
            context_reference=context_reference,
            metadata=metadata or {},
        )
        task_events = AuditEventRepository(database).list(
            entity_type="task", entity_id=task_id, limit=10000
        )
        continuity_events = [
            event
            for event in task_events
            if event.metadata.get("checkpoint_id") == checkpoint.id
            or event.metadata.get("handover_id") == handover.id
        ]
        return cls.export_bundle(
            checkpoint=checkpoint,
            handover=handover,
            audit_events=continuity_events,
        )

    @classmethod
    def export_bundle(
        cls,
        *,
        checkpoint: Checkpoint,
        handover: HandoverPackage,
        audit_events: Sequence[AuditEvent],
    ) -> dict[str, Any]:
        if checkpoint.task_id != handover.task_id:
            raise CheckpointSnapshotError("checkpoint and handover task IDs do not match")
        if checkpoint.id not in handover.checkpoint_ids:
            raise CheckpointSnapshotError("handover does not reference its checkpoint")
        return {
            "schema_version": cls.SCHEMA_VERSION,
            "checkpoint": checkpoint.model_dump(mode="json"),
            "handover_package": handover.model_dump(mode="json"),
            "audit_events": [event.model_dump(mode="json") for event in audit_events],
        }

    def restore_bundle(
        self,
        bundle: Mapping[str, Any],
        *,
        expected_code_commit: str,
        actor_id: str,
    ) -> Checkpoint:
        """Import a bundle and resume only when its recorded commit matches exactly."""
        try:
            checkpoint = Checkpoint.model_validate(bundle["checkpoint"])
        except (KeyError, TypeError, ValueError) as exc:
            raise CheckpointSnapshotError("CRCE checkpoint bundle is invalid") from exc
        if checkpoint.code_commit != expected_code_commit:
            raise CheckpointSnapshotError(
                "checkpoint code commit does not match the checked-out recovery commit"
            )
        if not actor_id.strip():
            raise CheckpointSnapshotError("checkpoint restore requires an actor ID")

        self.import_bundle(bundle)
        checkpoint_service = CheckpointService(
            CheckpointRepository(self._database),
            HandoverPackageRepository(self._database),
            AuditService(self._database),
        )
        return checkpoint_service.resume_checkpoint(
            checkpoint.id,
            expected_code_commit=expected_code_commit,
            actor_id=actor_id,
        )

    def import_bundle(self, bundle: Mapping[str, Any]) -> SnapshotImportResult:
        if bundle.get("schema_version") != self.SCHEMA_VERSION:
            raise CheckpointSnapshotError("unsupported CRCE checkpoint bundle version")
        try:
            checkpoint = Checkpoint.model_validate(bundle["checkpoint"])
            handover = HandoverPackage.model_validate(bundle["handover_package"])
            audit_events = [
                AuditEvent.model_validate(item) for item in bundle["audit_events"]
            ]
        except (KeyError, TypeError, ValueError) as exc:
            raise CheckpointSnapshotError("CRCE checkpoint bundle is invalid") from exc

        if checkpoint.task_id != handover.task_id:
            raise CheckpointSnapshotError("checkpoint and handover task IDs do not match")
        if checkpoint.id not in handover.checkpoint_ids:
            raise CheckpointSnapshotError("handover does not reference its checkpoint")
        if any(
            event.entity_type != "task" or event.entity_id != checkpoint.task_id
            for event in audit_events
        ):
            raise CheckpointSnapshotError("audit event scope does not match checkpoint task")

        self._database.initialize()
        checkpoints = CheckpointRepository(self._database)
        handovers = HandoverPackageRepository(self._database)
        audit_repository = AuditEventRepository(self._database)
        checkpoint_imported = False
        handover_imported = False
        audit_imported = 0

        with self._database.transaction() as connection:
            existing_checkpoint = checkpoints.get(checkpoint.id, connection=connection)
            if existing_checkpoint is None:
                checkpoints.add(checkpoint, connection=connection)
                checkpoint_imported = True
            elif existing_checkpoint != checkpoint:
                raise CheckpointSnapshotError("checkpoint ID already exists with different data")

            existing_handovers = handovers.list_for_task(
                handover.task_id, connection=connection
            )
            existing_handover = next(
                (item for item in existing_handovers if item.id == handover.id), None
            )
            if existing_handover is None:
                handovers.add(handover, connection=connection)
                handover_imported = True
            elif existing_handover != handover:
                raise CheckpointSnapshotError("handover ID already exists with different data")

            existing_events = audit_repository.list(
                entity_type="task",
                entity_id=checkpoint.task_id,
                limit=10000,
                connection=connection,
            )
            events_by_id = {event.id: event for event in existing_events}
            for event in audit_events:
                existing_event = events_by_id.get(event.id)
                if existing_event is None:
                    audit_repository.append(event, connection=connection)
                    audit_imported += 1
                elif existing_event != event:
                    raise CheckpointSnapshotError(
                        "audit event ID already exists with different data"
                    )

        return SnapshotImportResult(
            checkpoint_imported=checkpoint_imported,
            handover_imported=handover_imported,
            audit_events_imported=audit_imported,
        )
