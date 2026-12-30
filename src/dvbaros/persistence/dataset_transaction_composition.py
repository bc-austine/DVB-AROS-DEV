"""Transaction-scoped composition for dataset catalogue and research associations.

Dataset versions are immutable. This adapter binds catalogue and association
repositories to one owned SQLite transaction and invalidates every view on exit.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator

from dvbaros.persistence.database import Database
from dvbaros.persistence.ports import (
    AuditEventRepositoryPort,
    DatasetRecordRepositoryPort,
    DatasetVersionRepositoryPort,
    ProjectDatasetLinkRepositoryPort,
    QuestionDatasetLinkRepositoryPort,
    ResearchProjectRepositoryPort,
    ResearchQuestionRepositoryPort,
)


class _BoundDatasetRepository:
    def __init__(self, repository, connection, active: list[bool]) -> None:
        self._repository = repository
        self._connection = connection
        self._active = active

    def _call(self, method: str, *args, **kwargs):
        if not self._active[0]:
            raise RuntimeError("transaction-bound dataset repository used after transaction exit")
        return getattr(self._repository, method)(
            *args, **kwargs, connection=self._connection
        )

    def add(self, record):
        return self._call("add", record)

    def get(self, record_id: str):
        return self._call("get", record_id)

    def get_or_raise(self, record_id: str):
        return self._call("get_or_raise", record_id)

    def list_for_parent(self, parent_id: str, *, limit: int = 100, offset: int = 0):
        return self._call("list_for_parent", parent_id, limit=limit, offset=offset)

    def update(self, record):
        # DatasetVersionRepository rejects updates; new versions must be registered.
        return self._call("update", record)


class _BoundAuditEvents:
    def __init__(self, repository, connection, active: list[bool]) -> None:
        self._repository = repository
        self._connection = connection
        self._active = active

    def append(self, event):
        if not self._active[0]:
            raise RuntimeError("transaction-bound audit repository used after transaction exit")
        return self._repository.append(event, connection=self._connection)


@dataclass(frozen=True)
class DatasetDomainTransaction:
    dataset_records: _BoundDatasetRepository
    dataset_versions: _BoundDatasetRepository
    project_dataset_links: _BoundDatasetRepository
    question_dataset_links: _BoundDatasetRepository
    projects: _BoundDatasetRepository | None
    questions: _BoundDatasetRepository | None
    audit_events: _BoundAuditEvents


class SQLiteDatasetDomainUnitOfWork:
    """Bind dataset catalogue, immutable versions and research links atomically."""

    def __init__(
        self,
        database: Database,
        *,
        dataset_records: DatasetRecordRepositoryPort,
        dataset_versions: DatasetVersionRepositoryPort,
        project_dataset_links: ProjectDatasetLinkRepositoryPort,
        question_dataset_links: QuestionDatasetLinkRepositoryPort,
        audit_events: AuditEventRepositoryPort,
        projects: ResearchProjectRepositoryPort | None = None,
        questions: ResearchQuestionRepositoryPort | None = None,
    ) -> None:
        self._database = database
        self._repositories = {
            "dataset_records": dataset_records,
            "dataset_versions": dataset_versions,
            "project_dataset_links": project_dataset_links,
            "question_dataset_links": question_dataset_links,
            "projects": projects,
            "questions": questions,
        }
        self._audit_events = audit_events

    @contextmanager
    def transaction(self) -> Iterator[DatasetDomainTransaction]:
        active = [True]
        try:
            with self._database.transaction() as connection:
                views = {
                    name: _BoundDatasetRepository(self._repositories[name], connection, active)
                    for name in (
                        "dataset_records",
                        "dataset_versions",
                        "project_dataset_links",
                        "question_dataset_links",
                    )
                }
                yield DatasetDomainTransaction(
                    **views,
                    projects=(
                        _BoundDatasetRepository(self._repositories["projects"], connection, active)
                        if self._repositories["projects"] is not None
                        else None
                    ),
                    questions=(
                        _BoundDatasetRepository(self._repositories["questions"], connection, active)
                        if self._repositories["questions"] is not None
                        else None
                    ),
                    audit_events=_BoundAuditEvents(
                        self._audit_events, connection, active
                    ),
                )
        finally:
            active[0] = False
