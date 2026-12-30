"""Audit event creation with fail-closed, non-secret metadata."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Callable

from dvbaros.domain.enums import AuditActorType, AuditEventType
from dvbaros.domain.models import AuditEvent, JsonObject, utc_now
from dvbaros.persistence.contracts import PersistenceSession
from dvbaros.persistence.database import Database
from dvbaros.persistence.ports import AuditEventRepositoryPort
from dvbaros.persistence.repositories import AuditEventRepository


class AuditService:
    def __init__(
        self,
        database: Database,
        repository: AuditEventRepositoryPort | None = None,
        *,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._database = database
        self._repository = repository or AuditEventRepository(database)
        self._id_factory = id_factory or (lambda: str(uuid.uuid4()))
        self._clock = clock or utc_now

    @property
    def repository(self) -> AuditEventRepositoryPort:
        """Return the configured append-only repository for transaction composition."""
        return self._repository

    def create_event(
        self,
        *,
        event_type: AuditEventType,
        actor_id: str,
        entity_type: str,
        entity_id: str,
        metadata: JsonObject | None = None,
        actor_type: AuditActorType = AuditActorType.UNKNOWN,
        correlation_id: str | None = None,
        event_id: str | None = None,
        occurred_at: datetime | None = None,
    ) -> AuditEvent:
        """Build an event using this service's configured ID and clock providers."""
        return AuditEvent(
            id=event_id or self._id_factory(),
            occurred_at=occurred_at or self._clock(),
            event_type=event_type,
            actor_id=actor_id,
            actor_type=actor_type,
            entity_type=entity_type,
            entity_id=entity_id,
            metadata=metadata or {},
            correlation_id=correlation_id,
        )

    def append(
        self, event: AuditEvent, *, connection: PersistenceSession | None = None
    ) -> AuditEvent:
        """Append an event, optionally inside a caller-owned unit of work."""
        return self._repository.append(event, connection=connection)

    def record(
        self,
        *,
        event_type: AuditEventType,
        actor_id: str,
        entity_type: str,
        entity_id: str,
        metadata: JsonObject | None = None,
        actor_type: AuditActorType = AuditActorType.UNKNOWN,
        correlation_id: str | None = None,
        event_id: str | None = None,
        occurred_at: datetime | None = None,
        connection: PersistenceSession | None = None,
    ) -> AuditEvent:
        event = self.create_event(
            event_type=event_type,
            actor_id=actor_id,
            entity_type=entity_type,
            entity_id=entity_id,
            metadata=metadata,
            actor_type=actor_type,
            correlation_id=correlation_id,
            event_id=event_id,
            occurred_at=occurred_at,
        )
        return self.append(event, connection=connection)

    def list_recent(self, *, limit: int = 100) -> list[AuditEvent]:
        return self._repository.list(limit=limit)
