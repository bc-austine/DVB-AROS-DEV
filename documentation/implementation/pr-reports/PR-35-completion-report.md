# PR #35 Completion Report — Persistent Experiment Registry and Lifecycle Service

## Executive Summary

This PR implements Issue #32: a minimal SQLite-backed experiment registry and a transactional lifecycle service for the first research mission. It reuses the existing `ExperimentSpecification`, `ExperimentResult` and `ExperimentStatus` domain models and adds a repository, a service, deterministic tests and focused documentation.

The registry supports create, retrieve, list/filter, safe update and delete, lifecycle transitions (`planned`, `running`, `completed`, `failed`, `cancelled`), run-window timestamps and non-secret evidence metadata. Validation failures and invalid transitions roll back all writes in the operation. No provider, Kaggle, Colab, network, paid service, credential, deployment or PROD path is involved.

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

## Files Changed

- `src/dvbaros/domain/experiment.py`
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

## Tests Executed

Local execution on this device (Python 3.13.5, pydantic 2.14.4, pytest 8.4.2, fresh `.venv`):

- `.venv/bin/python -m pytest` before changes: baseline 165 passed.
- `.venv/bin/python -m pytest tests/unit/test_experiment_registry.py tests/integration/test_experiment_registry.py`: 17 passed.
- `.venv/bin/python -m pytest` after changes: 182 passed.

GitHub Actions PR-triggered run `50661186884` was inspected: Python 3.12 and 3.13 test jobs passed; Python 3.11 was pending at inspection time; the completion-report check failed because this report had not yet been committed. The report-only follow-up commit triggered run `50661302115`, which was subsequently verified as fully successful on head `af9a7d75590140eaef19658158a1bb0f64264e49` (see CI/CD Evidence).

## Test Results

New tests (6 unit, 11 integration) pass locally:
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

## Static Analysis and Quality Checks

CI runs `python -m compileall -q src tests scripts`, OpenCode workflow YAML validation, a tracked-secrets/local-database guard, and pytest on Python 3.11, 3.12 and 3.13. No separate linter or type checker is configured. No workflow or runner file was modified by this PR.

## Security and Secrets Checks

No credentials, tokens, passwords, private keys, environment values or sensitive configuration were added. Secret-like keys in configuration, metadata, metrics and evidence metadata are rejected generically without echoing key names or values. Exception messages are redacted via `SafeMessageError`. Tests use fixed non-secret strings only. No tracked `.env`, database file or dataset content was added.

## CI/CD Evidence

Initial GitHub Actions run for PR #35: [50661186884](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50661186884). At inspection: Python 3.12 and 3.13 passed, Python 3.11 pending, completion-report check failed because the report was absent.

Verified follow-up run: [50661302115](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50661302115), status `completed`, conclusion `success`, head SHA `af9a7d75590140eaef19658158a1bb0f64264e49`. All four jobs inspected individually and reported `success`: PR completion report, Tests (Python 3.11), Tests (Python 3.12), Tests (Python 3.13). This CI evidence commit creates a new head and may trigger a further run; final status for that run is recorded in the PR description and the public execution report rather than claimed here.

## Known Limitations

- Local SQLite only; no multi-writer coordination beyond `BEGIN IMMEDIATE` and the configured busy timeout.
- Raw evidence output, credentials and dataset contents are never stored; only references, digests and non-secret metadata.
- No retention policy or approval gate is defined for `delete()` or for starting a local experiment.
- The additive schema is created by this service rather than by a core schema-version bump; other services must call `ExperimentRepository.ensure_schema()` before using these tables.

## Outstanding Issues and Blockers

1. Confirm the final GitHub Actions re-run triggered by this evidence-only commit (status is recorded in the PR description and public execution report).
2. Obtain independent technical review of the additive schema approach and transaction boundaries.
3. Decide whether a future core schema-version bump should absorb these tables.
4. Obtain explicit Project Director approval before any merge; this PR remains draft.

## Deviations from the Approved Task

No material deviation. The only design choice worth noting is the additive, non-version-bumped schema creation, documented above, which preserves existing database version semantics and tests. No unrelated refactoring was performed.

## Handover and Recommended Next Steps

Re-check the final CI run after this report is pushed. If any job fails, inspect the actual logs and correct only evidenced issues. Then review the transition table and rollback coverage independently. Do not merge without explicit Project Director approval.

## Approval Required

This PR is draft and unmerged. No approval has been requested or granted. No merge, release, deployment, PROD promotion, workflow change, approval-mechanism change, external submission or consequential action has been performed.
