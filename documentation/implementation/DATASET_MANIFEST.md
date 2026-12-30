# Versioned Research Dataset Manifest and Integrity Checks

This document describes a minimal, read-only registry for recording **public** datasets by reference and verifying local files against a versioned manifest. It is a local Operations Plane primitive: no Kaggle, Colab, network download, paid service, credential or PROD access is involved.

## Why a manifest

A researcher must be able to record what public data a mission used without copying restricted data into Git. The manifest stores metadata and integrity digests only — never dataset contents, credentials or private provider data.

JSON is used because it is already available through the Python standard library. No YAML or other runtime dependency was added.

## Manifest schema

```json
{
  "schema_version": 1,
  "dataset_id": "DS-PUBLIC-001",
  "title": "Public research sample",
  "source_provider": "public-archive",
  "mission": "first-research-mission",
  "version": "1.0.0",
  "licence": "CC-BY-4.0 reference only",
  "retrieval_timestamp": "2026-12-17T12:00:00+00:00",
  "files": [
    {
      "path": "data/sample.csv",
      "size_bytes": 10,
      "sha256": "<64 lowercase hex characters>",
      "metadata": {}
    }
  ],
  "provenance": "Public metadata recorded by reference; no restricted data copied.",
  "metadata": {"tags": ["public"]}
}
```

Required fields: `dataset_id`, `title`, `source_provider`, `mission`, `version`, `licence`, `retrieval_timestamp`, at least one `files` entry and `provenance`. `schema_version` is optional and defaults to **1**, the only supported value.

- `dataset_id`: 3–64 characters, starting alphanumeric, then letters, digits, `.`, `_` or `-`.
- `version`: numeric dotted form, optionally prefixed with `v` (for example `1.0.0`).
- `retrieval_timestamp`: timezone-aware ISO 8601; normalised to UTC.
- `files[].path`: a **relative, normalised POSIX-style path**. Backslashes are normalised to `/`. Absolute paths, Windows drive paths, UNC paths, `.`/`..` components, double separators, trailing separators and null bytes are rejected.
- `files[].size_bytes`: non-negative integer.
- `files[].sha256`: 64 hex characters; normalised to lowercase on load.
- `metadata`: non-secret JSON object.

Typed validation rejects extra fields, wrong types, invalid identifiers, empty file lists and duplicate file paths within one manifest.

## Supported schema versions and future migrations

`schema_version` is typed as `Literal[1]` with a validating constraint, so only
version **1** is accepted. Version `0`, version `2`, any other positive integer,
negative values, booleans, floats, strings and `null` are all rejected with the
generic message `unsupported manifest schema version; only version 1 is
supported`. The rejected value is never echoed. Assignment after construction is
rejected as well, because the model validates on assignment. Omitting the field
retains the documented default of 1, so all existing valid version-1 manifests
remain compatible.

A future schema version must be introduced deliberately, not by merely changing
the number in a manifest:

1. Add a new typed model (or a validated migration function) for the new version
   in `src/dvbaros/domain/dataset_manifest.py`.
2. Extend the supported-version type and validator explicitly, with a mapping
   that converts version-1 fields to the new shape.
3. Add tests proving both old and new manifests validate, that ambiguous fields
   are resolved deterministically, and that all other versions are still
   rejected.
4. Update this document and the PR completion report, and obtain independent
   review before accepting any version above 1.

The registry never guesses or auto-upgrades a manifest version. An unsupported
version fails closed at load time through `DatasetManifestError`.

## Modules

| Module | Responsibility |
|---|---|
| `src/dvbaros/domain/dataset_manifest.py` | Typed Pydantic models, path/checksum validation, secret-like value rejection, integrity report types |
| `src/dvbaros/services/dataset_registry.py` | Read-only in-memory registry, manifest loading, offline size/SHA-256 verification |

## Recording a public dataset

1. Place a JSON manifest in a repository-tracked manifest directory (for example `datasets/manifests/`). Store only the metadata above.
2. Keep the referenced data files outside Git, under a local dataset root. Do not commit data files, `.env`, credentials or provider exports.
3. Load and verify locally:

```python
from dvbaros.services.dataset_registry import DatasetManifestRegistry

registry = DatasetManifestRegistry()
registry.load_directory("datasets/manifests")
report = registry.verify("DS-PUBLIC-001", root="./local-datasets/DS-PUBLIC-001")
print(report.ok, report.checked_files, [issue.code for issue in report.issues])
```

`verify_or_raise()` raises a generic `DatasetIntegrityError` instead of returning a failing report.

## Integrity checks

For each referenced file, in manifest order:

1. Resolve the relative path against the dataset root. A resolved path outside the root is reported as `unsafe_path` (this also catches symlinks that escape the root).
2. A missing file is reported as `missing_file`.
3. A byte-size difference is reported as `size_mismatch`.
4. A SHA-256 difference is reported as `checksum_mismatch`.

Multiple issues can be reported in one deterministic `IntegrityReport`. Verification is read-only: files and manifests are never modified.

## Duplicate IDs and error handling

`register()` and `load_file()` reject a dataset id that is already registered with `DuplicateDatasetError`. Unknown ids raise `DatasetNotFoundError`. Malformed JSON or a manifest that fails typed validation raises a generic `DatasetManifestError` that does not echo file contents or input values. `load_directory()` processes files in sorted order for deterministic duplicate detection.

## Security decisions

- Secret-like **keys** (for example `api_key`, `client_secret`, `access_token`) are rejected recursively in metadata by the shared domain helper.
- Secret-like **values** (private-key blocks, common provider token prefixes) are rejected in every string in the manifest, including nested metadata and free text.
- Errors derive from `SafeMessageError`, which redacts secret-like environment values, and never include the rejected value or key name.
- Manifests describe files only by relative path; absolute paths and traversal are rejected both at validation time and again after resolution during verification.
- No network call, provider SDK, downloader or submission path exists in this module.

## Tests

Deterministic, offline tests live in `tests/unit/test_dataset_manifest.py` and `tests/integration/test_dataset_registry.py`. They cover valid manifests, schema errors, absolute/traversal paths, duplicate ids (within a manifest and across files), missing files, size and checksum mismatches, symlink escape, secret-like metadata/values, malformed JSON, read-only verification and generic error messages.

Schema-version regression coverage includes: version 1 accepted; versions 0, 2, 3, 99 and -1 rejected; boolean/float/string/null values rejected; a missing version defaulting to 1; assignment of an unsupported value rejected; the rejected value absent from the error; JSON loading rejecting unsupported versions without registering the manifest; and a valid version-1 manifest still loading and verifying with correct local integrity.

## Limitations

- The registry is in-memory and must be repopulated from manifest files after a process restart.
- Manifests are never auto-downloaded or ingested; the data root is supplied by the caller.
- SHA-256 verification reads referenced local files; it does not authenticate the original source or prove licence compliance.
- Only JSON manifests are supported. YAML would require a new dependency and is intentionally out of scope.
- Detecting a checksum mismatch does not repair or quarantine the file; that decision is left to a human reviewer.
