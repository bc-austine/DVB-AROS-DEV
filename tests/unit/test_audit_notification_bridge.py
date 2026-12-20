from __future__ import annotations

from datetime import datetime, timezone

import pytest

from dvbaros.domain.enums import AuditActorType, AuditEventType
from dvbaros.persistence.notification_repository import NotificationOutboxRepository
from dvbaros.persistence.notification_bridge_repository import (
    NotificationBridgeCursorRepository,
)
from dvbaros.persistence.repositories import AuditEventRepository
from dvbaros.services.audit_service import AuditService
from dvbaros.services.audit_notification_bridge import (
    BRIDGE_NAME,
    AuditNotificationBridge,
)


def make_bridge(memory_database):
    audit_events = AuditEventRepository(memory_database)
    outbox = NotificationOutboxRepository(memory_database)
    return AuditService(memory_database), outbox, AuditNotificationBridge(
        memory_database, audit_events, outbox
    )


def test_bridge_enqueues_terminal_task_transitions_idempotently(memory_database) -> None:
    audit, outbox, bridge = make_bridge(memory_database)
    audit.record(
        event_type=AuditEventType.TASK_TRANSITIONED,
        actor_id="system",
        actor_type=AuditActorType.SYSTEM,
        entity_type="task",
        entity_id="TASK-100",
        metadata={"from_status": "approved", "to_status": "completed"},
        event_id="audit-100",
    )

    first = bridge.sync_recent()
    second = bridge.sync_recent()

    assert first.enqueued == 1
    assert first.duplicates == 0
    assert second.examined == 0
    assert second.enqueued == 0
    assert second.duplicates == 0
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
    audit, outbox, bridge = make_bridge(memory_database)
    audit.record(
        event_type=AuditEventType.TASK_TRANSITIONED,
        actor_id="system",
        actor_type=AuditActorType.SYSTEM,
        entity_type="task",
        entity_id=f"TASK-{status}",
        metadata={"to_status": status},
        event_id=f"audit-{status}",
    )

    result = bridge.sync_recent()

    assert result.enqueued == 1
    assert outbox.list()[0].event.event_type.value == expected


def test_bridge_ignores_non_terminal_and_non_task_audit_events(memory_database) -> None:
    audit, outbox, bridge = make_bridge(memory_database)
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

    result = bridge.sync_recent()

    assert result.examined == 2
    assert result.ignored == 2
    assert result.enqueued == 0
    assert outbox.list() == []
    assert bridge.sync_recent().examined == 0


def test_bridge_processes_large_backlog_across_bounded_batches(memory_database) -> None:
    audit, outbox, bridge = make_bridge(memory_database)
    instant = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
    for number in range(3):
        audit.record(
            event_type=AuditEventType.TASK_TRANSITIONED,
            actor_id="system",
            actor_type=AuditActorType.SYSTEM,
            entity_type="task",
            entity_id=f"TASK-{number}",
            metadata={"to_status": "completed"},
            event_id=f"audit-{number}",
            occurred_at=instant,
        )

    first = bridge.sync_recent(limit=2)
    second = bridge.sync_recent(limit=2)
    third = bridge.sync_recent(limit=2)

    assert first.examined == 2
    assert first.enqueued == 2
    assert second.examined == 1
    assert second.enqueued == 1
    assert third.examined == 0
    assert len(outbox.list()) == 3


def test_cursor_and_outbox_enqueue_roll_back_together(memory_database, monkeypatch) -> None:
    audit, outbox, bridge = make_bridge(memory_database)
    audit.record(
        event_type=AuditEventType.TASK_TRANSITIONED,
        actor_id="system",
        actor_type=AuditActorType.SYSTEM,
        entity_type="task",
        entity_id="TASK-ROLLBACK",
        metadata={"to_status": "completed"},
        event_id="audit-rollback",
    )

    def fail_enqueue(*args, **kwargs):
        raise RuntimeError("simulated outbox failure")

    monkeypatch.setattr(outbox, "enqueue", fail_enqueue)
    with pytest.raises(RuntimeError, match="simulated outbox failure"):
        bridge.sync_recent()

    cursor = NotificationBridgeCursorRepository(memory_database).get(BRIDGE_NAME)
    assert cursor.last_event_id == ""
    assert outbox.list() == []


def test_bridge_rejects_non_positive_batch_limit(memory_database) -> None:
    _, _, bridge = make_bridge(memory_database)
    with pytest.raises(ValueError, match="limit must be positive"):
        bridge.sync_recent(limit=0)
