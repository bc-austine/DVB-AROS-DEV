"""Application-facing repository capability contracts.

Concrete SQLite repositories are adapters. Services depend on the smallest
capability surface they actually use, not on a concrete persistence class.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from dvbaros.domain.enums import ResearchProjectStatus
from dvbaros.domain.research_project import ResearchProject
from dvbaros.persistence.contracts import PersistenceSession


@runtime_checkable
class ResearchProjectRepositoryPort(Protocol):
    """Project persistence capabilities required by project application services."""

    def add(
        self, project: ResearchProject, *, connection: PersistenceSession | None = None
    ) -> ResearchProject: ...

    def get(
        self, project_id: str, *, connection: PersistenceSession | None = None
    ) -> ResearchProject | None: ...

    def get_or_raise(
        self, project_id: str, *, connection: PersistenceSession | None = None
    ) -> ResearchProject: ...

    def list(
        self,
        *,
        status: ResearchProjectStatus | None = None,
        owner_id: str | None = None,
        domain: str | None = None,
        limit: int = 100,
        offset: int = 0,
        connection: PersistenceSession | None = None,
    ) -> list[ResearchProject]: ...

    def _update_governed(
        self, project: ResearchProject, *, connection: PersistenceSession
    ) -> ResearchProject: ...

    def _update_lifecycle(
        self, project: ResearchProject, *, connection: PersistenceSession
    ) -> ResearchProject: ...
