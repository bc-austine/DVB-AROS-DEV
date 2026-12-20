"""Idempotent bridge from durable audit events to AFNB notifications.

The bridge is deliberately provider-free. It may be run repeatedly: the audit
event ID becomes the stable outbox event ID, so replay cannot duplicate alerts.
"""
from __future__ import annotations

from dataclasses import dataclass

from dvbaros.domain.enums import AuditEventType
from dvbaros.notifications import NotificationEvent, NotificationEventType
from dvbaros.persistence.notification_repository import NotificationOutboxRepository
from dvbaros.persistence.repositories import AuditEventRepository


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
    """Translate selected task lifecycle audit records into durable outbox events."""

    def __init__(
        self,
        audit_events: AuditEventRepository,
        outbox: NotificationOutboxRepository,
    ) -> None:
        self._audit_events = audit_events
        self._outbox = outbox

    def sync_recent(self, *, limit: int = 100) -> NotificationBridgeResult:
        if limit < 1:
            raise ValueError("limit must be positive")

        records = self._audit_events.list(limit=limit)
        enqueued = duplicates = ignored = 0
        for audit_event in records:
            if (
                audit_event.event_type is not AuditEventType.TASK_TRANSITIONED
                or audit_event.entity_type != "task"
            ):
                ignored += 1
                continue

            status = audit_event.metadata.get("to_status")
            event_type = _TRANSITION_NOTIFICATIONS.get(status)
            if event_type is None:
                ignored += 1
                continue

            notification = NotificationEvent(
                event_id=f"audit-{audit_event.id}",
                event_type=event_type,
                task_id=audit_event.entity_id,
                status=status,
                summary=f"Task {audit_event.entity_id} changed to {status}. Review its recorded evidence and execution report.",
                created_at_utc=audit_event.occurred_at,
                correlation_id=audit_event.correlation_id,
            )
            _, created = self._outbox.enqueue(notification)
            if created:
                enqueued += 1
            else:
                duplicates += 1

        return NotificationBridgeResult(
            examined=len(records),
            enqueued=enqueued,
            duplicates=duplicates,
            ignored=ignored,
        )
