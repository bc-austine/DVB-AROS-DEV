from __future__ import annotations

import pytest

from dvbaros.notifications import NotificationEvent, NotificationEventType
from dvbaros.persistence.database import Database
from dvbaros.persistence.notification_repository import NotificationOutboxRepository
from dvbaros.services.notification_event_snapshot import (
    NotificationEventSnapshotError,
    NotificationEventSnapshotService,
)


def make_event(event_id: str = "opencode-execution-123") -> NotificationEvent:
    return NotificationEvent(
        event_id=event_id,
        event_type=NotificationEventType.TASK_PARTIAL,
        task_id="AROS-TASK-123",
        status="partial",
        summary="Execution produced recoverable partial work.",
        report_url="https://github.com/example/repo/blob/branch/report.json",
        checkpoint_id="checkpoint-123",
        correlation_id="execution-123",
    )


def make_outbox() -> tuple[Database, NotificationOutboxRepository]:
    database = Database(":memory:")
    database.initialize()
    return database, NotificationOutboxRepository(database)


def test_event_snapshot_round_trip_and_idempotent_import() -> None:
    database, outbox = make_outbox()
    try:
        event = make_event()
        snapshot = NotificationEventSnapshotService.export_event(event)

        first = NotificationEventSnapshotService.import_event(outbox, snapshot)
        second = NotificationEventSnapshotService.import_event(outbox, snapshot)

        assert first.event_id == event.event_id
        assert first.created is True
        assert second.created is False
        record = outbox.get(event.event_id)
        assert record is not None
        assert record.event == event
    finally:
        database.close()


def test_event_snapshot_rejects_unsupported_version() -> None:
    database, outbox = make_outbox()
    try:
        with pytest.raises(NotificationEventSnapshotError, match="version"):
            NotificationEventSnapshotService.import_event(
                outbox, {"schema_version": 99, "event": make_event().model_dump(mode="json")}
            )
    finally:
        database.close()


def test_event_snapshot_rejects_invalid_event_payload() -> None:
    database, outbox = make_outbox()
    try:
        with pytest.raises(NotificationEventSnapshotError, match="invalid"):
            NotificationEventSnapshotService.import_event(
                outbox, {"schema_version": 1, "event": {"event_id": "missing-fields"}}
            )
    finally:
        database.close()


def test_event_snapshot_rejects_conflicting_reuse_of_event_id() -> None:
    database, outbox = make_outbox()
    try:
        original = make_event()
        NotificationEventSnapshotService.import_event(
            outbox, NotificationEventSnapshotService.export_event(original)
        )
        conflicting = make_event().model_copy(
            update={"summary": "A different payload with the same stable event ID."}
        )
        with pytest.raises(ValueError, match="different payload"):
            NotificationEventSnapshotService.import_event(
                outbox, NotificationEventSnapshotService.export_event(conflicting)
            )
    finally:
        database.close()



def test_snapshot_batch_validates_all_items_before_any_outbox_write() -> None:
    database, outbox = make_outbox()
    try:
        valid = NotificationEventSnapshotService.export_event(make_event("evt-atomic-valid"))
        invalid = {"schema_version": 1, "event": {"event_id": "missing-required-fields"}}

        with pytest.raises(NotificationEventSnapshotError, match="invalid"):
            NotificationEventSnapshotService.import_events(outbox, [valid, invalid])

        assert outbox.list() == []
    finally:
        database.close()


def test_snapshot_batch_rolls_back_conflicting_duplicate_event_ids() -> None:
    database, outbox = make_outbox()
    try:
        original = make_event("evt-atomic-conflict")
        conflicting = original.model_copy(
            update={"summary": "Conflicting event content must roll back the batch."}
        )
        snapshots = [
            NotificationEventSnapshotService.export_event(original),
            NotificationEventSnapshotService.export_event(conflicting),
        ]

        with pytest.raises(ValueError, match="different payload"):
            NotificationEventSnapshotService.import_events(outbox, snapshots)

        assert outbox.list() == []
    finally:
        database.close()
