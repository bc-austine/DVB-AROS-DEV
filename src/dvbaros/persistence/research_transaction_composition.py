"""Transaction-scoped repository composition for research child entities.

The adapter binds each supplied repository to one SQLite connection. Services receive
capabilities, never a raw connection, and every bound handle expires on context exit.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator, Protocol, runtime_checkable

from dvbaros.domain.enums import (
    AuditEventType, ResearchProjectStatus, EvidenceStatus, TaskStatus,
    ResearchQuestionStatus, MethodologyReviewStatus, ResearchMilestoneStatus,
)
from dvbaros.domain.models import AuditEvent, EvidenceRecord, Task
from dvbaros.domain.research_project import (
    MilestoneDependency, MilestoneTaskLink, ProjectTaskLink, QuestionTaskLink,
    ResearchMethodologyVersion, ResearchMilestone, ResearchObjective,
    ResearchQuestion, ResearchProject,
)
from dvbaros.persistence.database import Database
from dvbaros.persistence.ports import (
    AuditEventRepositoryPort, EvidenceRepositoryPort, MilestoneDependencyRepositoryPort,
    MilestoneTaskLinkRepositoryPort, ProjectTaskLinkRepositoryPort,
    QuestionTaskLinkRepositoryPort, ResearchMethodologyRepositoryPort,
    ResearchMilestoneRepositoryPort, ResearchObjectiveRepositoryPort,
    ResearchProjectRepositoryPort, ResearchQuestionRepositoryPort, TaskRepositoryPort,
)


class BoundRepository(Protocol):
    def add(self, record): ...
    def get(self, record_id: str): ...
    def get_or_raise(self, record_id: str): ...
    def list_for_parent(self, parent_id: str, *, limit: int = 100, offset: int = 0): ...
    def list_for_task(self, task_id: str): ...
    def update(self, record): ...
    def update_governed(self, record): ...
    def update_lifecycle(self, record): ...


@runtime_checkable
class ResearchDomainTransaction(Protocol):
    projects: BoundRepository | None = None
    objectives: BoundRepository | None = None
    questions: BoundRepository | None = None
    methodologies: BoundRepository | None = None
    milestones: BoundRepository | None = None
    milestone_dependencies: BoundRepository | None = None
    milestone_task_links: BoundRepository | None = None
    tasks: BoundRepository | None = None
    evidence: BoundRepository | None = None
    project_task_links: BoundRepository | None = None
    question_task_links: BoundRepository | None = None
    audit_events: object


class _BoundRepository:
    def __init__(self, repository, connection, active: list[bool]) -> None:
        self._repository = repository
        self._connection = connection
        self._active = active

    def _call(self, method: str, *args, **kwargs):
        if not self._active[0]:
            raise RuntimeError("transaction-bound repository used after transaction exit")
        return getattr(self._repository, method)(
            *args, **kwargs, connection=self._connection
        )

    def add(self, record): return self._call("add", record)
    def get(self, record_id: str): return self._call("get", record_id)
    def get_or_raise(self, record_id: str): return self._call("get_or_raise", record_id)
    def list_for_parent(self, parent_id: str, *, limit: int = 100, offset: int = 0):
        return self._call("list_for_parent", parent_id, limit=limit, offset=offset)
    def list_for_task(self, task_id: str):
        return self._call("list_for_task", task_id)
    def update(self, record): return self._call("update", record)
    def update_governed(self, record): return self._call("_update_governed", record)
    def update_lifecycle(self, record): return self._call("_update_lifecycle", record)


class _BoundAuditEvents(_BoundRepository):
    def append(self, event: AuditEvent) -> AuditEvent:
        return self._call("append", event)

    def list(self, **kwargs):
        return self._call("list", **kwargs)

    def count(self, **kwargs):
        return self._call("count", **kwargs)


@dataclass(frozen=True)
class SQLiteResearchTransaction:
    projects: BoundRepository
    objectives: BoundRepository
    questions: BoundRepository
    methodologies: BoundRepository
    milestones: BoundRepository
    milestone_dependencies: BoundRepository
    milestone_task_links: BoundRepository
    tasks: BoundRepository
    evidence: BoundRepository
    project_task_links: BoundRepository
    question_task_links: BoundRepository
    audit_events: _BoundAuditEvents | None = None


class SQLiteResearchDomainUnitOfWork:
    """Compose child research repositories and audit over one SQLite transaction."""

    def __init__(
        self,
        database: Database,
        *,
        projects: \1 | None = None,
        objectives: \1 | None = None,
        questions: \1 | None = None,
        methodologies: \1 | None = None,
        milestones: \1 | None = None,
        milestone_dependencies: \1 | None = None,
        milestone_task_links: \1 | None = None,
        tasks: \1 | None = None,
        evidence: \1 | None = None,
        project_task_links: \1 | None = None,
        question_task_links: \1 | None = None,
        audit_events: AuditEventRepositoryPort | None = None,
    ) -> None:
        if audit_events is None:
            raise ValueError("audit_events repository is required")
        self._database = database
        self._repositories = {
            "projects": projects, "objectives": objectives, "questions": questions,
            "methodologies": methodologies, "milestones": milestones,
            "milestone_dependencies": milestone_dependencies,
            "milestone_task_links": milestone_task_links, "tasks": tasks,
            "evidence": evidence, "project_task_links": project_task_links,
            "question_task_links": question_task_links,
        }
        self._audit_events = audit_events

    @contextmanager
    def transaction(self) -> Iterator[ResearchDomainTransaction]:
        active = [True]
        try:
            with self._database.transaction() as connection:
                views = {
                    name: _BoundRepository(repository, connection, active)
                    for name, repository in self._repositories.items()
                }
                yield SQLiteResearchTransaction(
                    **views,
                    audit_events=_BoundAuditEvents(self._audit_events, connection, active),
                )
        finally:
            active[0] = False
