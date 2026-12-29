"""Transaction-scoped repository composition for the SQLite adapter.

Only typed repository capabilities escape this module. Raw SQLite connections remain
inside the adapter and are invalidated with the transaction context.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator, Protocol, runtime_checkable

from dvbaros.domain.enums import AuditEventType, ResearchProjectStatus
from dvbaros.domain.models import AuditEvent
from dvbaros.domain.research_project import ResearchProject
from dvbaros.persistence.database import Database
from dvbaros.persistence.ports import AuditEventRepositoryPort, ResearchProjectRepositoryPort


@runtime_checkable
class PersistenceTransaction(Protocol):
    """Narrow project-and-audit transaction capability used by the first slice."""

    @property
    def projects(self) -> "ProjectRepositoryView": ...

    @property
    def audit_events(self) -> "AuditEventRepositoryView": ...


class ProjectRepositoryView(Protocol):
    def add(self, project: ResearchProject) -> ResearchProject: ...
    def get(self, project_id: str) -> ResearchProject | None: ...
    def get_or_raise(self, project_id: str) -> ResearchProject: ...
    def list(
        self, *, status: ResearchProjectStatus | None = None,
        owner_id: str | None = None, domain: str | None = None,
        limit: int = 100, offset: int = 0,
    ) -> list[ResearchProject]: ...
    def update_governed(self, project: ResearchProject) -> ResearchProject: ...
    def update_lifecycle(self, project: ResearchProject) -> ResearchProject: ...


class AuditEventRepositoryView(Protocol):
    def append(self, event: AuditEvent) -> AuditEvent: ...
    def list(
        self, *, event_type: AuditEventType | None = None,
        entity_type: str | None = None, entity_id: str | None = None,
        limit: int = 100, offset: int = 0,
    ) -> list[AuditEvent]: ...
    def count(self, *, event_type: AuditEventType | None = None) -> int: ...


class _BoundView:
    def __init__(self, connection, active: list[bool]) -> None:
        self._connection = connection
        self._active = active

    def _check(self) -> None:
        if not self._active[0]:
            raise RuntimeError("transaction-bound repository used after transaction exit")


class _BoundProjects(_BoundView):
    def __init__(self, repository: ResearchProjectRepositoryPort, connection, active) -> None:
        super().__init__(connection, active)
        self._repository = repository

    def add(self, project: ResearchProject) -> ResearchProject:
        self._check()
        return self._repository.add(project, connection=self._connection)

    def get(self, project_id: str) -> ResearchProject | None:
        self._check()
        return self._repository.get(project_id, connection=self._connection)

    def get_or_raise(self, project_id: str) -> ResearchProject:
        self._check()
        return self._repository.get_or_raise(project_id, connection=self._connection)

    def list(self, **kwargs) -> list[ResearchProject]:
        self._check()
        return self._repository.list(**kwargs, connection=self._connection)

    def update_governed(self, project: ResearchProject) -> ResearchProject:
        self._check()
        return self._repository._update_governed(project, connection=self._connection)

    def update_lifecycle(self, project: ResearchProject) -> ResearchProject:
        self._check()
        return self._repository._update_lifecycle(project, connection=self._connection)


class _BoundAuditEvents(_BoundView):
    def __init__(self, repository: AuditEventRepositoryPort, connection, active) -> None:
        super().__init__(connection, active)
        self._repository = repository

    def append(self, event: AuditEvent) -> AuditEvent:
        self._check()
        return self._repository.append(event, connection=self._connection)

    def list(self, **kwargs) -> list[AuditEvent]:
        self._check()
        return self._repository.list(**kwargs, connection=self._connection)

    def count(self, **kwargs) -> int:
        self._check()
        return self._repository.count(**kwargs, connection=self._connection)


class SQLitePersistenceTransaction:
    """Concrete transaction view; its repository handles expire on context exit."""

    def __init__(self, projects, audit_events, connection, active: list[bool]) -> None:
        self._projects = _BoundProjects(projects, connection, active)
        self._audit_events = _BoundAuditEvents(audit_events, connection, active)

    @property
    def projects(self) -> ProjectRepositoryView:
        return self._projects

    @property
    def audit_events(self) -> AuditEventRepositoryView:
        return self._audit_events


class SQLiteProjectAuditUnitOfWork:
    """Compose project and audit repositories over one adapter-owned transaction."""

    def __init__(
        self,
        database: Database,
        projects: ResearchProjectRepositoryPort,
        audit_events: AuditEventRepositoryPort,
    ) -> None:
        self._database = database
        self._projects = projects
        self._audit_events = audit_events

    @contextmanager
    def transaction(self) -> Iterator[PersistenceTransaction]:
        active = [True]
        try:
            with self._database.transaction() as connection:
                yield SQLitePersistenceTransaction(
                    self._projects, self._audit_events, connection, active
                )
        finally:
            active[0] = False
