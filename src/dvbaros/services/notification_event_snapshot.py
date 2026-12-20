"""Portable, versioned AFNB event envelopes for durable runner handoff."""
from __future__ import annotations

from collections.abc import Mapping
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
    """Validate portable events and idempotently import them into the local outbox."""

    SCHEMA_VERSION = 1

    @classmethod
    def export_event(cls, event: NotificationEvent) -> dict[str, Any]:
        return {
            "schema_version": cls.SCHEMA_VERSION,
            "event": event.model_dump(mode="json"),
        }

    @classmethod
    def import_event(
        cls,
        outbox: NotificationOutboxRepository,
        snapshot: Mapping[str, Any],
        *,
        max_attempts: int = 5,
    ) -> NotificationEventImportResult:
        if snapshot.get("schema_version") != cls.SCHEMA_VERSION:
            raise NotificationEventSnapshotError(
                "unsupported AFNB event snapshot version"
            )
        try:
            event = NotificationEvent.model_validate(snapshot["event"])
        except (KeyError, TypeError, ValueError) as exc:
            raise NotificationEventSnapshotError(
                "AFNB event snapshot is invalid"
            ) from exc
        _, created = outbox.enqueue(event, max_attempts=max_attempts)
        return NotificationEventImportResult(
            event_id=event.event_id,
            created=created,
        )
