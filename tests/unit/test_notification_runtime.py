from __future__ import annotations

import pytest

from dvbaros.domain.enums import AuditActorType, AuditEventType
from dvbaros.notifications import MockNotificationProvider, NotificationDeliveryStatus
from dvbaros.persistence.notification_repository import NotificationOutboxRepository
from dvbaros.services.audit_service import AuditService
from dvbaros.services.notification_runtime import run_notification_cycle


def record_completed_task(database) -> None:
    AuditService(database).record(
        event_type=AuditEventType.TASK_TRANSITIONED,
        actor_id="system",
        actor_type=AuditActorType.SYSTEM,
        entity_type="task",
        entity_id="TASK-RUNTIME",
        metadata={"from_status": "approved", "to_status": "completed"},
        event_id="audit-runtime",
    )


def test_runtime_only_enqueues_when_no_provider_is_supplied(memory_database) -> None:
    record_completed_task(memory_database)

    result = run_notification_cycle(memory_database)

    assert result.bridge.enqueued == 1
    assert result.worker is None
    record = NotificationOutboxRepository(memory_database).get("audit-audit-runtime")
    assert record is not None
    assert record.delivery_status is NotificationDeliveryStatus.PENDING


def test_runtime_delivers_only_when_provider_is_explicitly_supplied(memory_database) -> None:
    record_completed_task(memory_database)
    provider = MockNotificationProvider()

    result = run_notification_cycle(memory_database, provider=provider)

    assert result.bridge.enqueued == 1
    assert result.worker is not None
    assert result.worker.claimed == 1
    assert result.worker.accepted == 1
    assert provider.published_event_ids == ["audit-audit-runtime"]
    record = NotificationOutboxRepository(memory_database).get("audit-audit-runtime")
    assert record is not None
    assert record.delivery_status is NotificationDeliveryStatus.ACCEPTED_BY_PROVIDER


def test_runtime_can_resume_delivery_without_replaying_audit_events(memory_database) -> None:
    record_completed_task(memory_database)
    provider = MockNotificationProvider()
    run_notification_cycle(memory_database)

    result = run_notification_cycle(memory_database, provider=provider)

    assert result.bridge.examined == 0
    assert result.bridge.enqueued == 0
    assert result.worker is not None
    assert result.worker.claimed == 1
    assert result.worker.accepted == 1


def test_runtime_rejects_invalid_limits_before_enqueuing(memory_database) -> None:
    record_completed_task(memory_database)

    with pytest.raises(ValueError, match="delivery_limit must be positive"):
        run_notification_cycle(
            memory_database, provider=MockNotificationProvider(), delivery_limit=0
        )

    assert NotificationOutboxRepository(memory_database).list() == []
