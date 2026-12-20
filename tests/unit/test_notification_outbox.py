from __future__ import annotations

from datetime import timedelta

import pytest

from dvbaros.domain.models import utc_now
from dvbaros.notifications import (
    NotificationDeliveryStatus,
    NotificationEvent,
    NotificationEventType,
)
from dvbaros.persistence.database import Database
from dvbaros.persistence.notification_repository import NotificationOutboxRepository


def make_event(event_id: str = "evt-001") -> NotificationEvent:
    return NotificationEvent(
        event_id=event_id,
        event_type=NotificationEventType.TASK_COMPLETED,
        task_id="TASK-001",
        status="ready_for_review",
        summary="Task completion evidence is available.",
        report_url="https://github.com/example/repo/pull/10",
    )


@pytest.fixture
def outbox() -> NotificationOutboxRepository:
    database = Database(":memory:")
    database.initialize()
    yield NotificationOutboxRepository(database)
    database.close()


def test_enqueue_is_deduplicated_by_stable_event_id(
    outbox: NotificationOutboxRepository,
) -> None:
    first, created_first = outbox.enqueue(make_event())
    duplicate, created_duplicate = outbox.enqueue(make_event())

    assert created_first is True
    assert created_duplicate is False
    assert first.event.event_id == duplicate.event.event_id
    assert len(outbox.list()) == 1


def test_provider_acceptance_is_not_handset_delivery(
    outbox: NotificationOutboxRepository,
) -> None:
    outbox.enqueue(make_event())
    claimed = outbox.claim_due()
    assert len(claimed) == 1
    assert claimed[0].delivery_status is NotificationDeliveryStatus.SENDING
    assert claimed[0].attempts == 1

    accepted = outbox.mark_accepted(
        "evt-001",
        provider_name="mock",
        provider_message_id="message-001",
        provider_response="accepted",
    )
    assert accepted.delivery_status is NotificationDeliveryStatus.ACCEPTED_BY_PROVIDER

    delivered = outbox.mark_delivered_if_confirmed("evt-001")
    assert delivered.delivery_status is NotificationDeliveryStatus.DELIVERED_IF_CONFIRMED


def test_retry_is_bounded_and_becomes_permanent_failure(
    outbox: NotificationOutboxRepository,
) -> None:
    outbox.enqueue(make_event(), max_attempts=2)
    first = outbox.claim_due()[0]
    retry = outbox.schedule_retry(
        first.event.event_id,
        available_at=utc_now() - timedelta(seconds=1),
        error="temporary provider outage",
    )
    assert retry.delivery_status is NotificationDeliveryStatus.RETRY_SCHEDULED

    second = outbox.claim_due()[0]
    assert second.attempts == 2
    failed = outbox.schedule_retry(
        second.event.event_id,
        available_at=utc_now(),
        error="provider still unavailable",
    )
    assert failed.delivery_status is NotificationDeliveryStatus.PERMANENTLY_FAILED
    assert outbox.claim_due() == []


def test_stale_sending_claim_is_recovered_without_losing_event(
    outbox: NotificationOutboxRepository,
) -> None:
    outbox.enqueue(make_event())
    outbox.claim_due()
    recovered = outbox.recover_stale_sending(
        stale_before=utc_now() + timedelta(seconds=1),
        retry_at=utc_now(),
    )
    assert recovered == 1
    record = outbox.get("evt-001")
    assert record is not None
    assert record.delivery_status is NotificationDeliveryStatus.RETRY_SCHEDULED
    assert record.attempts == 1


def test_notification_event_requires_task_or_phase_and_https_links() -> None:
    with pytest.raises(ValueError, match="identify a task or phase"):
        NotificationEvent(
            event_id="evt-empty",
            event_type=NotificationEventType.TASK_BLOCKED,
            status="blocked",
            summary="Waiting for a decision.",
        )

    with pytest.raises(ValueError, match="HTTPS"):
        NotificationEvent(
            event_id="evt-bad-link",
            event_type=NotificationEventType.TASK_COMPLETED,
            task_id="TASK-001",
            status="ready_for_review",
            summary="Review available.",
            report_url="http://example.com/report",
        )

    with pytest.raises(ValueError, match="credentials"):
        NotificationEvent(
            event_id="evt-token-link",
            event_type=NotificationEventType.TASK_COMPLETED,
            task_id="TASK-001",
            status="ready_for_review",
            summary="Review available.",
            report_url="https://github.com/example/repo?token=unsafe",
        )


def test_outbox_rejects_invalid_state_transitions(
    outbox: NotificationOutboxRepository,
) -> None:
    outbox.enqueue(make_event())
    with pytest.raises(ValueError, match="state changed or transition is invalid"):
        outbox.mark_accepted("evt-001", provider_name="mock")



def test_duplicate_event_id_with_different_payload_is_rejected(
    outbox: NotificationOutboxRepository,
) -> None:
    outbox.enqueue(make_event())
    conflicting = make_event().model_copy(update={"summary": "Different content."})
    with pytest.raises(ValueError, match="different payload"):
        outbox.enqueue(conflicting)


def test_provider_diagnostics_are_redacted_before_database_persistence(
    outbox: NotificationOutboxRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "very-secret-provider-value"
    monkeypatch.setenv("DVB_AROS_API_KEY", secret)
    outbox.enqueue(make_event())
    outbox.claim_due()
    outbox.mark_permanently_failed(
        "evt-001", error=f"Provider rejected request with key {secret}"
    )

    raw = outbox._database.connect().execute(
        "SELECT last_error FROM notification_outbox WHERE event_id = ?",
        ("evt-001",),
    ).fetchone()[0]

    assert secret not in raw
    assert "[REDACTED]" in raw


def test_provider_response_is_redacted_before_database_persistence(
    outbox: NotificationOutboxRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "provider-response-secret"
    monkeypatch.setenv("DVB_AROS_API_KEY", secret)
    outbox.enqueue(make_event())
    outbox.claim_due()
    outbox.mark_accepted(
        "evt-001",
        provider_name="mock",
        provider_response=f"accepted with key {secret}",
    )

    raw = outbox._database.connect().execute(
        "SELECT provider_response FROM notification_outbox WHERE event_id = ?",
        ("evt-001",),
    ).fetchone()[0]

    assert secret not in raw
    assert "[REDACTED]" in raw
