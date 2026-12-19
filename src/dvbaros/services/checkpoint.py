"""Durable checkpoint, handover and bounded retry policy."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from dvbaros.domain.enums import (
    AuditActorType,
    AuditEventType,
    CheckpointStatus,
    HandoverStatus,
    RetryAction,
)
from dvbaros.domain.models import Checkpoint, HandoverPackage, JsonObject, utc_now
from dvbaros.persistence.continuity_repository import (
    CheckpointRepository,
    HandoverPackageRepository,
)
from dvbaros.redaction import SafeMessageError
from dvbaros.services.audit_service import AuditService


class ContinuityError(SafeMessageError):
    """Base class for checkpoint and handover failures."""


@dataclass(frozen=True, slots=True)
class RetryDecision:
    action: RetryAction
    attempt: int
    delay_seconds: int


class BoundedRetryPolicy:
    """Deterministic bounded retry with one fallback and a terminal state."""

    def __init__(self, *, max_attempts: int = 3) -> None:
        if max_attempts < 2:
            raise ValueError("max_attempts must be at least 2")
        self._max_attempts = max_attempts

    def decide(self, attempt: int) -> RetryDecision:
        if attempt < 1:
            raise ValueError("attempt starts at 1")
        if attempt >= self._max_attempts:
            return RetryDecision(RetryAction.TERMINAL, attempt, 0)
        if attempt == self._max_attempts - 1:
            return RetryDecision(RetryAction.FALLBACK, attempt, 0)
        return RetryDecision(RetryAction.RETRY, attempt, 2 ** (attempt - 1))


class CheckpointService:
    """Persist and validate continuity packages without external side effects."""

    def __init__(
        self,
        checkpoints: CheckpointRepository,
        handovers: HandoverPackageRepository,
        audit: AuditService,
        *,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._checkpoints = checkpoints
        self._handovers = handovers
        self._audit = audit
        self._id_factory = id_factory or (lambda: str(uuid.uuid4()))
        self._clock = clock or utc_now

    def save(
        self,
        *,
        task_id: str,
        job_id: str,
        code_commit: str,
        location: str,
        summary: str,
        from_specialist_id: str,
        to_specialist_id: str,
        context_reference: str | None = None,
        metadata: JsonObject | None = None,
    ) -> tuple[Checkpoint, HandoverPackage]:
        now = self._clock()
        checkpoint = Checkpoint(
            id=self._id_factory(),
            job_id=job_id,
            task_id=task_id,
            status=CheckpointStatus.CREATED,
            location=location,
            code_commit=code_commit,
            created_at=now,
            metadata=metadata or {},
        )
        package = HandoverPackage(
            id=self._id_factory(),
            task_id=task_id,
            from_specialist_id=from_specialist_id,
            to_specialist_id=to_specialist_id,
            status=HandoverStatus.VALID,
            summary=summary,
            context_reference=context_reference,
            checkpoint_ids=[checkpoint.id],
            created_at=now,
        )
        # Checkpoint, handover and both audit events form one durable unit.
        # A failure at any point rolls the entire save back.
        with self._checkpoints.transaction() as connection:
            self._checkpoints.add(checkpoint, connection=connection)
            self._handovers.add(package, connection=connection)
            self._audit.record(
                event_type=AuditEventType.CHECKPOINT_RECORDED,
                actor_id="checkpoint_service",
                actor_type=AuditActorType.SYSTEM,
                entity_type="task",
                entity_id=task_id,
                metadata={
                    "checkpoint_id": checkpoint.id,
                    "code_commit": checkpoint.code_commit,
                },
                connection=connection,
            )
            self._audit.record(
                event_type=AuditEventType.HANDOVER_RECORDED,
                actor_id="checkpoint_service",
                actor_type=AuditActorType.SYSTEM,
                entity_type="task",
                entity_id=task_id,
                metadata={"handover_id": package.id, "status": package.status.value},
                connection=connection,
            )
        return checkpoint, package

    def validate(self, task_id: str, *, expected_code_commit: str) -> Checkpoint:
        checkpoint = self._checkpoints.latest_valid(task_id)
        if checkpoint is None:
            raise ContinuityError(f"task {task_id!r} has no valid checkpoint")
        if checkpoint.code_commit != expected_code_commit:
            raise ContinuityError(
                f"checkpoint code commit does not match task {task_id!r}"
            )
        return checkpoint

    def resume(
        self,
        task_id: str,
        *,
        expected_code_commit: str,
        actor_id: str,
    ) -> Checkpoint:
        checkpoint = self.validate(task_id, expected_code_commit=expected_code_commit)
        return self.resume_checkpoint(
            checkpoint.id,
            expected_code_commit=expected_code_commit,
            actor_id=actor_id,
        )

    def resume_checkpoint(
        self,
        checkpoint_id: str,
        *,
        expected_code_commit: str,
        actor_id: str,
    ) -> Checkpoint:
        """Restore one exact checkpoint after verifying its recorded code commit."""
        if not actor_id.strip():
            raise ContinuityError("checkpoint restore requires an actor ID")

        # Read, transition and audit atomically so a failed audit write cannot
        # leave the checkpoint marked restored without a durable audit trail.
        with self._checkpoints.transaction() as connection:
            checkpoint = self._checkpoints.get(checkpoint_id, connection=connection)
            if checkpoint is None:
                raise ContinuityError(f"checkpoint {checkpoint_id!r} does not exist")
            if checkpoint.status is not CheckpointStatus.CREATED:
                raise ContinuityError(f"checkpoint {checkpoint_id!r} is not restorable")
            if checkpoint.code_commit != expected_code_commit:
                raise ContinuityError(
                    f"checkpoint code commit does not match checkpoint {checkpoint_id!r}"
                )

            restored = Checkpoint.model_validate(
                {**checkpoint.model_dump(), "status": CheckpointStatus.RESTORED}
            )
            self._checkpoints.update_status(
                checkpoint.id, CheckpointStatus.RESTORED, connection=connection
            )
            self._audit.record(
                event_type=AuditEventType.CHECKPOINT_RESTORED,
                actor_id=actor_id,
                actor_type=AuditActorType.SYSTEM,
                entity_type="task",
                entity_id=checkpoint.task_id,
                metadata={"checkpoint_id": checkpoint.id},
                connection=connection,
            )
        return restored
