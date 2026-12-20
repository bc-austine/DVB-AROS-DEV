"""Zero-dependency ntfy.sh adapter for AFNB.

The topic URL is treated as a bearer secret: it is read from the environment,
never included in errors, and never written to the outbox or logs.
"""
from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from dvbaros.notifications import NotificationEvent, NotificationProviderResult


TOPIC_ENV_VAR = "DVB_AROS_NTFY_TOPIC_URL"


class NtfyNotificationProvider:
    """Publish concise notification summaries to a private ntfy.sh topic."""

    name = "ntfy"

    def __init__(self, topic_url: str, *, timeout_seconds: float = 10.0) -> None:
        parsed = urlparse(topic_url)
        if (
            parsed.scheme != "https"
            or parsed.hostname != "ntfy.sh"
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or len([part for part in parsed.path.split("/") if part]) != 1
        ):
            raise ValueError(
                "ntfy topic must be a single-topic HTTPS URL hosted on ntfy.sh"
            )
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._topic_url = topic_url
        self._timeout = timeout_seconds

    @classmethod
    def from_environment(cls) -> "NtfyNotificationProvider":
        topic_url = os.environ.get(TOPIC_ENV_VAR, "").strip()
        if not topic_url:
            raise ValueError(f"{TOPIC_ENV_VAR} is not configured")
        return cls(topic_url)

    def publish(self, event: NotificationEvent) -> NotificationProviderResult:
        # ntfy uses numeric priorities: 3 is the normal default and 4 is high.
        priority = "4" if event.priority.value == "high" else "3"
        request = Request(
            self._topic_url,
            data=event.summary.encode("utf-8"),
            headers={
                "Content-Type": "text/plain; charset=utf-8",
                "Title": f"DVB-AROS: {event.event_type.value}",
                "Priority": priority,
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=self._timeout) as response:
                payload = response.read(4096).decode("utf-8", errors="replace")
                try:
                    message_id = json.loads(payload).get("id")
                except (json.JSONDecodeError, AttributeError):
                    message_id = None
                return NotificationProviderResult(
                    accepted=200 <= response.status < 300,
                    permanent_failure=not 200 <= response.status < 300,
                    message_id=message_id if isinstance(message_id, str) else None,
                    response_summary="Accepted by ntfy provider."
                    if 200 <= response.status < 300
                    else "ntfy provider returned an unsuccessful response.",
                )
        except HTTPError as exc:
            permanent = 400 <= exc.code < 500 and exc.code != 429
            return NotificationProviderResult(
                accepted=False,
                permanent_failure=permanent,
                response_summary=(
                    "ntfy provider rejected the notification."
                    if permanent
                    else "ntfy provider is temporarily unavailable."
                ),
            )
        except (TimeoutError, URLError, OSError):
            return NotificationProviderResult(
                accepted=False,
                response_summary="ntfy provider connection failed or timed out.",
            )
