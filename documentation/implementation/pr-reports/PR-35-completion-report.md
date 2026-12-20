# PR #35 Completion Report — Persistent Experiment Registry and Lifecycle Service

## Executive Summary

This PR implements Issue #32: a minimal SQLite-backed experiment registry and a transactional lifecycle service for the first research mission. It reuses the existing `ExperimentSpecification`, `ExperimentResult` and `ExperimentStatus` domain models and adds a repository, a service, deterministic tests and focused documentation.

The registry supports create, retrieve, list/filter, safe update and delete, lifecycle transitions (`planned`, `running`, `completed`, `failed`, `cancelled`), run-window timestamps and non-secret evidence metadata. Validation failures and invalid transitions roll back all writes in the operation. No provider, Kaggle, Colab, network, paid service, credential, deployment or PROD path is involved.

An independent review found that the public `update()` path allowed callers to replace `status` and lifecycle timestamps without calling `validate_transition()`, bypassing the forward-only state machine. This correction restricts `update()` to descriptive fields only and adds defence-in-depth validation at the repository boundary. The defect is closed by design: no public update path can write a lifecycle column, and `transition()` remains the only status-changing operation.

**Final correction commit SHA:** `c2f40a6a20e3848c6074865bd720b6dd6f6a74f2`. Any later documentation-only commit SHA is recorded in the PR description and the public execution report.

## Objectives and Scope

Objective: provide persistent experiment traceability with validated lifecycle transitions for the first research mission.

In scope:
- SQLite-backed experiment repository with create, get, list/filter, update and delete.
- Small service for valid forward lifecycle transitions with timestamps and validation.
- Result and evidence metadata persistence using existing domain models.
- Unit/integration tests for CRUD, filters, duplicates/missing records, status transitions, transaction rollback, reopen persistence, and malformed/secret-like metadata.
- Concise API and limitations documentation.

Out of scope: live model/provider calls, Kaggle/Colab, network downloads, paid services, credentials, PROD access, workflows, approval mechanisms, OpenCode runner changes, and merge/approval/deployment actions.

## Requirements Addressed

- SQLite-backed persistent experiment storage with additive, non-destructive schema creation.
- Create, retrieve, list and filter by status, dataset reference, dataset version and environment id.
- Safe updates through parameterised SQL and one explicit unit-of-work transaction.
- Five lifecycle states with an explicit forward-only transition table.
- Creation, update, start/end timestamps and evidence metadata persistence.
- Input and lifecycle validation, including secret-like metadata rejection.
- Transaction safety and rollback on validation or write failure.
- Persistence verified across a simulated service restart with a temporary file database.

## Implementation Details

- `ExperimentRecord` composes an `ExperimentSpecification` with `updated_at`, `started_at`, `ended_at` and non-secret `evidence_metadata`.
- `ALLOWED_EXPERIMENT_TRANSITIONS` permits `planned→running`, `planned→cancelled`, `running→completed`, `running→failed` and `running→cancelled`; terminal states are absorbing.
- `ExperimentRepository.ensure_schema()` executes idempotent `CREATE TABLE IF NOT EXISTS` statements for `experiment_records` and `experiment_results` in one transaction after `Database.initialize()`.
- All reads and writes use bound SQL parameters. `add()` maps integrity errors to `DuplicateRecordError`; missing records raise `RecordNotFoundError`.
- `ExperimentRegistryService.transition()` performs status update, evidence-metadata update and result upsert inside a single `BEGIN IMMEDIATE` transaction.
- `record_evidence()` updates the result and record metadata atomically.
- Secret-like JSON keys are rejected recursively by the existing domain helper; exception messages use `SafeMessageError` redaction.

Correction to the reviewed finding:

- `ExperimentRecord.validate_lifecycle_timestamps()` now enforces status/window consistency (`planned` has no run timestamps, `running` requires `started_at`, terminal states require a complete window) in addition to timestamp ordering.
- `ImmutableExperimentFieldError` was added to `src/dvbaros/persistence/errors.py` with a generic, redacted message.
- `ExperimentRepository.update()` now compares normalised persisted and proposed values for `id`, `created_at`, `status`, `updated_at`, `started_at`, `ended_at` and `evidence_metadata` inside one transaction, and its SQL `SET` clause uses a descriptive-field allowlist only.
- `ExperimentRepository.update_status()` re-validates the forward transition with `validate_transition()` and validates the resulting record before writing, so direct repository use cannot bypass the service.
- `ExperimentRegistryService.update()` is documented as a details-only API and delegates to the restricted repository method.

## Files Changed

- `src/dvbaros/domain/experiment.py`
- `src/dvbaros/persistence/errors.py`
- `src/dvbaros/persistence/experiment_repository.py`
- `src/dvbaros/services/experiment_registry.py`
- `tests/unit/test_experiment_registry.py`
- `tests/integration/test_experiment_registry.py`
- `tests/helpers_experiment.py`
- `documentation/implementation/EXPERIMENT_REGISTRY.md`
- `documentation/implementation/pr-reports/PR-35-completion-report.md`

## Architecture and Design Decisions

The core schema version remains 3. Adding v4 to the central versioned migration would have changed the existing version marker and broken the existing schema tests, which are outside this assignment's scope. Instead, the two new tables are added additively with `CREATE TABLE IF NOT EXISTS`; existing databases retain their data and version marker, and no destructive migration is performed.

The existing domain models are reused unchanged. Lifecycle timestamps live on the persisted record, while detailed metrics, evidence locations and verification state live in `ExperimentResult`. A cancellation from `planned` records the cancellation instant as both start and end bounds so the record and its result remain internally consistent.

No new runtime dependency was introduced. Configuration, logging, approval mechanisms, workflows and the OpenCode runner were not changed.

## Independent Review Finding and Correction

Review finding: `ExperimentRegistryService.update()` delegated directly to `ExperimentRepository.update(record)`, which replaced the full specification including `status` and lifecycle timestamps without calling `validate_transition()`. A caller could move a planned experiment directly to `completed`/`failed`, or move a terminal experiment backwards, through the public service API.

Corrective implementation: the general update path was restricted rather than removed, preserving the original "safe updates" requirement while closing the bypass. Immutable identity (`id`), creation metadata (`created_at`) and all lifecycle state (`status`, `updated_at`, `started_at`, `ended_at`, `evidence_metadata`) are now rejected on this path. The repository compares normalised persisted values inside the same transaction as the write, and the generated SQL never lists a protected column in its `SET` clause. Lifecycle changes are only possible through `transition()`, which validates the forward transition, assigns a consistent window and writes the result atomically. `update_status()` also independently re-validates the transition and the resulting window.

API design decision: `update()` remains available for descriptive fields (objective, code commit, dataset reference/version/hash, dependency reference, environment, seed, configuration and metadata). This keeps the public interface stable for legitimate edits while making lifecycle mutation structurally impossible through it. Rejected updates raise `ImmutableExperimentFieldError` and leave the database unchanged.

## Tests Executed

Local execution on this device (Python 3.13.5, pydantic 2.14.4, pytest 8.4.2, fresh `.venv`):

- `.venv/bin/python -m pytest` before changes: baseline 165 passed.
- Original implementation: targeted tests 17 passed; full suite 182 passed.
- After the review correction, `.venv/bin/python -m pytest tests/unit/test_experiment_registry.py tests/integration/test_experiment_registry.py`: **29 passed**.
- After the review correction, `.venv/bin/python -m pytest` on this branch: **194 passed**.
- No tests were skipped. Python 3.11 and 3.12 were not run locally on this device; those jobs are executed by GitHub Actions and inspected separately below.

GitHub Actions PR-triggered run `50661186884` was inspected: Python 3.12 and 3.13 test jobs passed; Python 3.11 was pending at inspection time; the completion-report check failed because this report had not yet been committed. The report-only follow-up commit triggered run `50661302115`, which was subsequently verified as fully successful on head `af9a7d75590140eaef19658158a1bb0f64264e49` (see CI/CD Evidence).

## Test Results

New tests (7 unit, 22 integration on the corrected branch) pass locally:
- Allowed and rejected lifecycle transitions, including terminal states.
- Timestamp ordering and generic transition-error messages.
- CRUD, duplicate/missing record errors, list filters, limit/offset.
- Transition persistence of status, timestamps, result metrics and evidence locations.
- Cancellation from planned state.
- Invalid-transition and failed-result-validation rollback.
- Repository transaction rollback.
- Malformed and secret-like metadata rejection without value disclosure.
- Evidence recording and metadata merge.
- Persistence across service restart; core schema version still 3.
- Delete removes both record and result.

Regression tests added for the review finding:
- Status/window consistency rejects planned-with-timestamps, running-without-start and terminal-without-complete-window records.
- `update()` attempts for `planned → completed` and `planned → failed` are rejected.
- `update()` attempts for `running → planned`, `completed → running`, `failed → planned` and `cancelled → running` are rejected.
- Immutable `id` and `created_at` cannot be overwritten; a renamed id is not created.
- A forged update combining a status change with descriptive changes leaves every persisted field and the result record unchanged.
- Direct repository `update()` and `update_status()` bypass attempts are rejected, including an invalid resulting window.
- A valid descriptive update changes only descriptive fields and preserves identity, creation metadata and lifecycle state.
- Valid `planned → running → completed` transitions still work after a rejected forged update.

## Static Analysis and Quality Checks

CI runs `python -m compileall -q src tests scripts`, OpenCode workflow YAML validation, a tracked-secrets/local-database guard, and pytest on Python 3.11, 3.12 and 3.13. No separate linter or type checker is configured. No workflow or runner file was modified by this PR.

## Security and Secrets Checks

No credentials, tokens, passwords, private keys, environment values or sensitive configuration were added. Secret-like keys in configuration, metadata, metrics and evidence metadata are rejected generically without echoing key names or values. Exception messages are redacted via `SafeMessageError`. Tests use fixed non-secret strings only. No tracked `.env`, database file or dataset content was added.

## CI/CD Evidence

Initial GitHub Actions run for PR #35: [50661186884](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50661186884). At inspection: Python 3.12 and 3.13 passed, Python 3.11 pending, completion-report check failed because the report was absent.

Verified follow-up run: [50661302115](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50661302115), status `completed`, conclusion `success`, head SHA `af9a7d75590140eaef19658158a1bb0f64264e49`. All four jobs inspected individually and reported `success`: PR completion report, Tests (Python 3.11), Tests (Python 3.12), Tests (Python 3.13). A later evidence-only commit produced run `50661801650`, also fully successful on head `6099f69f196637496dc5db6689613016cffe61c3`.

The review-correction commit creates a new head and a new GitHub Actions run. Its verified result is recorded in the PR description and the public execution report; no CI success is claimed for the correction here until that run is inspected.

## Known Limitations

- Local SQLite only; no multi-writer coordination beyond `BEGIN IMMEDIATE` and the configured busy timeout.
- Raw evidence output, credentials and dataset contents are never stored; only references, digests and non-secret metadata.
- No retention policy or approval gate is defined for `delete()` or for starting a local experiment.
- The additive schema is created by this service rather than by a core schema-version bump; other services must call `ExperimentRepository.ensure_schema()` before using these tables.
- `update()` intentionally cannot change identity, creation metadata or lifecycle state; callers must use `transition()` for status changes. This is a deliberate API restriction, not a defect.
- Lifecycle transitions are validated in application code; there is no separate approval gate for starting a local experiment.

## Outstanding Issues and Blockers

1. Confirm the final GitHub Actions run for the review-correction commit (status is recorded in the PR description and public execution report).
2. Obtain independent re-review of the restricted update API and the repository-level validation.
3. Decide whether a future core schema-version bump should absorb these tables.
4. Obtain explicit Project Director approval before any merge; this PR remains draft.

## Deviations from the Approved Task

No material deviation. The only design choice worth noting is the additive, non-version-bumped schema creation, documented above, which preserves existing database version semantics and tests. No unrelated refactoring was performed.

## Handover and Recommended Next Steps

Re-check the final CI run after this report is pushed. If any job fails, inspect the actual logs and correct only evidenced issues. Then review the transition table and rollback coverage independently. Do not merge without explicit Project Director approval.

## Approval Required

This PR is draft and unmerged. No approval has been requested or granted. No merge, release, deployment, PROD promotion, workflow change, approval-mechanism change, external submission or consequential action has been performed.
