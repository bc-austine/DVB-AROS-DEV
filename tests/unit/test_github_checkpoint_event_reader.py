from __future__ import annotations

import base64
import json

import pytest

from dvbaros.notifications import NotificationEvent, NotificationEventType
from dvbaros.services.github_checkpoint_event_reader import (
    DEV_REPOSITORY,
    GitHubCheckpointEventReader,
    GitHubCheckpointReaderError,
)


EXECUTION_ID = "123e4567-e89b-12d3-a456-426614174000"
EVENT_PATH = (
    ".aros/checkpoints/TASK-123/"
    f"{EXECUTION_ID}/notification-event.json"
)


def make_index() -> dict:
    event = NotificationEvent(
        event_id="opencode-reader-test",
        event_type=NotificationEventType.TASK_COMPLETED,
        task_id="TASK-123",
        status="completed",
        summary="Execution is ready for review.",
        report_url="https://github.com/bc-austine/DVB-AROS-DEV/blob/branch/report.json",
        checkpoint_id="checkpoint-reader",
        correlation_id="execution-reader",
    )
    snapshot = {"schema_version": 1, "event": event.model_dump(mode="json")}
    return {
        "schema_version": 1,
        "events": [
            {
                "source_branch": "agent/TASK-123-run",
                "source_commit": "a" * 40,
                "source_path": EVENT_PATH,
                "snapshot": snapshot,
            }
        ],
    }


class FakeTransport:
    def __init__(self, payload=None, *, error=None, repository_error=None) -> None:
        self.payload = payload
        self.error = error
        self.repository_error = repository_error
        encoded = base64.b64encode(
            json.dumps(payload if payload is not None else make_index()).encode("utf-8")
        ).decode("ascii")
        self.content = encoded[:40] + "\n" + encoded[40:]
        self.calls: list[tuple[str, dict[str, str]]] = []

    def get_json(self, url, *, headers, timeout_seconds):
        self.calls.append((url, dict(headers)))
        if url.endswith(f"/repos/{DEV_REPOSITORY}"):
            if self.repository_error is not None:
                raise self.repository_error
            return {"full_name": DEV_REPOSITORY}
        if self.error is not None:
            raise self.error
        return {"encoding": "base64", "content": self.content}


def test_reader_fetches_and_validates_central_dev_event_index() -> None:
    transport = FakeTransport()
    reader = GitHubCheckpointEventReader(token="read-only-token", transport=transport)

    events = reader.read_event_snapshots()

    assert len(events) == 1
    assert events[0]["event"]["event_id"] == "opencode-reader-test"
    assert len(transport.calls) == 2
    url, headers = transport.calls[0]
    assert DEV_REPOSITORY in url
    assert ".aros/notifications/index.json" in url
    assert "aros%2Fnotification-events" in url
    assert headers["Authorization"] == "Bearer read-only-token"


def test_reader_treats_missing_index_as_empty_event_source() -> None:
    transport = FakeTransport(
        error=GitHubCheckpointReaderError("not found", status_code=404)
    )
    reader = GitHubCheckpointEventReader(transport=transport)

    assert reader.read_event_snapshots() == []


def test_reader_does_not_mistake_missing_private_repo_access_for_empty_index() -> None:
    transport = FakeTransport(
        repository_error=GitHubCheckpointReaderError("not found", status_code=404)
    )
    reader = GitHubCheckpointEventReader(transport=transport)

    with pytest.raises(GitHubCheckpointReaderError, match="not found"):
        reader.read_event_snapshots()


def test_reader_rejects_invalid_index_content() -> None:
    transport = FakeTransport(payload={"schema_version": 77, "events": []})
    reader = GitHubCheckpointEventReader(transport=transport)

    with pytest.raises(GitHubCheckpointReaderError, match="invalid or conflicting"):
        reader.read_event_snapshots()


def test_reader_is_restricted_to_the_dev_repository() -> None:
    with pytest.raises(ValueError, match="authorised DEV repository"):
        GitHubCheckpointEventReader(
            repository_full_name="bc-austine/DVB-AROS-PROD"
        )


def test_reader_rejects_invalid_bounds() -> None:
    with pytest.raises(ValueError, match="max_events"):
        GitHubCheckpointEventReader(max_events=0)


def test_reader_propagates_rate_limit_without_retry_or_token_disclosure() -> None:
    transport = FakeTransport(
        error=GitHubCheckpointReaderError(
            "GitHub API returned HTTP 429.",
            status_code=429,
            retry_after_seconds=120,
        )
    )
    reader = GitHubCheckpointEventReader(
        token="never-print-this-token", transport=transport
    )
    with pytest.raises(GitHubCheckpointReaderError) as error:
        reader.read_event_snapshots()

    assert error.value.status_code == 429
    assert error.value.retry_after_seconds == 120
    assert "never-print-this-token" not in str(error.value)
