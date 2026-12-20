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


COMMIT_SHA = "a" * 40
BLOB_SHA = "b" * 40
EXECUTION_ID = "123e4567-e89b-12d3-a456-426614174000"
EVENT_PATH = (
    ".aros/checkpoints/TASK-123/"
    f"{EXECUTION_ID}/notification-event.json"
)


def snapshot() -> dict:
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
    return {"schema_version": 1, "event": event.model_dump(mode="json")}


class FakeTransport:
    def __init__(self, *, truncated: bool = False) -> None:
        self.truncated = truncated
        encoded = base64.b64encode(
            json.dumps(snapshot()).encode("utf-8")
        ).decode("ascii")
        self.encoded = encoded[:40] + "\n" + encoded[40:]
        self.calls: list[tuple[str, dict[str, str]]] = []

    def get_json(self, url, *, headers, timeout_seconds):
        self.calls.append((url, dict(headers)))
        if "/branches?" in url:
            return [
                {"name": "agent/TASK-123-run", "commit": {"sha": COMMIT_SHA}},
                {"name": "main", "commit": {"sha": "c" * 40}},
            ]
        if f"/git/trees/{COMMIT_SHA}" in url:
            return {
                "truncated": self.truncated,
                "tree": [
                    {"path": EVENT_PATH, "sha": BLOB_SHA, "type": "blob"},
                    {"path": "../outside/notification-event.json", "sha": BLOB_SHA, "type": "blob"},
                ],
            }
        if f"/git/blobs/{BLOB_SHA}" in url:
            return {"encoding": "base64", "content": self.encoded}
        raise AssertionError(f"Unexpected GitHub API request: {url}")


def test_reader_discovers_and_validates_event_from_allowed_dev_branch() -> None:
    transport = FakeTransport()
    reader = GitHubCheckpointEventReader(token="read-only-token", transport=transport)

    events = reader.read_event_snapshots()

    assert len(events) == 1
    assert events[0]["event"]["event_id"] == "opencode-reader-test"
    assert all(
        headers["Authorization"] == "Bearer read-only-token"
        for _, headers in transport.calls
    )
    assert all(DEV_REPOSITORY in url for url, _ in transport.calls)


def test_reader_rejects_truncated_tree_instead_of_returning_partial_results() -> None:
    reader = GitHubCheckpointEventReader(transport=FakeTransport(truncated=True))

    with pytest.raises(GitHubCheckpointReaderError, match="truncated"):
        reader.read_event_snapshots()


def test_reader_is_restricted_to_the_dev_repository() -> None:
    with pytest.raises(ValueError, match="authorised DEV repository"):
        GitHubCheckpointEventReader(
            repository_full_name="bc-austine/DVB-AROS-PROD"
        )


def test_reader_rejects_invalid_bounds() -> None:
    with pytest.raises(ValueError, match="max_branches"):
        GitHubCheckpointEventReader(max_branches=0)


def test_reader_propagates_rate_limit_without_retry_or_token_disclosure() -> None:
    class RateLimitedTransport:
        def get_json(self, url, *, headers, timeout_seconds):
            raise GitHubCheckpointReaderError(
                "GitHub API returned HTTP 429.",
                status_code=429,
                retry_after_seconds=120,
            )

    reader = GitHubCheckpointEventReader(
        token="never-print-this-token", transport=RateLimitedTransport()
    )
    with pytest.raises(GitHubCheckpointReaderError) as error:
        reader.read_event_snapshots()

    assert error.value.status_code == 429
    assert error.value.retry_after_seconds == 120
    assert "never-print-this-token" not in str(error.value)
