"""Deterministic orchestrator for the local Phases 2-8 MVP.

Every gated transition through this service requires a recorded, matching and
unexpired Project Director decision. Approval is never inferred from task text,
an agent statement, CI status, a mock or a demo fixture.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable
from datetime import datetime

from dvbaros.domain.enums import (
    AuditActorType,
    AuditEventType,
    EvidenceStatus,
    GatedActionType,
    TaskPriority,
    TaskStatus,
)
from dvbaros.domain.models import JsonObject, Task, utc_now
from dvbaros.persistence.database import Database
from dvbaros.persistence.evidence_repository import EvidenceRepository
from dvbaros.persistence.repositories import TaskRepository
from dvbaros.redaction import SafeMessageError, redact_sensitive_text
from dvbaros.services.approval_service import ApprovalService
from dvbaros.services.audit_service import AuditService
from dvbaros.services.task_dependencies import TaskDependencyService

_ALLOWED_TRANSITIONS: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.DRAFT: frozenset({TaskStatus.READY, TaskStatus.CANCELLED}),
    TaskStatus.READY: frozenset(
        {TaskStatus.IN_PROGRESS, TaskStatus.BLOCKED, TaskStatus.CANCELLED}
    ),
    TaskStatus.BLOCKED: frozenset(
        {TaskStatus.READY, TaskStatus.FAILED, TaskStatus.CANCELLED}
    ),
    TaskStatus.IN_PROGRESS: frozenset(
        {TaskStatus.VALIDATING, TaskStatus.FAILED, TaskStatus.BLOCKED}
    ),
    TaskStatus.VALIDATING: frozenset(
        {TaskStatus.READY_FOR_REVIEW, TaskStatus.FAILED, TaskStatus.REVISION_REQUIRED}
    ),
    TaskStatus.READY_FOR_REVIEW: frozenset(
        {TaskStatus.APPROVED, TaskStatus.REVISION_REQUIRED}
    ),
    TaskStatus.REVISION_REQUIRED: frozenset({TaskStatus.IN_PROGRESS}),
    TaskStatus.APPROVED: frozenset({TaskStatus.COMPLETED}),
    TaskStatus.COMPLETED: frozenset(),
    TaskStatus.FAILED: frozenset(),
    TaskStatus.CANCELLED: frozenset(),
}


class OrchestratorError(SafeMessageError):
    """Base class for orchestrator failures."""


class InvalidTransitionError(OrchestratorError):
    """Raised when a requested task state transition is not legal."""


class ApprovalRequiredError(OrchestratorError):
    """Raised when a gated action has no matching recorded approval."""


class TaskBlockedError(OrchestratorError):
    """Raised when dispatch is attempted while hard dependencies are unmet."""


class EvidenceRequiredError(OrchestratorError):
    """Raised when acceptance is attempted without passing evidence."""


def _safe_note(value: str, limit: int = 200) -> str:
    redacted = redact_sensitive_text(value).strip()
    return redacted[:limit] if redacted else "not provided"


class TaskOrchestrator:
    """Coordinate task state, dependencies, approval and verification evidence."""

    def __init__(
        self,
        database: Database,
        tasks: TaskRepository,
        dependencies: TaskDependencyService,
        approvals: ApprovalService,
        audit: AuditService,
        evidence: EvidenceRepository,
        *,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._database = database
        self._tasks = tasks
        self._dependencies = dependencies
        self._approvals = approvals
        self._audit = audit
        self._evidence = evidence
        self._id_factory = id_factory or (lambda: str(uuid.uuid4()))
        self._clock = clock or utc_now

    def get(self, task_id: str) -> Task:
        return self._tasks.get_or_raise(task_id)

    def _require_approval(
        self,
        *,
        request_id: str,
        task_id: str,
        actor_id: str,
        correlation_id: str | None,
    ) -> None:
        allowed = self._approvals.authorize_gated_action(
            request_id=request_id,
            action_type=GatedActionType.OPERATIONAL_TASK_EXECUTION,
            action_reference=task_id,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )
        if not allowed:
            raise ApprovalRequiredError(
                f"task {task_id!r} has no matching recorded approval"
            )

    def _transition(
        self,
        task: Task,
        new_status: TaskStatus,
        *,
        actor_id: str,
        reason: str,
        correlation_id: str | None = None,
        event_type: AuditEventType = AuditEventType.TASK_TRANSITIONED,
    ) -> Task:
        if new_status not in _ALLOWED_TRANSITIONS[task.status]:
            raise InvalidTransitionError(
                f"cannot transition task {task.id!r} from {task.status.value} "
                f"to {new_status.value}"
            )
        updated = Task.model_validate(
            {
                **task.model_dump(),
                "status": new_status,
                "updated_at": self._clock(),
            }
        )
        metadata: JsonObject = {
            "from_status": task.status.value,
            "to_status": new_status.value,
            "reason": _safe_note(reason),
        }
        with self._database.transaction() as connection:
            self._tasks.update(updated, connection=connection)
            self._audit.record(
                event_type=event_type,
                actor_id=actor_id,
                actor_type=AuditActorType.CODING_AGENT,
                entity_type="task",
                entity_id=task.id,
                metadata=metadata,
                correlation_id=correlation_id,
            )
        return updated

    def enqueue(
        self,
        *,
        task_id: str,
        title: str,
        description: str,
        request_id: str,
        actor_id: str,
        priority: TaskPriority = TaskPriority.NORMAL,
        owner_specialist_id: str | None = None,
        acceptance_criteria: Iterable[str] = (),
        code_commit: str | None = None,
        metadata: JsonObject | None = None,
        correlation_id: str | None = None,
    ) -> Task:
        """Create a READY task only when a recorded approval matches its ID."""
        if self._tasks.get(task_id) is not None:
            raise OrchestratorError(f"task {task_id!r} already exists")
        self._require_approval(
            request_id=request_id,
            task_id=task_id,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )
        task = Task(
            id=task_id,
            title=title,
            description=description,
            status=TaskStatus.READY,
            priority=priority,
            owner_specialist_id=owner_specialist_id,
            acceptance_criteria=tuple(acceptance_criteria),
            code_commit=code_commit,
            created_at=self._clock(),
            updated_at=self._clock(),
            metadata=metadata or {},
        )
        with self._database.transaction() as connection:
            self._tasks.add(task, connection=connection)
            self._audit.record(
                event_type=AuditEventType.TASK_CREATED,
                actor_id=actor_id,
                actor_type=AuditActorType.CODING_AGENT,
                entity_type="task",
                entity_id=task.id,
                metadata={"status": task.status.value, "priority": task.priority.value},
                correlation_id=correlation_id,
            )
        return task

    def dispatch(
        self,
        task_id: str,
        *,
        request_id: str,
        specialist_id: str,
        actor_id: str,
        correlation_id: str | None = None,
    ) -> Task:
        task = self.get(task_id)
        if task.status is not TaskStatus.READY:
            raise InvalidTransitionError(
                f"task {task_id!r} must be READY to dispatch, not {task.status.value}"
            )
        # Authorise before dependency evaluation can mutate task state. An
        # unauthorised caller must not be able to force a READY task to BLOCKED.
        self._require_approval(
            request_id=request_id,
            task_id=task_id,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )
        blockers = self._dependencies.check(
            task_id, actor_id=actor_id, correlation_id=correlation_id
        )
        if blockers:
            self._transition(
                task,
                TaskStatus.BLOCKED,
                actor_id=actor_id,
                reason=f"blocked by {', '.join(blockers)}",
                correlation_id=correlation_id,
            )
            raise TaskBlockedError(f"task {task_id!r} is blocked by {blockers}")
        assigned = Task.model_validate(
            {**task.model_dump(), "owner_specialist_id": specialist_id}
        )
        return self._transition(
            assigned,
            TaskStatus.IN_PROGRESS,
            actor_id=actor_id,
            reason=f"dispatched to {specialist_id}",
            correlation_id=correlation_id,
            event_type=AuditEventType.TASK_DISPATCHED,
        )

    def submit_result(
        self, task_id: str, *, actor_id: str, correlation_id: str | None = None
    ) -> Task:
        return self._transition(
            self.get(task_id),
            TaskStatus.VALIDATING,
            actor_id=actor_id,
            reason="worker result submitted for validation",
            correlation_id=correlation_id,
        )

    def accept(
        self,
        task_id: str,
        *,
        request_id: str,
        actor_id: str,
        correlation_id: str | None = None,
    ) -> Task:
        """Complete a task only with passing evidence and recorded approval."""
        task = self.get(task_id)
        if task.status is not TaskStatus.VALIDATING:
            raise InvalidTransitionError(
                f"task {task_id!r} must be VALIDATING to accept, not {task.status.value}"
            )
        latest_quality_gate = self._evidence.latest_for_task(
            task_id, evidence_type="quality_gate"
        )
        if (
            latest_quality_gate is None
            or latest_quality_gate.status is not EvidenceStatus.PASSED
        ):
            raise EvidenceRequiredError(
                f"task {task_id!r} has no passing quality-gate evidence from its latest run"
            )
        self._require_approval(
            request_id=request_id,
            task_id=task_id,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )
        ready = self._transition(
            task,
            TaskStatus.READY_FOR_REVIEW,
            actor_id=actor_id,
            reason="quality gate passed",
            correlation_id=correlation_id,
        )
        approved = self._transition(
            ready,
            TaskStatus.APPROVED,
            actor_id=actor_id,
            reason="recorded Project Director decision",
            correlation_id=correlation_id,
        )
        return self._transition(
            approved,
            TaskStatus.COMPLETED,
            actor_id=actor_id,
            reason="accepted with evidence",
            correlation_id=correlation_id,
        )

    def fail(
        self, task_id: str, *, actor_id: str, reason: str, correlation_id: str | None = None
    ) -> Task:
        return self._transition(
            self.get(task_id),
            TaskStatus.FAILED,
            actor_id=actor_id,
            reason=reason,
            correlation_id=correlation_id,
        )

    def block(
        self, task_id: str, *, actor_id: str, reason: str, correlation_id: str | None = None
    ) -> Task:
        return self._transition(
            self.get(task_id),
            TaskStatus.BLOCKED,
            actor_id=actor_id,
            reason=reason,
            correlation_id=correlation_id,
        )

    def unblock(
        self, task_id: str, *, actor_id: str, correlation_id: str | None = None
    ) -> Task:
        if not self._dependencies.is_ready(task_id):
            raise TaskBlockedError(f"task {task_id!r} still has unmet dependencies")
        return self._transition(
            self.get(task_id),
            TaskStatus.READY,
            actor_id=actor_id,
            reason="dependencies satisfied",
            correlation_id=correlation_id,
        )
