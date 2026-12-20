"""Read durable AFNB event snapshots from authorised DEV checkpoint branches.

This module is read-only. It never creates branches, commits, pull requests or
changes repository state. Authentication is supplied by the caller and is
never persisted or included in error messages.
"""
from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Mapping
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from dvbaros.notifications import NotificationEvent


DEV_REPOSITORY = "bc-austine/DVB-AROS-DEV"
API_ROOT = "https://api.github.com"
_ALLOWED_BRANCH_PREFIXES = ("agent/", "aros/checkpoint/")
_EVENT_PATH = re.compile(
    r"^\.aros/checkpoints/[A-Za-z0-9._-]{1,64}/"
    r"[0-9a-fA-F-]{36}/notification-event\.json$"
)


class GitHubCheckpointReaderError(RuntimeError):
    """Raised when the DEV checkpoint source cannot be read safely."""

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
                "GitHub checkpoint data could not be read. No automatic retry was attempted."
            ) from None


class GitHubCheckpointEventReader:
    """Discover versioned AFNB event envelopes on DEV runner checkpoint branches."""

    def __init__(
        self,
        *,
        repository_full_name: str = DEV_REPOSITORY,
        token: str | None = None,
        transport: GitHubJsonTransport | None = None,
        timeout_seconds: float = 15.0,
        max_pages: int = 5,
        max_branches: int = 250,
        max_events: int = 500,
    ) -> None:
        if repository_full_name != DEV_REPOSITORY:
            raise ValueError("checkpoint reader is restricted to the authorised DEV repository")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if not 1 <= max_pages <= 20:
            raise ValueError("max_pages must be between 1 and 20")
        if not 1 <= max_branches <= 1000:
            raise ValueError("max_branches must be between 1 and 1000")
        if not 1 <= max_events <= 5000:
            raise ValueError("max_events must be between 1 and 5000")
        self._repository = repository_full_name
        self._token = token.strip() if token and token.strip() else None
        self._transport = transport or UrllibGitHubJsonTransport()
        self._timeout = timeout_seconds
        self._max_pages = max_pages
        self._max_branches = max_branches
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

    def _get(self, path: str) -> Any:
        url = f"{API_ROOT}/repos/{self._repository}{path}"
        return self._transport.get_json(
            url, headers=self._headers(), timeout_seconds=self._timeout
        )

    def _list_checkpoint_branches(self) -> list[tuple[str, str]]:
        branches: list[tuple[str, str]] = []
        for page in range(1, self._max_pages + 1):
            payload = self._get(f"/branches?per_page=100&page={page}")
            if not isinstance(payload, list):
                raise GitHubCheckpointReaderError("GitHub branch listing returned an invalid response")
            for item in payload:
                if not isinstance(item, Mapping):
                    continue
                name = item.get("name")
                commit = item.get("commit")
                sha = commit.get("sha") if isinstance(commit, Mapping) else None
                if (
                    isinstance(name, str)
                    and name.startswith(_ALLOWED_BRANCH_PREFIXES)
                    and isinstance(sha, str)
                    and re.fullmatch(r"[0-9a-fA-F]{40}", sha)
                ):
                    branches.append((name, sha))
                    if len(branches) > self._max_branches:
                        raise GitHubCheckpointReaderError("checkpoint branch limit exceeded")
            if len(payload) < 100:
                return branches
        raise GitHubCheckpointReaderError("branch pagination limit reached; refusing partial discovery")

    def read_event_snapshots(self) -> list[dict[str, Any]]:
        """Return validated snapshots; callers import them idempotently into AFNB."""
        snapshots: list[dict[str, Any]] = []
        for branch, commit_sha in self._list_checkpoint_branches():
            tree = self._get(f"/git/trees/{commit_sha}?recursive=1")
            if not isinstance(tree, Mapping) or not isinstance(tree.get("tree"), list):
                raise GitHubCheckpointReaderError("GitHub checkpoint tree response is invalid")
            if tree.get("truncated") is True:
                raise GitHubCheckpointReaderError(
                    f"checkpoint tree is truncated for branch {branch}; refusing partial discovery"
                )
            for item in tree["tree"]:
                if not isinstance(item, Mapping):
                    continue
                path = item.get("path")
                blob_sha = item.get("sha")
                if not isinstance(path, str) or not _EVENT_PATH.fullmatch(path):
                    continue
                if not isinstance(blob_sha, str) or not re.fullmatch(r"[0-9a-fA-F]{40}", blob_sha):
                    raise GitHubCheckpointReaderError("notification event blob reference is invalid")
                blob = self._get(f"/git/blobs/{blob_sha}")
                if not isinstance(blob, Mapping) or blob.get("encoding") != "base64":
                    raise GitHubCheckpointReaderError("notification event blob encoding is unsupported")
                encoded = blob.get("content")
                if not isinstance(encoded, str):
                    raise GitHubCheckpointReaderError("notification event blob content is missing")
                try:
                    raw = base64.b64decode("".join(encoded.split()), validate=True)
                    snapshot = json.loads(raw.decode("utf-8"))
                    if not isinstance(snapshot, Mapping) or snapshot.get("schema_version") != 1:
                        raise ValueError("unsupported snapshot schema")
                    event = NotificationEvent.model_validate(snapshot["event"])
                except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, ValueError):
                    raise GitHubCheckpointReaderError(
                        f"invalid AFNB event snapshot at {branch}:{path}"
                    ) from None
                snapshots.append(
                    {
                        "schema_version": 1,
                        "event": event.model_dump(mode="json"),
                    }
                )
                if len(snapshots) > self._max_events:
                    raise GitHubCheckpointReaderError("notification event limit exceeded")
        return snapshots
