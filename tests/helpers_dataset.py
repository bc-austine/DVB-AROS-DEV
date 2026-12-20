"""Deterministic, offline manifest fixtures for dataset registry tests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

RETRIEVAL_TIMESTAMP = "2026-12-17T12:00:00+00:00"


def file_entry(path: str, data: bytes) -> dict[str, Any]:
    return {
        "path": path,
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def make_payload(
    dataset_id: str = "DS-PUBLIC-001",
    *,
    files: list[dict[str, Any]] | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": 1,
        "dataset_id": dataset_id,
        "title": "Public research sample",
        "source_provider": "public-archive",
        "mission": "first-research-mission",
        "version": "1.0.0",
        "licence": "CC-BY-4.0 reference only",
        "retrieval_timestamp": RETRIEVAL_TIMESTAMP,
        "files": (
            files
            if files is not None
            else [file_entry("data/sample.csv", b"a,b\n1,2\n")]
        ),
        "provenance": "Public metadata recorded by reference; no restricted data copied.",
        "metadata": {"tags": ["public"]},
    }
    payload.update(overrides)
    return payload


def write_manifest(path: Path, payload: dict[str, Any]) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path
