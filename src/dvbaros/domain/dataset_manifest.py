"""Typed, read-only dataset manifest models with integrity metadata.

The manifest is a versioned JSON document describing publicly available data by
reference. It never contains dataset contents or credentials, and it is verified
against local files without any network access.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Annotated, Any, Final, Iterator, Literal

from pydantic import (
    Field,
    StrictBool,
    StringConstraints,
    field_validator,
    model_validator,
)

from dvbaros.domain.models import FoundationModel, JsonObject, NonEmptyText, UtcTimestamp

DatasetId = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$")
]
DatasetVersion = Annotated[
    str, StringConstraints(pattern=r"^v?\d+(?:\.\d+){0,3}$")
]
Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-fA-F]{64}$")]

SUPPORTED_SCHEMA_VERSION: Final[int] = 1
"""Only version 1 is supported; later versions require a deliberate migration."""

_SECRET_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----"),
    re.compile(r"\b(?:sk|rk)-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
)


def _iter_strings(value: Any) -> Iterator[str]:
    """Yield every string in a JSON-like structure, including object keys."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, nested in value.items():
            if isinstance(key, str):
                yield key
            yield from _iter_strings(nested)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _iter_strings(item)


def _reject_secret_like_values(value: Any) -> None:
    for text in _iter_strings(value):
        for pattern in _SECRET_VALUE_PATTERNS:
            if pattern.search(text):
                # Generic message: never echo the key, value or pattern.
                raise ValueError("manifest must not contain secret-like values")


def validate_relative_path(value: str) -> str:
    """Normalise and validate a safe, relative POSIX-style file path."""
    if "\x00" in value:
        raise ValueError("file path must not contain null bytes")
    if value.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", value):
        raise ValueError("file path must be relative")
    normalised = value.replace("\\", "/")
    path = PurePosixPath(normalised)
    if path.is_absolute() or path.as_posix() != normalised or normalised.endswith("/"):
        raise ValueError("file path must be a normalised relative path")
    if any(part in {"", ".", ".."} for part in path.parts):
        raise ValueError("file path must not contain traversal components")
    return normalised


class DatasetFile(FoundationModel):
    """One referenced data file: path, byte size and SHA-256 digest only."""

    path: NonEmptyText
    size_bytes: int = Field(ge=0)
    sha256: Sha256Hex
    metadata: JsonObject = Field(default_factory=dict)

    @field_validator("path")
    @classmethod
    def check_relative_path(cls, value: str) -> str:
        return validate_relative_path(value)

    @field_validator("sha256")
    @classmethod
    def normalise_checksum(cls, value: str) -> str:
        return value.lower()

    @field_validator("metadata")
    @classmethod
    def check_metadata_values(cls, value: JsonObject) -> JsonObject:
        _reject_secret_like_values(value)
        return value

    @model_validator(mode="after")
    def check_all_string_values(self) -> DatasetFile:
        _reject_secret_like_values(self.model_dump(mode="python"))
        return self


class IntegrityIssue(FoundationModel):
    """A generic, secret-safe description of one failed integrity check."""

    code: NonEmptyText
    path: NonEmptyText
    detail: NonEmptyText


class IntegrityReport(FoundationModel):
    """Deterministic result of verifying a manifest against local files."""

    dataset_id: DatasetId
    root: NonEmptyText
    ok: StrictBool
    checked_files: int = Field(ge=0)
    issues: list[IntegrityIssue] = Field(default_factory=list)


class DatasetManifest(FoundationModel):
    """Versioned description of a public dataset, recorded by reference."""

    schema_version: Literal[1] = 1
    dataset_id: DatasetId
    title: NonEmptyText
    source_provider: NonEmptyText
    mission: NonEmptyText
    version: DatasetVersion
    licence: NonEmptyText
    retrieval_timestamp: UtcTimestamp
    files: list[DatasetFile] = Field(min_length=1)
    provenance: NonEmptyText
    metadata: JsonObject = Field(default_factory=dict)

    @field_validator("schema_version", mode="before")
    @classmethod
    def reject_unsupported_schema_version(cls, value: Any) -> Any:
        """Fail closed on anything other than the explicitly supported version.

        The message is generic and does not echo the rejected value. ``bool``
        is excluded explicitly because it is a subclass of ``int`` in Python.
        """
        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or value != SUPPORTED_SCHEMA_VERSION
        ):
            raise ValueError(
                "unsupported manifest schema version; only version 1 is supported"
            )
        return value

    @field_validator("metadata")
    @classmethod
    def check_metadata_values(cls, value: JsonObject) -> JsonObject:
        _reject_secret_like_values(value)
        return value

    @field_validator("files")
    @classmethod
    def check_unique_paths(cls, value: list[DatasetFile]) -> list[DatasetFile]:
        paths = [item.path for item in value]
        if len(paths) != len(set(paths)):
            raise ValueError("manifest must not repeat a file path")
        return value

    @field_validator("provenance")
    @classmethod
    def check_provenance_values(cls, value: str) -> str:
        _reject_secret_like_values(value)
        return value

    @model_validator(mode="after")
    def check_all_string_values(self) -> DatasetManifest:
        _reject_secret_like_values(self.model_dump(mode="python"))
        return self
