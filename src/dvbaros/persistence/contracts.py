"""Database-independent contracts for persistence coordination.

Concrete repositories remain adapter implementations. Application services depend
on UnitOfWork rather than on a vendor-specific database connection manager.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import ContextManager
from typing import Any, Protocol, runtime_checkable


class PersistenceRow(Protocol):
    """Read-only row shape consumed by persistence adapters."""

    def __getitem__(self, key: str | int) -> Any: ...

    def keys(self) -> Sequence[str]: ...


class PersistenceCursor(Protocol):
    """Minimal cursor contract used inside repository implementations."""

    @property
    def rowcount(self) -> int: ...

    def fetchone(self) -> PersistenceRow | None: ...

    def fetchall(self) -> list[PersistenceRow]: ...


@runtime_checkable
class PersistenceSession(Protocol):
    """Opaque transaction-scoped session supplied by a persistence adapter.

    SQL remains inside repository adapters. Domain services must not call
    execute() directly; they only pass the session to repository operations.
    """

    def execute(self, statement: str, parameters: Any = ...) -> PersistenceCursor: ...


@runtime_checkable
class UnitOfWork(Protocol):
    """Owns one atomic persistence transaction and its session lifecycle."""

    def transaction(self) -> ContextManager[PersistenceSession]: ...
