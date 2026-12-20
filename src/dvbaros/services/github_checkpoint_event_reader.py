"""Read the central AFNB event index from the authorised DEV repository.

This module is read-only. It never creates branches, commits, pull requests or
changes repository state. Authentication is supplied by the caller and is
never persisted or included in error messages.
"""
from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Mapping
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import quote

from dvbaros.services.notification_event_index import (
    NotificationEventIndexError,
    NotificationEventIndexService,
)


DEV_REPOSITORY = "bc-austine/DVB-AROS-DEV"
API_ROOT = "https://api.github.com"
INDEX_BRANCH = "aros/notification-events"
INDEX_PATH = ".aros/notifications/index.json"


class GitHubCheckpointReaderError(RuntimeError):
    """Raised when the DEV checkpoint index cannot be read safely."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_after_seconds: int | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds


class GitHubJsonTransport(Protocol):
    """Small injectable transport contract for deterministic offline tests."""

    def get_json(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        timeout_seconds: float,
    ) -> Any: ...


class UrllibGitHubJsonTransport:
    """Standard-library GitHub REST transport with bounded request timeouts."""

    def get_json(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        timeout_seconds: float,
    ) -> Any:
        request = Request(url, headers=dict(headers), method="GET")
        try:
            with urlopen(request, timeout=timeout_seconds) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            retry_after = exc.headers.get("Retry-After")
            try:
                retry_seconds = int(retry_after) if retry_after else None
            except ValueError:
                retry_seconds = None
            raise GitHubCheckpointReaderError(
                f"GitHub API returned HTTP {exc.code}. No automatic retry was attempted.",
                status_code=exc.code,
                retry_after_seconds=retry_seconds,
            ) from None
        except (URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError):
            raise GitHubCheckpointReaderError(
                "GitHub checkpoint index could not be read. No automatic retry was attempted."
            ) from None


class GitHubCheckpointEventReader:
    """Fetch validated AFNB event snapshots from one read-only DEV index file."""

    def __init__(
        self,
        *,
        repository_full_name: str = DEV_REPOSITORY,
        token: str | None = None,
        transport: GitHubJsonTransport | None = None,
        timeout_seconds: float = 15.0,
        max_events: int = 500,
    ) -> None:
        if repository_full_name != DEV_REPOSITORY:
            raise ValueError("checkpoint reader is restricted to the authorised DEV repository")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if not 1 <= max_events <= NotificationEventIndexService.MAX_EVENTS:
            raise ValueError("max_events is outside the supported bound")
        self._repository = repository_full_name
        self._token = token.strip() if token and token.strip() else None
        self._transport = transport or UrllibGitHubJsonTransport()
        self._timeout = timeout_seconds
        self._max_events = max_events

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "DVB-AROS-DEV-checkpoint-reader",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def read_event_snapshots(self) -> list[dict[str, Any]]:
        """Read one central index; a missing index means no events are available."""
        repository = self._transport.get_json(
            f"{API_ROOT}/repos/{self._repository}",
            headers=self._headers(),
            timeout_seconds=self._timeout,
        )
        if (
            not isinstance(repository, Mapping)
            or repository.get("full_name", "").lower() != self._repository.lower()
        ):
            raise GitHubCheckpointReaderError(
                "GitHub repository access could not be verified for the authorised DEV repository"
            )

        encoded_branch = quote(INDEX_BRANCH, safe="")
        path = quote(INDEX_PATH, safe="/")
        url = f"{API_ROOT}/repos/{self._repository}/contents/{path}?ref={encoded_branch}"
        try:
            payload = self._transport.get_json(
                url, headers=self._headers(), timeout_seconds=self._timeout
            )
        except GitHubCheckpointReaderError as exc:
            if exc.status_code == 404:
                return []
            raise

        if not isinstance(payload, Mapping) or payload.get("encoding") != "base64":
            raise GitHubCheckpointReaderError("GitHub AFNB index response is invalid")
        content = payload.get("content")
        if not isinstance(content, str):
            raise GitHubCheckpointReaderError("GitHub AFNB index content is missing")
        try:
            raw = base64.b64decode("".join(content.split()), validate=True)
            index = json.loads(raw.decode("utf-8"))
            snapshots = NotificationEventIndexService.snapshots(index)
        except (
            binascii.Error,
            UnicodeDecodeError,
            json.JSONDecodeError,
            NotificationEventIndexError,
            TypeError,
            ValueError,
        ):
            raise GitHubCheckpointReaderError(
                "GitHub AFNB index contains invalid or conflicting event data"
            ) from None
        if len(snapshots) > self._max_events:
            raise GitHubCheckpointReaderError("AFNB event index exceeds the configured read limit")
        return snapshots
