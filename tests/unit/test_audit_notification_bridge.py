from __future__ import annotations

import pytest

from dvbaros.domain.enums import AuditActorType, AuditEventType
from dvbaros.persistence.notification_repository import NotificationOutboxRepository
from dvbaros.persistence.repositories import AuditEventRepository
from dvbaros.services.audit_service import AuditService
from dvbaros.services.audit_notification_bridge import AuditNotificationBridge


def test_bridge_enqueues_terminal_task_transitions_idempotently(memory_database) -> None:
    audit = AuditService(memory_database)
    audit.record(
        event_type=AuditEventType.TASK_TRANSITIONED,
        actor_id="system",
        actor_type=AuditActorType.SYSTEM,
        entity_type="task",
        entity_id="TASK-100",
        metadata={"from_status": "approved", "to_status": "completed"},
        event_id="audit-100",
    )
    outbox = NotificationOutboxRepository(memory_database)
    bridge = AuditNotificationBridge(AuditEventRepository(memory_database), outbox)

    first = bridge.sync_recent()
    second = bridge.sync_recent()

    assert first.enqueued == 1
    assert first.duplicates == 0
    assert second.enqueued == 0
    assert second.duplicates == 1
    records = outbox.list()
    assert len(records) == 1
    assert records[0].event.event_id == "audit-audit-100"
    assert records[0].event.task_id == "TASK-100"
    assert records[0].event.event_type.value == "task.completed"


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("blocked", "task.blocked"),
        ("failed", "task.failed"),
        ("completed", "task.completed"),
    ],
)
def test_bridge_maps_terminal_task_statuses(memory_database, status, expected) -> None:
    audit = AuditService(memory_database)
    audit.record(
        event_type=AuditEventType.TASK_TRANSITIONED,
        actor_id="system",
        actor_type=AuditActorType.SYSTEM,
        entity_type="task",
        entity_id=f"TASK-{status}",
        metadata={"to_status": status},
        event_id=f"audit-{status}",
    )
    outbox = NotificationOutboxRepository(memory_database)

    result = AuditNotificationBridge(
        AuditEventRepository(memory_database), outbox
    ).sync_recent()

    assert result.enqueued == 1
    assert outbox.list()[0].event.event_type.value == expected


def test_bridge_ignores_non_terminal_and_non_task_audit_events(memory_database) -> None:
    audit = AuditService(memory_database)
    audit.record(
        event_type=AuditEventType.TASK_TRANSITIONED,
        actor_id="system",
        actor_type=AuditActorType.SYSTEM,
        entity_type="task",
        entity_id="TASK-READY",
        metadata={"to_status": "in_progress"},
        event_id="audit-ready",
    )
    audit.record(
        event_type=AuditEventType.SYSTEM_EVENT,
        actor_id="system",
        actor_type=AuditActorType.SYSTEM,
        entity_type="system",
        entity_id="SYSTEM",
        metadata={"to_status": "failed"},
        event_id="audit-system",
    )
    outbox = NotificationOutboxRepository(memory_database)

    result = AuditNotificationBridge(
        AuditEventRepository(memory_database), outbox
    ).sync_recent()

    assert result.examined == 2
    assert result.ignored == 2
    assert result.enqueued == 0
    assert outbox.list() == []


def test_bridge_rejects_non_positive_batch_limit(memory_database) -> None:
    bridge = AuditNotificationBridge(
        AuditEventRepository(memory_database),
        NotificationOutboxRepository(memory_database),
    )
    with pytest.raises(ValueError, match="limit must be positive"):
        bridge.sync_recent(limit=0)
