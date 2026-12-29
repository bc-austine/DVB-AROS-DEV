"""Unit coverage for typed dataset manifest validation and path safety."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from dvbaros.domain.dataset_manifest import (
    DatasetFile,
    DatasetManifest,
    IntegrityReport,
)
from tests.helpers_dataset import file_entry, make_payload


def test_valid_manifest_parses_and_normalises_paths() -> None:
    payload = make_payload(
        files=[file_entry("data\\sample.csv", b"a,b\n1,2\n")],
        metadata={"tags": ["public", "offline"]},
    )
    manifest = DatasetManifest.model_validate(payload)

    assert manifest.dataset_id == "DS-PUBLIC-001"
    assert manifest.schema_version == 1
    assert manifest.version == "1.0.0"
    assert manifest.files[0].path == "data/sample.csv"
    assert manifest.files[0].sha256 == payload["files"][0]["sha256"].lower()
    assert manifest.metadata == {"tags": ["public", "offline"]}


@pytest.mark.parametrize(
    "bad_path",
    [
        "/etc/passwd",
        "C:\\secret\\data.csv",
        "\\\\server\\share\\data.csv",
        "../outside.csv",
        "data/../outside.csv",
        "./data.csv",
        "data//sample.csv",
        "data/",
        "data\x00.csv",
    ],
)
def test_absolute_and_traversal_paths_are_rejected(bad_path: str) -> None:
    with pytest.raises(ValidationError):
        DatasetFile.model_validate(file_entry(bad_path, b"data"))


@pytest.mark.parametrize(
    "field,value",
    [
        ("dataset_id", "x"),
        ("dataset_id", "has spaces here"),
        ("version", "not-a-version"),
        ("retrieval_timestamp", "2026-12-17T12:00:00"),
        ("licence", ""),
        ("files", []),
    ],
)
def test_invalid_schema_fields_are_rejected(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        DatasetManifest.model_validate(make_payload(**{field: value}))


def test_invalid_checksum_and_size_are_rejected() -> None:
    with pytest.raises(ValidationError):
        DatasetFile.model_validate(
            {"path": "a.csv", "size_bytes": 1, "sha256": "deadbeef"}
        )
    with pytest.raises(ValidationError):
        DatasetFile.model_validate(
            {"path": "a.csv", "size_bytes": -1, "sha256": "0" * 64}
        )


def test_duplicate_file_paths_within_manifest_are_rejected() -> None:
    entry = file_entry("data/sample.csv", b"abc")
    with pytest.raises(ValidationError, match="must not repeat a file path"):
        DatasetManifest.model_validate(make_payload(files=[entry, dict(entry)]))


def test_secret_like_keys_are_rejected_without_disclosure() -> None:
    secret_value = "unit-test-only-token"
    with pytest.raises(ValidationError) as exc:
        DatasetManifest.model_validate(
            make_payload(metadata={"nested": {"access_token": secret_value}})
        )
    assert secret_value not in str(exc.value)
    assert "access_token" not in str(exc.value)


@pytest.mark.parametrize(
    "field,secret",
    [
        ("provenance", "fetched with ghp_" + "a" * 30),
        ("source_provider", "service using sk-" + "b" * 24),
        ("title", "-----BEGIN RSA PRIVATE KEY-----"),
        ("metadata", {"note": "AKIA" + "C" * 16}),
    ],
)
def test_secret_like_values_are_rejected(field: str, secret: object) -> None:
    with pytest.raises(ValidationError) as exc:
        DatasetManifest.model_validate(make_payload(**{field: secret}))
    if isinstance(secret, str):
        assert secret not in str(exc.value)


def test_schema_version_one_is_accepted() -> None:
    manifest = DatasetManifest.model_validate(make_payload(schema_version=1))
    assert manifest.schema_version == 1


@pytest.mark.parametrize(
    "unsupported",
    [0, 2, 3, 99, -1, True, 1.0, "1", None],
)
def test_unsupported_schema_versions_are_rejected(unsupported: object) -> None:
    with pytest.raises(ValidationError, match="unsupported manifest schema version"):
        DatasetManifest.model_validate(make_payload(schema_version=unsupported))


def test_missing_schema_version_defaults_to_one() -> None:
    payload = make_payload()
    payload.pop("schema_version")
    manifest = DatasetManifest.model_validate(payload)
    assert manifest.schema_version == 1


def test_schema_version_error_does_not_echo_the_rejected_value() -> None:
    with pytest.raises(ValidationError) as exc:
        DatasetManifest.model_validate(make_payload(schema_version=424242))
    assert "424242" not in str(exc.value)


def test_schema_version_cannot_be_assigned_an_unsupported_value() -> None:
    manifest = DatasetManifest.model_validate(make_payload())
    with pytest.raises(ValidationError, match="unsupported manifest schema version"):
        manifest.schema_version = 2  # type: ignore[assignment]
    assert manifest.schema_version == 1


def test_integrity_report_is_typed() -> None:
    report = IntegrityReport(
        dataset_id="DS-PUBLIC-001",
        root="/tmp/local-root",
        ok=True,
        checked_files=1,
        issues=[],
    )
    assert report.ok is True
    with pytest.raises(ValidationError):
        IntegrityReport(
            dataset_id="DS-PUBLIC-001",
            root="/tmp/local-root",
            ok="yes",  # type: ignore[arg-type]
            checked_files=1,
        )
