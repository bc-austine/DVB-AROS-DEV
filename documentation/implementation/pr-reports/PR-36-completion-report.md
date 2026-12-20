# PR #36 Completion Report — Versioned Dataset Manifest and Integrity Checks

## Executive Summary

This PR implements Issue #33: a minimal, versioned JSON dataset manifest format and a read-only registry that verifies referenced local files against recorded byte sizes and SHA-256 digests. It lets a researcher record public datasets by reference without copying restricted data, credentials or provider exports into Git.

Typed Pydantic validation rejects malformed schemas, unsupported schema versions, absolute and traversal paths, duplicate dataset ids, secret-like metadata keys and secret-like values. Verification is fully offline and collects missing-file, size-mismatch, checksum-mismatch and path-escape issues deterministically. No Kaggle, Colab, network download, paid service, credential, deployment or PROD path is involved.

An independent review found that `schema_version: PositiveInt = 1` accepted any positive integer, including unsupported future versions. This correction makes version 1 the only accepted value using `Literal[1]` plus an explicit generic validator. All other values fail closed with a clear message that never echoes the rejected input. Valid version-1 manifests, including ones that omit the field, remain fully backward compatible.

**Final correction commit SHA:** `72d7230bc40a9d219d67bbe0bc3e9d8758014773`. Any later documentation-only commit SHA is recorded in the PR description and the public execution report.

## Objectives and Scope

Objective: provide a small, safe way to describe public datasets and verify local copies without network access or new dependencies.

In scope:
- Versioned structured manifest with dataset id, title, source/provider, mission, version, licence, retrieval timestamp, file paths/sizes/SHA-256 and provenance.
- Typed validation and a small read-only registry service to load, list, get and validate manifests.
- Rejection of path traversal, absolute paths, duplicate ids, secret-like metadata and secret-like values.
- Offline detection of missing files, incorrect sizes and checksum mismatches.
- Deterministic tests and documentation for recording a public dataset by reference.

Out of scope: dataset downloads, Kaggle/Colab access, provider SDKs, submission workflows, credentials, paid services, workflows, approval mechanisms, OpenCode runner changes, PROD, merge and deployment.

## Requirements Addressed

- Structured JSON manifest using existing dependencies only.
- All required manifest fields present with typed, timezone-aware validation.
- Relative, normalised file paths with explicit traversal and absolute-path rejection.
- Duplicate dataset ids rejected on registration, including across a loaded directory.
- Missing files, size mismatches and SHA-256 mismatches detected in one deterministic report.
- Secret-like metadata keys and secret-like string values rejected without disclosure.
- Read-only registry: no download, ingestion, write-back or mutation of manifests/data.
- Offline, deterministic tests and researcher-facing documentation.

## Implementation Details

- `DatasetManifest` and `DatasetFile` are Pydantic models derived from the existing `FoundationModel` (strict extra-field rejection, whitespace stripping and hidden input in errors).
- `schema_version` is now typed `Literal[1] = 1`, with a `mode="before"` validator that rejects booleans, non-integers, negative values and every integer except 1 using the generic message `unsupported manifest schema version; only version 1 is supported`. The rejected value is never echoed because `FoundationModel` hides input in errors.
- `validate_relative_path()` normalises backslashes, rejects absolute/drive/UNC paths, null bytes, `.`/`..` components, duplicate separators and trailing separators.
- `sha256` values are validated as 64 hex characters and normalised to lowercase.
- Secret-like keys are rejected recursively by the existing shared domain helper; secret-like value patterns are checked across every string in the model, including nested metadata.
- `DatasetManifestRegistry` stores manifests in memory by dataset id, loads JSON files in sorted order and exposes `get`, `get_or_raise`, `list`, `verify` and `verify_or_raise`.
- `verify()` resolves each relative path against the supplied root, rejects resolutions outside the root (including symlink escapes), then compares size and SHA-256 using a streaming digest.
- Errors derive from `SafeMessageError`; load and validation errors are generic and do not echo input values or rejected key names.

## Files Changed

- `src/dvbaros/domain/dataset_manifest.py`
- `src/dvbaros/services/dataset_registry.py`
- `tests/unit/test_dataset_manifest.py`
- `tests/integration/test_dataset_registry.py`
- `tests/helpers_dataset.py`
- `documentation/implementation/DATASET_MANIFEST.md`
- `documentation/implementation/pr-reports/PR-36-completion-report.md`

## Architecture and Design Decisions

JSON was selected over YAML to avoid adding a dependency. The registry is intentionally in-memory and read-only: manifests are loaded from local files and never rewritten. The caller supplies the local dataset root; the registry never chooses or creates a download location.

Integrity checking collects all issues in manifest order rather than failing on the first one, which makes reports deterministic and reviewable. Path safety is enforced twice: during typed validation and again after `Path.resolve()` at verification time, so a symlink cannot escape the root.

No database, configuration, workflow, approval mechanism or runner setting was changed. No new runtime dependency was introduced.

## Independent Review Finding and Correction

Review finding: `DatasetManifest.schema_version` was declared as `PositiveInt = 1`, which accepts any positive integer, so a manifest claiming an unsupported future version would load as if it were valid.

Corrective implementation: the field is now `Literal[1] = 1`. A `field_validator(mode="before")` rejects any value other than the integer 1 (explicitly excluding `bool`, since `True == 1` in Python) with a generic, secret-safe message. Because `FoundationModel` sets `hide_input_in_errors=True`, the rejected value is not present in the validation error. `validate_assignment=True` also prevents changing the version after construction. Omitting the field still applies the documented default of 1, so all existing valid version-1 manifests and integrity checks are unchanged.

Schema design decision: only version 1 is supported. Supporting a later version requires a deliberate migration: a typed model or migration function, explicit extension of the supported-version type, backward/forward validation tests, documentation updates and independent review. The registry never guesses or auto-upgrades a version; unsupported manifests fail closed at load time.

## Tests Executed

Local execution on this device (Python 3.13.5, pydantic 2.14.4, pytest 8.4.2, fresh `.venv`):

- Original implementation: targeted tests 35 passed; full suite 200 passed.
- After the review correction, `.venv/bin/python -m pytest tests/unit/test_dataset_manifest.py tests/integration/test_dataset_registry.py`: **52 passed**.
- After the review correction, `.venv/bin/python -m pytest` on this branch: **217 passed**.
- No tests were skipped. Python 3.11 and 3.12 were not run locally on this device; those jobs are executed by GitHub Actions and inspected separately below.

The initial PR-triggered run `50661636965` failed because the completion report was absent. The report-only follow-up triggered run `50661701463`, which was subsequently verified as fully successful on head `e9e812479f9b4ab579e3532bc9e61b1313a00267` (see CI/CD Evidence).

## Test Results

New tests (37 unit, 15 integration on the corrected branch) pass locally:
- Version 1 accepted; versions 0, 2, 3, 99 and -1 rejected; boolean, float, string and null values rejected.
- Missing `schema_version` defaults to 1; assignment of an unsupported value is rejected.
- The rejected version value is absent from the error message.
- JSON loading rejects unsupported versions without registering the manifest; a valid version-1 manifest still loads and verifies with correct local integrity.
- Valid manifest parsing, checksum lowercasing and backslash path normalisation.
- Rejection of absolute, drive, UNC, traversal, non-normalised and null-byte paths.
- Invalid identifiers, versions, timestamps, empty file lists, bad checksums/sizes and duplicate file paths.
- Secret-like keys and value patterns rejected generically.
- Deterministic directory loading, duplicate dataset ids across files, unknown ids.
- Valid verification, missing files, size mismatch, checksum mismatch and symlink escape.
- Read-only verification, generic strict-mode errors and no value disclosure.

## Static Analysis and Quality Checks

CI runs Python compilation, OpenCode workflow YAML validation, a tracked-secrets/local-database guard and pytest on Python 3.11, 3.12 and 3.13. No separate linter or type checker is configured. No workflow or runner file was modified by this PR.

## Security and Secrets Checks

No credentials, tokens, passwords, private keys, environment values or sensitive configuration were added. No dataset content was downloaded or committed. Secret-like keys and common secret-like value patterns are rejected; errors are redacted and generic. Test fixtures use fixed non-secret strings and locally generated bytes only. No tracked `.env`, database file or dataset file was added.

## CI/CD Evidence

Initial PR-triggered run: [50661636965](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50661636965) failed because the completion report had not yet been committed.

Verified follow-up run: [50661701463](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50661701463), status `completed`, conclusion `success`, head SHA `e9e812479f9b4ab579e3532bc9e61b1313a00267`. All four jobs inspected individually and reported `success`: PR completion report, Tests (Python 3.11), Tests (Python 3.12), Tests (Python 3.13). A later evidence-only commit produced run `50661900066`, also fully successful on head `4df3bc3226b5c3bf1afcf22d508b4e456acedad3`.

The review-correction commit creates a new head and a new GitHub Actions run. Its verified result is recorded in the PR description and the public execution report; no CI success is claimed for the correction here until that run is inspected.

## Known Limitations

- The registry is in-memory and must be repopulated from manifest files after a process restart.
- There is no auto-download or ingestion path; the data root is supplied by the caller.
- SHA-256 verification checks local files only; it does not authenticate the original source or prove licence compliance.
- Only JSON manifests are supported; YAML would require a new dependency.
- A detected mismatch is reported but not repaired or quarantined.
- Only manifest version 1 is supported. Any later version requires a deliberate typed migration and independent review before acceptance.

## Outstanding Issues and Blockers

1. Confirm the final GitHub Actions run for the review-correction commit (status is recorded in the PR description and public execution report).
2. Obtain independent re-review of the strict schema-version gate and path-resolution safety.
3. Decide whether a future version should add persistent manifest storage or signed provenance.
4. Obtain explicit Project Director approval before any merge; this PR remains draft.

## Deviations from the Approved Task

No material deviation. The implementation uses JSON rather than offering both JSON and YAML, which is explicitly permitted by the assignment and avoids a new dependency. No unrelated refactoring was performed.

## Handover and Recommended Next Steps

Check the final CI run after this report is pushed. If a job fails, inspect actual logs and correct only evidenced issues. Then independently review path safety, duplicate detection and error redaction. Do not merge without explicit Project Director approval.

## Approval Required

This PR is draft and unmerged. No approval has been requested or granted. No merge, release, deployment, PROD promotion, workflow change, approval-mechanism change, external submission or consequential action has been performed.
