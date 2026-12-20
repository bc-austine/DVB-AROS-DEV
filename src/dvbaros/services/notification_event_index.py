"""Validated append-only index for durable AFNB runner event snapshots."""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from dvbaros.notifications import NotificationEvent


_ALLOWED_BRANCH_PREFIXES = ("agent/", "aros/checkpoint/")
_EVENT_PATH = re.compile(
    r"^\.aros/checkpoints/[A-Za-z0-9._-]{1,64}/"
    r"[0-9a-fA-F-]{36}/notification-event\.json$"
)
_COMMIT_SHA = re.compile(r"^[0-9a-fA-F]{40}$")


class NotificationEventIndexError(ValueError):
    """Raised when the durable AFNB event index is invalid or conflicting."""


class NotificationEventIndexService:
    """Validate and append snapshots without dropping older notification events."""

    SCHEMA_VERSION = 1
    MAX_EVENTS = 5000

    @classmethod
    def empty_index(cls) -> dict[str, Any]:
        return {"schema_version": cls.SCHEMA_VERSION, "events": []}

    @classmethod
    def validate_index(cls, value: object) -> dict[str, Any]:
        if not isinstance(value, Mapping) or value.get("schema_version") != cls.SCHEMA_VERSION:
            raise NotificationEventIndexError("unsupported AFNB event index version")
        entries = value.get("events")
        if not isinstance(entries, list) or len(entries) > cls.MAX_EVENTS:
            raise NotificationEventIndexError("AFNB event index entries are invalid or exceed the limit")

        validated: list[dict[str, Any]] = []
        seen: dict[str, dict[str, Any]] = {}
        for entry in entries:
            if not isinstance(entry, Mapping):
                raise NotificationEventIndexError("AFNB event index entry must be an object")
            branch = entry.get("source_branch")
            commit = entry.get("source_commit")
            path = entry.get("source_path")
            if not isinstance(branch, str) or not branch.startswith(_ALLOWED_BRANCH_PREFIXES):
                raise NotificationEventIndexError("AFNB event source branch is not authorised")
            if not isinstance(commit, str) or not _COMMIT_SHA.fullmatch(commit):
                raise NotificationEventIndexError("AFNB event source commit is invalid")
            if not isinstance(path, str) or not _EVENT_PATH.fullmatch(path):
                raise NotificationEventIndexError("AFNB event source path is invalid")
            snapshot = entry.get("snapshot")
            if not isinstance(snapshot, Mapping) or snapshot.get("schema_version") != 1:
                raise NotificationEventIndexError("AFNB event snapshot version is invalid")
            try:
                event = NotificationEvent.model_validate(snapshot["event"])
            except (KeyError, TypeError, ValueError) as exc:
                raise NotificationEventIndexError("AFNB event snapshot is invalid") from exc
            normalised = {
                "source_branch": branch,
                "source_commit": commit,
                "source_path": path,
                "snapshot": {
                    "schema_version": 1,
                    "event": event.model_dump(mode="json"),
                },
            }
            existing = seen.get(event.event_id)
            if existing is not None:
                if existing["snapshot"] != normalised["snapshot"]:
                    raise NotificationEventIndexError(
                        "AFNB event ID is indexed with conflicting payloads"
                    )
                continue
            seen[event.event_id] = normalised
            validated.append(normalised)
        return {"schema_version": cls.SCHEMA_VERSION, "events": validated}

    @classmethod
    def append(
        cls,
        index: object,
        *,
        snapshot: Mapping[str, Any],
        source_branch: str,
        source_commit: str,
        source_path: str,
    ) -> tuple[dict[str, Any], bool]:
        current = cls.validate_index(index)
        candidate = cls.validate_index(
            {
                "schema_version": cls.SCHEMA_VERSION,
                "events": [
                    *current["events"],
                    {
                        "source_branch": source_branch,
                        "source_commit": source_commit,
                        "source_path": source_path,
                        "snapshot": snapshot,
                    },
                ],
            }
        )
        event_id = candidate["events"][-1]["snapshot"]["event"]["event_id"]
        already_present = any(
            entry["snapshot"]["event"]["event_id"] == event_id
            for entry in current["events"]
        )
        if len(candidate["events"]) > cls.MAX_EVENTS:
            raise NotificationEventIndexError("AFNB event index capacity reached")
        return candidate, not already_present

    @classmethod
    def snapshots(cls, index: object) -> list[dict[str, Any]]:
        validated = cls.validate_index(index)
        return [entry["snapshot"] for entry in validated["events"]]
