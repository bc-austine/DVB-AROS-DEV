from __future__ import annotations

import pytest

from dvbaros.notifications import NotificationEvent, NotificationEventType
from dvbaros.services.notification_event_index import (
    NotificationEventIndexError,
    NotificationEventIndexService,
)


EXECUTION_ID = "123e4567-e89b-12d3-a456-426614174000"
EVENT_PATH = (
    ".aros/checkpoints/TASK-INDEX/"
    f"{EXECUTION_ID}/notification-event.json"
)


def make_snapshot(summary: str = "Execution is ready for review.") -> dict:
    event = NotificationEvent(
        event_id="opencode-index-event",
        event_type=NotificationEventType.TASK_COMPLETED,
        task_id="TASK-INDEX",
        status="completed",
        summary=summary,
    )
    return {"schema_version": 1, "event": event.model_dump(mode="json")}


def source_entry(snapshot: dict | None = None) -> dict:
    return {
        "source_branch": "agent/TASK-INDEX-12345678",
        "source_commit": "a" * 40,
        "source_path": EVENT_PATH,
        "snapshot": snapshot or make_snapshot(),
    }


def test_index_appends_and_exports_snapshot() -> None:
    index, added = NotificationEventIndexService.append(
        NotificationEventIndexService.empty_index(),
        snapshot=make_snapshot(),
        source_branch="agent/TASK-INDEX-12345678",
        source_commit="a" * 40,
        source_path=EVENT_PATH,
    )

    assert added is True
    assert len(NotificationEventIndexService.snapshots(index)) == 1
    assert NotificationEventIndexService.snapshots(index)[0]["event"]["event_id"] == "opencode-index-event"


def test_index_append_is_idempotent_for_same_event_payload() -> None:
    entry = source_entry()
    first = NotificationEventIndexService.validate_index(
        {"schema_version": 1, "events": [entry]}
    )
    updated, added = NotificationEventIndexService.append(
        first,
        snapshot=entry["snapshot"],
        source_branch=entry["source_branch"],
        source_commit="b" * 40,
        source_path=entry["source_path"],
    )

    assert added is False
    assert len(updated["events"]) == 1


def test_index_rejects_conflicting_reuse_of_event_id() -> None:
    first = NotificationEventIndexService.validate_index(
        {"schema_version": 1, "events": [source_entry()]}
    )
    with pytest.raises(NotificationEventIndexError, match="conflicting"):
        NotificationEventIndexService.append(
            first,
            snapshot=make_snapshot("Different substantive payload."),
            source_branch="agent/TASK-INDEX-87654321",
            source_commit="b" * 40,
            source_path=EVENT_PATH,
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("source_branch", "main"),
        ("source_commit", "not-a-commit"),
        ("source_path", "../outside/notification-event.json"),
    ],
)
def test_index_rejects_unauthorised_or_invalid_source_metadata(field, value) -> None:
    entry = source_entry()
    entry[field] = value
    with pytest.raises(NotificationEventIndexError):
        NotificationEventIndexService.validate_index(
            {"schema_version": 1, "events": [entry]}
        )


def test_index_rejects_unsupported_schema() -> None:
    with pytest.raises(NotificationEventIndexError, match="version"):
        NotificationEventIndexService.validate_index(
            {"schema_version": 2, "events": []}
        )
