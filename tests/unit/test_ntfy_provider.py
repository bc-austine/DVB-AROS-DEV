from __future__ import annotations

import json
from urllib.error import HTTPError

import pytest

from dvbaros.notifications import (
    NotificationEvent,
    NotificationEventType,
    NotificationPriority,
)
from dvbaros.services.ntfy_provider import NtfyNotificationProvider, TOPIC_ENV_VAR


def make_event() -> NotificationEvent:
    return NotificationEvent(
        event_id="evt-ntfy",
        event_type=NotificationEventType.TASK_COMPLETED,
        task_id="TASK-NTFY",
        status="completed",
        summary="Task completed; review evidence.",
    )


class FakeResponse:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limit: int) -> bytes:
        assert limit == 4096
        return json.dumps({"id": "ntfy-message-1"}).encode()


def test_provider_posts_summary_and_returns_provider_acceptance(monkeypatch) -> None:
    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr("dvbaros.services.ntfy_provider.urlopen", fake_urlopen)
    provider = NtfyNotificationProvider(
        "https://ntfy.sh/private-topic", timeout_seconds=3
    )

    result = provider.publish(make_event())

    assert result.accepted is True
    assert result.message_id == "ntfy-message-1"
    assert captured["request"].full_url == "https://ntfy.sh/private-topic"
    assert captured["request"].data == b"Task completed; review evidence."
    assert captured["timeout"] == 3
    assert captured["request"].get_header("Content-type") == "text/plain; charset=utf-8"
    assert captured["request"].get_header("Priority") == "3"



def test_provider_maps_high_priority_to_ntfy_numeric_priority(monkeypatch) -> None:
    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        return FakeResponse()

    monkeypatch.setattr("dvbaros.services.ntfy_provider.urlopen", fake_urlopen)
    high_priority_event = make_event().model_copy(
        update={"priority": NotificationPriority.HIGH}
    )
    NtfyNotificationProvider("https://ntfy.sh/private-topic").publish(
        high_priority_event
    )

    assert captured["request"].get_header("Priority") == "4"


def test_provider_classifies_permanent_http_rejection(monkeypatch) -> None:
    def reject(request, timeout):
        raise HTTPError(request.full_url, 403, "forbidden", {}, None)

    monkeypatch.setattr("dvbaros.services.ntfy_provider.urlopen", reject)
    result = NtfyNotificationProvider(
        "https://ntfy.sh/private-topic"
    ).publish(make_event())

    assert result.accepted is False
    assert result.permanent_failure is True
    assert "rejected" in result.response_summary


def test_provider_classifies_rate_limit_as_retryable(monkeypatch) -> None:
    def rate_limited(request, timeout):
        raise HTTPError(request.full_url, 429, "rate limited", {}, None)

    monkeypatch.setattr("dvbaros.services.ntfy_provider.urlopen", rate_limited)
    result = NtfyNotificationProvider(
        "https://ntfy.sh/private-topic"
    ).publish(make_event())

    assert result.accepted is False
    assert result.permanent_failure is False


def test_provider_never_exposes_topic_url_in_connection_error(monkeypatch) -> None:
    def fail(request, timeout):
        raise TimeoutError("private topic URL leaked by network layer")

    monkeypatch.setattr("dvbaros.services.ntfy_provider.urlopen", fail)
    result = NtfyNotificationProvider(
        "https://ntfy.sh/private-topic-secret"
    ).publish(make_event())

    assert result.accepted is False
    assert result.response_summary == "ntfy provider connection failed or timed out."
    assert "private-topic-secret" not in (result.response_summary or "")


@pytest.mark.parametrize(
    "topic_url",
    [
        "http://ntfy.sh/topic",
        "https://example.com/topic",
        "https://user:password@ntfy.sh/topic",
        "https://ntfy.sh/topic?token=secret",
        "https://ntfy.sh/topic/extra",
    ],
)
def test_provider_rejects_unsafe_topic_urls(topic_url: str) -> None:
    with pytest.raises(ValueError, match="single-topic HTTPS URL"):
        NtfyNotificationProvider(topic_url)


def test_provider_loads_topic_from_environment(monkeypatch) -> None:
    monkeypatch.setenv(TOPIC_ENV_VAR, "https://ntfy.sh/private-topic")
    provider = NtfyNotificationProvider.from_environment()
    assert provider.name == "ntfy"


def test_provider_requires_environment_configuration(monkeypatch) -> None:
    monkeypatch.delenv(TOPIC_ENV_VAR, raising=False)
    with pytest.raises(ValueError, match=TOPIC_ENV_VAR):
        NtfyNotificationProvider.from_environment()
