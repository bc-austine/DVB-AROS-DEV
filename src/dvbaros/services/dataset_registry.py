"""Read-only registry and offline integrity checks for dataset manifests.

Manifests are local JSON documents. The registry never downloads data, writes to
the manifest store, contacts Kaggle/Colab, or persists credentials.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import ValidationError

from dvbaros.domain.dataset_manifest import (
    DatasetManifest,
    IntegrityIssue,
    IntegrityReport,
)
from dvbaros.redaction import SafeMessageError

_CHUNK_SIZE = 64 * 1024


class DatasetManifestError(SafeMessageError):
    """Base error for manifest load and registry failures."""


class DuplicateDatasetError(DatasetManifestError):
    """Raised when a dataset id is already registered."""


class DatasetNotFoundError(DatasetManifestError):
    """Raised when a requested dataset id is not registered."""


class DatasetIntegrityError(DatasetManifestError):
    """Raised when verification fails and a strict result is requested."""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


class DatasetManifestRegistry:
    """In-memory, read-only registry of locally loaded dataset manifests."""

    def __init__(self) -> None:
        self._manifests: dict[str, DatasetManifest] = {}

    def register(self, manifest: DatasetManifest) -> DatasetManifest:
        """Register a validated manifest; duplicate dataset ids are rejected."""
        if manifest.dataset_id in self._manifests:
            raise DuplicateDatasetError("dataset id is already registered")
        self._manifests[manifest.dataset_id] = manifest
        return manifest

    def load_file(self, path: str | Path) -> DatasetManifest:
        """Load and validate one local JSON manifest, then register it."""
        manifest_path = Path(path)
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise DatasetManifestError(
                "manifest file could not be read as UTF-8 JSON"
            ) from exc
        try:
            manifest = DatasetManifest.model_validate(payload)
        except ValidationError as exc:
            raise DatasetManifestError("manifest failed typed validation") from exc
        return self.register(manifest)

    def load_directory(
        self, directory: str | Path, *, pattern: str = "*.json"
    ) -> list[DatasetManifest]:
        """Load matching manifests from a directory in deterministic order."""
        base = Path(directory)
        if not base.is_dir():
            raise DatasetManifestError("manifest directory does not exist")
        return [self.load_file(path) for path in sorted(base.glob(pattern))]

    def get(self, dataset_id: str) -> DatasetManifest | None:
        return self._manifests.get(dataset_id)

    def get_or_raise(self, dataset_id: str) -> DatasetManifest:
        manifest = self.get(dataset_id)
        if manifest is None:
            raise DatasetNotFoundError("dataset id is not registered")
        return manifest

    def list(self) -> list[DatasetManifest]:
        return [self._manifests[key] for key in sorted(self._manifests)]

    def verify(self, dataset_id: str, *, root: str | Path) -> IntegrityReport:
        """Check referenced files against their recorded size and SHA-256."""
        manifest = self.get_or_raise(dataset_id)
        base = Path(root).resolve()
        issues: list[IntegrityIssue] = []
        checked = 0

        for item in manifest.files:
            candidate = base / item.path
            resolved = candidate.resolve()
            if not resolved.is_relative_to(base):
                issues.append(
                    IntegrityIssue(
                        code="unsafe_path",
                        path=item.path,
                        detail="resolved path escapes the dataset root",
                    )
                )
                continue
            if not resolved.is_file():
                issues.append(
                    IntegrityIssue(
                        code="missing_file",
                        path=item.path,
                        detail="referenced file does not exist",
                    )
                )
                continue

            actual_size = resolved.stat().st_size
            if actual_size != item.size_bytes:
                issues.append(
                    IntegrityIssue(
                        code="size_mismatch",
                        path=item.path,
                        detail="file size does not match the manifest",
                    )
                )
            actual_checksum = _sha256_file(resolved)
            if actual_checksum != item.sha256:
                issues.append(
                    IntegrityIssue(
                        code="checksum_mismatch",
                        path=item.path,
                        detail="SHA-256 does not match the manifest",
                    )
                )
            checked += 1

        return IntegrityReport(
            dataset_id=manifest.dataset_id,
            root=str(root),
            ok=not issues,
            checked_files=checked,
            issues=issues,
        )

    def verify_or_raise(self, dataset_id: str, *, root: str | Path) -> IntegrityReport:
        report = self.verify(dataset_id, root=root)
        if not report.ok:
            raise DatasetIntegrityError(
                f"dataset integrity check failed for {len(report.issues)} file(s)"
            )
        return report
