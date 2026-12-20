"""Offline integration coverage for manifest loading and integrity checks."""

from __future__ import annotations

from pathlib import Path

import pytest

from dvbaros.services.dataset_registry import (
    DatasetIntegrityError,
    DatasetManifestError,
    DatasetManifestRegistry,
    DuplicateDatasetError,
)
from tests.helpers_dataset import file_entry, make_payload, write_manifest


def write_data(root: Path, relative: str, data: bytes) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_load_file_get_and_list_are_deterministic(tmp_path: Path) -> None:
    write_manifest(tmp_path / "zeta.json", make_payload(dataset_id="DS-ZETA"))
    write_manifest(tmp_path / "alpha.json", make_payload(dataset_id="DS-ALPHA"))
    registry = DatasetManifestRegistry()

    loaded = registry.load_directory(tmp_path)

    assert [item.dataset_id for item in loaded] == ["DS-ALPHA", "DS-ZETA"]
    assert [item.dataset_id for item in registry.list()] == ["DS-ALPHA", "DS-ZETA"]
    assert registry.get("DS-ALPHA") is not None
    assert registry.get("DS-MISSING") is None


def test_duplicate_dataset_ids_are_rejected(tmp_path: Path) -> None:
    first = write_manifest(tmp_path / "one.json", make_payload(dataset_id="DS-DUP"))
    second = write_manifest(tmp_path / "two.json", make_payload(dataset_id="DS-DUP"))
    registry = DatasetManifestRegistry()
    registry.load_file(first)

    with pytest.raises(DuplicateDatasetError):
        registry.load_file(second)
    assert len(registry.list()) == 1


def test_valid_files_pass_integrity_check(tmp_path: Path) -> None:
    data = b"a,b\n1,2\n"
    write_data(tmp_path / "data", "sample.csv", data)
    manifest_path = write_manifest(
        tmp_path / "manifest.json",
        make_payload(files=[file_entry("data/sample.csv", data)]),
    )
    registry = DatasetManifestRegistry()
    registry.load_file(manifest_path)

    report = registry.verify("DS-PUBLIC-001", root=tmp_path)

    assert report.ok is True
    assert report.checked_files == 1
    assert report.issues == []


def test_missing_file_is_reported(tmp_path: Path) -> None:
    manifest_path = write_manifest(tmp_path / "manifest.json", make_payload())
    registry = DatasetManifestRegistry()
    registry.load_file(manifest_path)

    report = registry.verify("DS-PUBLIC-001", root=tmp_path)

    assert report.ok is False
    assert [issue.code for issue in report.issues] == ["missing_file"]
    assert report.issues[0].path == "data/sample.csv"


def test_size_mismatch_is_reported(tmp_path: Path) -> None:
    data = b"a,b\n1,2\n"
    write_data(tmp_path / "data", "sample.csv", data)
    entry = file_entry("data/sample.csv", data)
    entry["size_bytes"] = len(data) + 1
    manifest_path = write_manifest(
        tmp_path / "manifest.json", make_payload(files=[entry])
    )
    registry = DatasetManifestRegistry()
    registry.load_file(manifest_path)

    report = registry.verify("DS-PUBLIC-001", root=tmp_path)

    assert report.ok is False
    assert [issue.code for issue in report.issues] == ["size_mismatch"]


def test_checksum_mismatch_is_reported(tmp_path: Path) -> None:
    data = b"a,b\n1,2\n"
    write_data(tmp_path / "data", "sample.csv", data)
    entry = file_entry("data/sample.csv", data)
    entry["sha256"] = "0" * 64
    manifest_path = write_manifest(
        tmp_path / "manifest.json", make_payload(files=[entry])
    )
    registry = DatasetManifestRegistry()
    registry.load_file(manifest_path)

    report = registry.verify("DS-PUBLIC-001", root=tmp_path)

    assert report.ok is False
    assert [issue.code for issue in report.issues] == ["checksum_mismatch"]


def test_symlink_escaping_root_is_reported(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside-dataset-file.csv"
    outside.write_bytes(b"secret-like public sample")
    try:
        link = tmp_path / "linked.csv"
        link.symlink_to(outside)
        entry = file_entry("linked.csv", outside.read_bytes())
        manifest_path = write_manifest(
            tmp_path / "manifest.json", make_payload(files=[entry])
        )
        registry = DatasetManifestRegistry()
        registry.load_file(manifest_path)

        report = registry.verify("DS-PUBLIC-001", root=tmp_path)

        assert report.ok is False
        assert [issue.code for issue in report.issues] == ["unsafe_path"]
    finally:
        outside.unlink(missing_ok=True)


def test_secret_like_metadata_is_rejected_without_disclosure(tmp_path: Path) -> None:
    secret_value = "integration-test-only-secret"
    payload = make_payload(metadata={"tags": ["public"], "api_key": secret_value})
    manifest_path = write_manifest(tmp_path / "secret.json", payload)
    registry = DatasetManifestRegistry()

    with pytest.raises(DatasetManifestError) as exc:
        registry.load_file(manifest_path)
    assert secret_value not in str(exc.value)
    assert "api_key" not in str(exc.value)
    assert registry.list() == []


def test_malformed_json_is_rejected_generically(tmp_path: Path) -> None:
    path = tmp_path / "broken.json"
    path.write_text("{not json", encoding="utf-8")
    registry = DatasetManifestRegistry()

    with pytest.raises(DatasetManifestError):
        registry.load_file(path)
    assert registry.list() == []


def test_verify_is_read_only_and_strict_mode_is_generic(tmp_path: Path) -> None:
    data = b"a,b\n1,2\n"
    target = write_data(tmp_path / "data", "sample.csv", data)
    before = target.read_bytes()
    manifest_path = write_manifest(
        tmp_path / "manifest.json",
        make_payload(files=[file_entry("data/sample.csv", data)]),
    )
    registry = DatasetManifestRegistry()
    registry.load_file(manifest_path)

    report = registry.verify_or_raise("DS-PUBLIC-001", root=tmp_path)
    assert report.ok is True
    assert target.read_bytes() == before

    target.write_bytes(b"changed")
    with pytest.raises(DatasetIntegrityError) as exc:
        registry.verify_or_raise("DS-PUBLIC-001", root=tmp_path)
    assert "changed" not in str(exc.value)
    assert "sample.csv" not in str(exc.value)


def test_unknown_dataset_ids_fail_explicitly(tmp_path: Path) -> None:
    registry = DatasetManifestRegistry()
    with pytest.raises(DatasetManifestError):
        registry.get_or_raise("DS-UNKNOWN")
    with pytest.raises(DatasetManifestError):
        registry.verify("DS-UNKNOWN", root=tmp_path)


@pytest.mark.parametrize("unsupported", [0, 2, 42])
def test_json_loading_rejects_unsupported_schema_versions(
    tmp_path: Path, unsupported: int
) -> None:
    path = write_manifest(
        tmp_path / f"version-{unsupported}.json",
        make_payload(schema_version=unsupported),
    )
    registry = DatasetManifestRegistry()

    with pytest.raises(DatasetManifestError) as exc:
        registry.load_file(path)
    assert str(unsupported) not in str(exc.value)
    assert registry.list() == []


def test_version_one_manifest_still_loads_and_verifies(tmp_path: Path) -> None:
    data = b"a,b\n1,2\n"
    write_data(tmp_path / "data", "sample.csv", data)
    manifest_path = write_manifest(
        tmp_path / "manifest.json",
        make_payload(schema_version=1, files=[file_entry("data/sample.csv", data)]),
    )
    registry = DatasetManifestRegistry()

    manifest = registry.load_file(manifest_path)
    report = registry.verify("DS-PUBLIC-001", root=tmp_path)

    assert manifest.schema_version == 1
    assert report.ok is True
    assert report.checked_files == 1
