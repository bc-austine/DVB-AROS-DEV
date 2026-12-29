"""Application-facing repository capability contracts.

Concrete SQLite repositories are adapters. Services depend on the smallest
capability surface they actually use, not on a concrete persistence class.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from dvbaros.domain.enums import (
    ApprovalStatus,
    AuditEventType,
    DependencyKind,
    EvidenceStatus,
    ResearchProjectStatus,
)
from dvbaros.domain.models import (
    ApprovalDecisionRecord,
    ApprovalRequest,
    AuditEvent,
    EvidenceRecord,
    Task,
    TaskDependency,
)
from dvbaros.domain.research_project import ResearchProject
from dvbaros.persistence.contracts import PersistenceSession


@runtime_checkable
class ResearchProjectRepositoryPort(Protocol):
    """Project persistence capabilities required by project application services."""

    def add(self, project: ResearchProject, *, connection: PersistenceSession | None = None) -> ResearchProject: ...
    def get(self, project_id: str, *, connection: PersistenceSession | None = None) -> ResearchProject | None: ...
    def get_or_raise(self, project_id: str, *, connection: PersistenceSession | None = None) -> ResearchProject: ...
    def list(
        self, *, status: ResearchProjectStatus | None = None,
        owner_id: str | None = None, domain: str | None = None,
        limit: int = 100, offset: int = 0,
        connection: PersistenceSession | None = None,
    ) -> list[ResearchProject]: ...
    def _update_governed(self, project: ResearchProject, *, connection: PersistenceSession) -> ResearchProject: ...
    def _update_lifecycle(self, project: ResearchProject, *, connection: PersistenceSession) -> ResearchProject: ...


@runtime_checkable
class TaskRepositoryPort(Protocol):
    """Task read/write capabilities used by orchestration and dependency services."""

    def add(self, task: Task, *, connection: PersistenceSession | None = None) -> Task: ...
    def get(self, task_id: str, *, connection: PersistenceSession | None = None) -> Task | None: ...
    def get_or_raise(self, task_id: str, *, connection: PersistenceSession | None = None) -> Task: ...
    def list(self, *, limit: int = 100, offset: int = 0, connection: PersistenceSession | None = None) -> list[Task]: ...
    def update(self, task: Task, *, connection: PersistenceSession | None = None) -> Task: ...
    def delete(self, task_id: str, *, connection: PersistenceSession | None = None) -> None: ...


@runtime_checkable
class ApprovalRequestRepositoryPort(Protocol):
    """Approval request persistence capabilities."""

    def add(self, request: ApprovalRequest, *, connection: PersistenceSession | None = None) -> ApprovalRequest: ...
    def get(self, request_id: str, *, connection: PersistenceSession | None = None) -> ApprovalRequest | None: ...
    def get_or_raise(self, request_id: str, *, connection: PersistenceSession | None = None) -> ApprovalRequest: ...
    def list(self, *, status: ApprovalStatus | None = None, limit: int = 100, offset: int = 0, connection: PersistenceSession | None = None) -> list[ApprovalRequest]: ...
    def update_status(self, request_id: str, status: ApprovalStatus, *, connection: PersistenceSession | None = None) -> None: ...


@runtime_checkable
class ApprovalDecisionRepositoryPort(Protocol):
    """Immutable approval decision persistence capabilities."""

    def add(self, decision: ApprovalDecisionRecord, *, connection: PersistenceSession | None = None) -> ApprovalDecisionRecord: ...
    def get_for_request(self, request_id: str, *, connection: PersistenceSession | None = None) -> ApprovalDecisionRecord | None: ...


@runtime_checkable
class AuditEventRepositoryPort(Protocol):
    """Append-only audit event persistence and bounded query capabilities."""

    def append(self, event: AuditEvent, *, connection: PersistenceSession | None = None) -> AuditEvent: ...
    def list(
        self, *, event_type: AuditEventType | None = None,
        entity_type: str | None = None, entity_id: str | None = None,
        limit: int = 100, offset: int = 0,
        connection: PersistenceSession | None = None,
    ) -> list[AuditEvent]: ...
    def count(self, *, event_type: AuditEventType | None = None, connection: PersistenceSession | None = None) -> int: ...


@runtime_checkable
class TaskDependencyRepositoryPort(Protocol):
    """Task dependency edge persistence capabilities."""

    def add(self, edge: TaskDependency, *, connection: PersistenceSession | None = None) -> TaskDependency: ...
    def get(self, dependency_id: str, *, connection: PersistenceSession | None = None) -> TaskDependency | None: ...
    def list_for_task(self, task_id: str, *, kind: DependencyKind | None = None, connection: PersistenceSession | None = None) -> list[TaskDependency]: ...
    def list_all(self, *, connection: PersistenceSession | None = None) -> list[TaskDependency]: ...
    def delete(self, dependency_id: str, *, connection: PersistenceSession | None = None) -> None: ...


@runtime_checkable
class EvidenceRepositoryPort(Protocol):
    """Verification evidence persistence capabilities."""

    def add(self, record: EvidenceRecord, *, connection: PersistenceSession | None = None) -> EvidenceRecord: ...
    def list_for_task(
        self, task_id: str, *, evidence_type: str | None = None,
        status: EvidenceStatus | None = None,
        connection: PersistenceSession | None = None,
    ) -> list[EvidenceRecord]: ...
    def latest_for_task(
        self, task_id: str, *, evidence_type: str | None = None,
        status: EvidenceStatus | None = None,
        connection: PersistenceSession | None = None,
    ) -> EvidenceRecord | None: ...
    def list_recent(self, *, limit: int = 20, connection: PersistenceSession | None = None) -> list[EvidenceRecord]: ...
