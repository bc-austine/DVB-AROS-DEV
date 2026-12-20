from __future__ import annotations

from datetime import timedelta

from dvbaros.domain.models import utc_now
from dvbaros.notifications import (
    MockNotificationProvider,
    NotificationDeliveryStatus,
    NotificationEvent,
    NotificationEventType,
    NotificationProviderResult,
)
from dvbaros.persistence.database import Database
from dvbaros.persistence.notification_repository import NotificationOutboxRepository
from dvbaros.services.notification_service import NotificationService
from dvbaros.services.notification_worker import NotificationDeliveryWorker


def event(event_id: str) -> NotificationEvent:
    return NotificationEvent(
        event_id=event_id,
        event_type=NotificationEventType.TASK_BLOCKED,
        task_id="TASK-42",
        status="blocked",
        summary="A decision is required.",
    )


def make_outbox() -> tuple[Database, NotificationOutboxRepository]:
    database = Database(":memory:")
    database.initialize()
    return database, NotificationOutboxRepository(database)


def test_service_enqueues_once_and_worker_records_provider_acceptance() -> None:
    database, outbox = make_outbox()
    try:
        service = NotificationService(outbox)
        assert service.enqueue(event("evt-worker")) is True
        assert service.enqueue(event("evt-worker")) is False

        provider = MockNotificationProvider()
        worker = NotificationDeliveryWorker(outbox, provider)
        result = worker.process_due()

        assert result.claimed == 1
        assert result.accepted == 1
        assert result.retry_scheduled == 0
        assert provider.published_event_ids == ["evt-worker"]
        record = outbox.get("evt-worker")
        assert record is not None
        assert record.delivery_status is NotificationDeliveryStatus.ACCEPTED_BY_PROVIDER
    finally:
        database.close()


def test_worker_schedules_exponential_retry_without_sleeping() -> None:
    database, outbox = make_outbox()
    try:
        outbox.enqueue(event("evt-retry"), max_attempts=3)
        provider = MockNotificationProvider(
            NotificationProviderResult(
                accepted=False,
                response_summary="Temporary provider outage.",
            )
        )
        worker = NotificationDeliveryWorker(
            outbox, provider, base_delay_seconds=20, max_delay_seconds=60
        )
        instant = utc_now()
        result = worker.process_due(now=instant)

        assert result.retry_scheduled == 1
        record = outbox.get("evt-retry")
        assert record is not None
        assert record.delivery_status is NotificationDeliveryStatus.RETRY_SCHEDULED
        assert record.available_at == instant + timedelta(seconds=20)
    finally:
        database.close()


def test_worker_records_permanent_provider_failure() -> None:
    database, outbox = make_outbox()
    try:
        outbox.enqueue(event("evt-permanent"))
        provider = MockNotificationProvider(
            NotificationProviderResult(
                accepted=False,
                permanent_failure=True,
                response_summary="Provider rejected the destination.",
            )
        )
        result = NotificationDeliveryWorker(outbox, provider).process_due()
        assert result.permanently_failed == 1
        record = outbox.get("evt-permanent")
        assert record is not None
        assert record.delivery_status is NotificationDeliveryStatus.PERMANENTLY_FAILED
    finally:
        database.close()


def test_worker_recovers_provider_exception_as_bounded_retry() -> None:
    class BrokenProvider:
        name = "broken"

        def publish(self, notification_event: NotificationEvent) -> NotificationProviderResult:
            raise TimeoutError("temporary timeout")

    database, outbox = make_outbox()
    try:
        outbox.enqueue(event("evt-exception"))
        result = NotificationDeliveryWorker(
            outbox, BrokenProvider(), base_delay_seconds=5
        ).process_due()
        assert result.retry_scheduled == 1
        record = outbox.get("evt-exception")
        assert record is not None
        assert record.delivery_status is NotificationDeliveryStatus.RETRY_SCHEDULED
        assert "TimeoutError" in (record.last_error or "")
    finally:
        database.close()
