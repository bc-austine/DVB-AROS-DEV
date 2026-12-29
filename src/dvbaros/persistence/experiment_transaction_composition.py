"""Transaction-scoped composition for experiment, dataset and audit persistence.

The SQLite adapter owns one transaction and binds experiment, dataset-version
and audit repository views to its connection. Views are invalid after exit.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator

from dvbaros.persistence.database import Database
from dvbaros.persistence.ports import (
    AuditEventRepositoryPort,
    DatasetVersionRepositoryPort,
    ExperimentRepositoryPort,
)


class _BoundRepository:
    def __init__(self, repository, connection, active: list[bool]) -> None:
        self._repository = repository
        self._connection = connection
        self._active = active

    def _call(self, method: str, *args, **kwargs):
        if not self._active[0]:
            raise RuntimeError("transaction-bound experiment repository used after transaction exit")
        return getattr(self._repository, method)(
            *args, **kwargs, connection=self._connection
        )

    def __getattr__(self, name: str):
        # Only repository methods are delegated; each call receives the owned
        # transaction connection and is guarded by the active lifetime flag.
        target = getattr(self._repository, name)
        if not callable(target):
            raise AttributeError(name)
        return lambda *args, **kwargs: self._call(name, *args, **kwargs)


@dataclass(frozen=True)
class ExperimentDomainTransaction:
    experiments: _BoundRepository
    dataset_versions: _BoundRepository
    audit_events: _BoundRepository


class SQLiteExperimentDomainUnitOfWork:
    """Bind experiment, immutable dataset-version and audit capabilities."""

    def __init__(
        self,
        database: Database,
        *,
        experiments: ExperimentRepositoryPort,
        dataset_versions: DatasetVersionRepositoryPort,
        audit_events: AuditEventRepositoryPort,
    ) -> None:
        self._database = database
        self._experiments = experiments
        self._dataset_versions = dataset_versions
        self._audit_events = audit_events

    @contextmanager
    def transaction(self) -> Iterator[ExperimentDomainTransaction]:
        active = [True]
        try:
            with self._database.transaction() as connection:
                yield ExperimentDomainTransaction(
                    experiments=_BoundRepository(self._experiments, connection, active),
                    dataset_versions=_BoundRepository(self._dataset_versions, connection, active),
                    audit_events=_BoundRepository(self._audit_events, connection, active),
                )
        finally:
            active[0] = False
