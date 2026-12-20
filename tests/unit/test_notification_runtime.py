from __future__ import annotations

import pytest

from dvbaros.domain.enums import AuditActorType, AuditEventType
from dvbaros.notifications import (
    MockNotificationProvider,
    NotificationDeliveryStatus,
    NotificationEvent,
    NotificationEventType,
)
from dvbaros.services.notification_event_snapshot import NotificationEventSnapshotService
from dvbaros.persistence.notification_repository import NotificationOutboxRepository
from dvbaros.services.audit_service import AuditService
from dvbaros.services.notification_runtime import (
    run_notification_cycle,
    run_notification_cycle_from_source,
)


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



def test_runtime_imports_durable_runner_events_idempotently(memory_database) -> None:
    event = NotificationEvent(
        event_id="opencode-execution-runtime",
        event_type=NotificationEventType.TASK_PARTIAL,
        task_id="TASK-RUNTIME-PARTIAL",
        status="partial",
        summary="Partial execution is ready for review.",
        report_url="https://github.com/example/repo/blob/branch/report.json",
        checkpoint_id="checkpoint-runtime",
        correlation_id="execution-runtime",
    )
    snapshot = NotificationEventSnapshotService.export_event(event)

    first = run_notification_cycle(memory_database, event_snapshots=[snapshot])
    second = run_notification_cycle(memory_database, event_snapshots=[snapshot])

    assert first.snapshots_imported == 1
    assert first.snapshot_duplicates == 0
    assert second.snapshots_imported == 0
    assert second.snapshot_duplicates == 1
    assert first.worker is None
    assert second.worker is None
    record = NotificationOutboxRepository(memory_database).get(event.event_id)
    assert record is not None
    assert record.event.event_type is NotificationEventType.TASK_PARTIAL
    assert record.delivery_status is NotificationDeliveryStatus.PENDING



def test_runtime_discovers_and_imports_events_from_read_only_source(memory_database) -> None:
    event = NotificationEvent(
        event_id="opencode-source-runtime",
        event_type=NotificationEventType.TASK_COMPLETED,
        task_id="TASK-SOURCE",
        status="completed",
        summary="Source-discovered event is ready for review.",
    )
    snapshot = NotificationEventSnapshotService.export_event(event)

    class Source:
        def read_event_snapshots(self):
            return [snapshot]

    result = run_notification_cycle_from_source(memory_database, Source())

    assert result.snapshots_imported == 1
    assert result.snapshot_duplicates == 0
    assert result.worker is None
    record = NotificationOutboxRepository(memory_database).get(event.event_id)
    assert record is not None
    assert record.delivery_status is NotificationDeliveryStatus.PENDING



def test_source_runtime_rejects_invalid_limits_before_remote_read(memory_database) -> None:
    class UnavailableSource:
        def read_event_snapshots(self):
            raise AssertionError("source must not be read for invalid arguments")

    with pytest.raises(ValueError, match="bridge_limit must be positive"):
        run_notification_cycle_from_source(
            memory_database, UnavailableSource(), bridge_limit=0
        )

    assert NotificationOutboxRepository(memory_database).list() == []
