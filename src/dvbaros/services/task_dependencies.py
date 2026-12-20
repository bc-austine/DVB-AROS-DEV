"""Deterministic task dependency checks with cycle detection."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime

from dvbaros.domain.enums import (
    AuditActorType,
    AuditEventType,
    DependencyKind,
    TaskStatus,
)
from dvbaros.domain.models import (
    JsonObject,
    TaskDependency,
    utc_now,
)
from dvbaros.persistence.dependency_repository import TaskDependencyRepository
from dvbaros.persistence.repositories import TaskRepository
from dvbaros.redaction import SafeMessageError
from dvbaros.services.audit_service import AuditService


class DependencyError(SafeMessageError):
    """Base class for invalid dependency state."""


class CircularDependencyError(DependencyError):
    """Raised when an edge would create a dependency cycle."""


class TaskDependencyService:
    """Answer whether a task is unblocked using persisted dependency edges only."""

    def __init__(
        self,
        tasks: TaskRepository,
        dependencies: TaskDependencyRepository,
        audit: AuditService,
        *,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._tasks = tasks
        self._dependencies = dependencies
        self._audit = audit
        self._id_factory = id_factory or (lambda: str(uuid.uuid4()))
        self._clock = clock or utc_now

    def add(
        self,
        task_id: str,
        depends_on_task_id: str,
        *,
        kind: DependencyKind = DependencyKind.HARD,
        metadata: JsonObject | None = None,
        dependency_id: str | None = None,
    ) -> TaskDependency:
        self._tasks.get_or_raise(task_id)
        self._tasks.get_or_raise(depends_on_task_id)
        if task_id == depends_on_task_id:
            raise DependencyError("a task cannot depend on itself")
        if self._depends_on(depends_on_task_id, task_id):
            raise CircularDependencyError("dependency edge would create a cycle")
        edge = TaskDependency(
            id=dependency_id or self._id_factory(),
            task_id=task_id,
            depends_on_task_id=depends_on_task_id,
            kind=kind,
            created_at=self._clock(),
            metadata=metadata or {},
        )
        return self._dependencies.add(edge)

    def _depends_on(self, start: str, target: str) -> bool:
        """Return whether ``start`` transitively depends on ``target``."""
        seen: set[str] = set()
        pending = [start]
        while pending:
            current = pending.pop()
            if current == target:
                return True
            if current in seen:
                continue
            seen.add(current)
            for edge in self._dependencies.list_for_task(current):
                pending.append(edge.depends_on_task_id)
        return False

    def has_cycle(self, task_id: str) -> bool:
        """Return whether the reachable dependency graph contains a cycle.

        A global visited set is insufficient here: a valid DAG can reach the
        same prerequisite through multiple branches (for example, a diamond).
        Track the active DFS path separately from fully explored nodes so only
        a back-edge to an active ancestor is classified as a cycle.
        """
        active: set[str] = set()
        complete: set[str] = set()
        pending: list[tuple[str, bool]] = [(task_id, False)]

        while pending:
            current, exiting = pending.pop()
            if exiting:
                active.remove(current)
                complete.add(current)
                continue

            if current in active:
                return True
            if current in complete:
                continue

            active.add(current)
            pending.append((current, True))
            for edge in self._dependencies.list_for_task(current):
                pending.append((edge.depends_on_task_id, False))

        return False

    def blockers(self, task_id: str) -> list[str]:
        """Return hard dependency IDs whose prerequisite task is not COMPLETED."""
        blocked: list[str] = []
        for edge in self._dependencies.list_for_task(
            task_id, kind=DependencyKind.HARD
        ):
            prerequisite = self._tasks.get(edge.depends_on_task_id)
            if prerequisite is None or prerequisite.status is not TaskStatus.COMPLETED:
                blocked.append(edge.depends_on_task_id)
        return sorted(set(blocked))

    def is_ready(self, task_id: str) -> bool:
        return not self.blockers(task_id) and not self.has_cycle(task_id)

    def check(
        self, task_id: str, *, actor_id: str, correlation_id: str | None = None
    ) -> list[str]:
        """Record a dependency check and return the blocker list."""
        blockers = self.blockers(task_id)
        self._audit.record(
            event_type=AuditEventType.DEPENDENCIES_CHECKED,
            actor_id=actor_id,
            actor_type=AuditActorType.SYSTEM,
            entity_type="task",
            entity_id=task_id,
            metadata={
                "ready": not blockers,
                "blockers": blockers,
            },
            correlation_id=correlation_id,
        )
        return blockers
