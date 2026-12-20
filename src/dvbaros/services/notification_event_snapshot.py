"""Portable, versioned AFNB event envelopes for durable runner handoff."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from dvbaros.notifications import NotificationEvent
from dvbaros.persistence.notification_repository import NotificationOutboxRepository


class NotificationEventSnapshotError(ValueError):
    """Raised when a portable AFNB event envelope is invalid."""


@dataclass(frozen=True, slots=True)
class NotificationEventImportResult:
    event_id: str
    created: bool


class NotificationEventSnapshotService:
    """Validate portable events and atomically import them into the local outbox."""

    SCHEMA_VERSION = 1

    @classmethod
    def export_event(cls, event: NotificationEvent) -> dict[str, Any]:
        return {
            "schema_version": cls.SCHEMA_VERSION,
            "event": event.model_dump(mode="json"),
        }

    @classmethod
    def _parse_event(cls, snapshot: Mapping[str, Any]) -> NotificationEvent:
        if snapshot.get("schema_version") != cls.SCHEMA_VERSION:
            raise NotificationEventSnapshotError(
                "unsupported AFNB event snapshot version"
            )
        try:
            return NotificationEvent.model_validate(snapshot["event"])
        except (KeyError, TypeError, ValueError) as exc:
            raise NotificationEventSnapshotError(
                "AFNB event snapshot is invalid"
            ) from exc

    @classmethod
    def import_event(
        cls,
        outbox: NotificationOutboxRepository,
        snapshot: Mapping[str, Any],
        *,
        max_attempts: int = 5,
    ) -> NotificationEventImportResult:
        """Import one snapshot through the same atomic batch implementation."""
        return cls.import_events(
            outbox, [snapshot], max_attempts=max_attempts
        )[0]

    @classmethod
    def import_events(
        cls,
        outbox: NotificationOutboxRepository,
        snapshots: Iterable[Mapping[str, Any]],
        *,
        max_attempts: int = 5,
    ) -> list[NotificationEventImportResult]:
        """Validate every snapshot first, then enqueue the entire batch atomically."""
        events = [cls._parse_event(snapshot) for snapshot in snapshots]
        persisted = outbox.enqueue_many(events, max_attempts=max_attempts)
        return [
            NotificationEventImportResult(
                event_id=record.event.event_id,
                created=created,
            )
            for record, created in persisted
        ]
