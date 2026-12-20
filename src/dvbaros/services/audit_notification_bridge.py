"""Transactional, cursor-based bridge from audit events to AFNB notifications."""
from __future__ import annotations

from dataclasses import dataclass

from dvbaros.domain.enums import AuditEventType
from dvbaros.notifications import NotificationEvent, NotificationEventType
from dvbaros.persistence.database import Database
from dvbaros.persistence.notification_bridge_repository import (
    NotificationBridgeCursorRepository,
)
from dvbaros.persistence.notification_repository import NotificationOutboxRepository
from dvbaros.persistence.repositories import AuditEventRepository


BRIDGE_NAME = "task-lifecycle-notifications-v1"

_TRANSITION_NOTIFICATIONS = {
    "completed": NotificationEventType.TASK_COMPLETED,
    "blocked": NotificationEventType.TASK_BLOCKED,
    "failed": NotificationEventType.TASK_FAILED,
}


@dataclass(frozen=True, slots=True)
class NotificationBridgeResult:
    examined: int
    enqueued: int
    duplicates: int
    ignored: int


class AuditNotificationBridge:
    """Translate audit records exactly once using a durable chronological cursor."""

    def __init__(
        self,
        database: Database,
        audit_events: AuditEventRepository,
        outbox: NotificationOutboxRepository,
    ) -> None:
        self._database = database
        self._audit_events = audit_events
        self._outbox = outbox
        self._cursors = NotificationBridgeCursorRepository(database)

    def sync_recent(self, *, limit: int = 100) -> NotificationBridgeResult:
        if limit < 1:
            raise ValueError("limit must be positive")

        enqueued = duplicates = ignored = 0
        with self._database.transaction() as connection:
            cursor = self._cursors.get(BRIDGE_NAME, connection=connection)
            records = self._audit_events.list_after(
                occurred_at=cursor.last_occurred_at,
                event_id=cursor.last_event_id,
                limit=limit,
                connection=connection,
            )
            for audit_event in records:
                if (
                    audit_event.event_type is AuditEventType.TASK_TRANSITIONED
                    and audit_event.entity_type == "task"
                ):
                    status = audit_event.metadata.get("to_status")
                    event_type = _TRANSITION_NOTIFICATIONS.get(status)
                    if event_type is not None:
                        notification = NotificationEvent(
                            event_id=f"audit-{audit_event.id}",
                            event_type=event_type,
                            task_id=audit_event.entity_id,
                            status=status,
                            summary=(
                                f"Task {audit_event.entity_id} changed to {status}. "
                                "Review its recorded evidence and execution report."
                            ),
                            created_at_utc=audit_event.occurred_at,
                            correlation_id=audit_event.correlation_id,
                        )
                        _, created = self._outbox.enqueue(notification)
                        if created:
                            enqueued += 1
                        else:
                            duplicates += 1
                    else:
                        ignored += 1
                else:
                    ignored += 1
                # Cursor movement and outbox insertion share the same transaction.
                self._cursors.advance(
                    BRIDGE_NAME, audit_event, connection=connection
                )

        return NotificationBridgeResult(
            examined=len(records),
            enqueued=enqueued,
            duplicates=duplicates,
            ignored=ignored,
        )
