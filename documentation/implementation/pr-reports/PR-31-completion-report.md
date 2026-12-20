# PR Completion Report

## Executive Summary

Implemented the read-only Operations Plane discovery path for durable AFNB execution events. The OpenCode publisher now appends each validated event envelope to one central DEV index branch. The Operations Plane can fetch that single index, validate its contents and import snapshots through the explicit notification runtime.

## Objectives and Scope

- Discover runner-generated AFNB events without scanning every execution branch.
- Keep GitHub access read-only in the Operations Plane.
- Restrict discovery to the authorised DEV repository.
- Preserve idempotent import and explicit provider delivery.
- Bound API calls, index growth and request timeouts.

## Requirements Addressed

- A dedicated `aros/notification-events` branch stores `.aros/notifications/index.json`.
- Each index entry includes the complete event snapshot, source execution branch, exact source commit and event-file path.
- The publisher writes the event file to the checkpoint branch before appending the index entry.
- The index is append-only, validates source metadata and rejects conflicting reuse of an event ID.
- The index is capped at 500 events and fails closed rather than dropping old events.
- The OpenCode workflow's existing repository-wide concurrency group serialises publisher writes.
- The read-only reader fetches one index file and validates all event envelopes.
- The reader is hard-restricted to `bc-austine/DVB-AROS-DEV`; attempts to select PROD are rejected.
- Missing index is treated as an empty source. HTTP 403/429 and other API failures are surfaced without automatic retry or credential rotation.
- `run_notification_cycle_from_source` imports discovered events into the SQLite outbox before audit synchronisation and optional provider delivery.
- Snapshot batches are fully validated before writes and imported in one SQLite transaction; malformed items or conflicting duplicate IDs roll back the entire batch.

## Implementation Details

Added `NotificationEventIndexService` to validate and append event snapshots. The OpenCode publisher switches to the dedicated index branch after committing the execution event file, loads or creates the index, appends the event idempotently and pushes the index commit. The existing workflow concurrency group provides a single writer for this branch.

Added `GitHubCheckpointEventReader`, using the Python standard library and an injectable transport. It fetches the Contents API file on the fixed index branch, decodes base64 content, validates the index and returns event snapshots. It verifies repository metadata before treating a missing index as empty, accepts an optional caller-supplied token, never persists it, uses bounded timeouts and does not retry rate-limit responses.

Added `run_notification_cycle_from_source` so the runtime can read snapshots from any compatible read-only source and pass them through the existing idempotent import path. Batch import validates every snapshot before opening one outbox transaction, preventing partial imports when a later item is invalid. No provider is instantiated implicitly.

## Files Changed

- `src/dvbaros/services/notification_event_index.py`
- `src/dvbaros/services/github_checkpoint_event_reader.py`
- `src/dvbaros/services/notification_runtime.py`
- `src/dvbaros/services/notification_event_snapshot.py`
- `src/dvbaros/persistence/notification_repository.py`
- `scripts/runner/publish_execution.py`
- `tests/unit/test_notification_event_index.py`
- `tests/unit/test_github_checkpoint_event_reader.py`
- `tests/unit/test_notification_event_snapshot.py`
- `tests/unit/test_notification_runtime.py`
- `documentation/architecture/AFNB_NOTIFICATION_BRIDGE.md`
- `documentation/implementation/pr-reports/PR-31-completion-report.md`

## Architecture and Design Decisions

The checkpoint branch remains the immutable source of the event file. The dedicated index branch is a small discovery catalogue containing validated event envelopes and source references. This avoids a branch-by-branch tree scan and reduces discovery to one GitHub Contents API request. SQLite remains the operational outbox after import.

The index writer is the existing isolated publisher job, not OpenCode. The reader is read-only and does not receive repository write permissions. The event index is data only; it does not carry approval authority.

## Tests Executed

Added deterministic offline tests for index append, idempotency, conflicting payload rejection, source metadata validation, central index reading, base64-wrapped content, missing index, inaccessible repository, invalid index, DEV-only repository restriction, bounded settings, rate-limit propagation, runtime import from a snapshot source and atomic batch rollback.

## Test Results

GitHub Actions validation passed on Python 3.11, 3.12 and 3.13. Python compilation, OpenCode workflow YAML validation, tracked-secret/local-database checks and PR completion-report validation all passed on the latest PR run 50655032023, including the atomic snapshot batch import and repository-access preflight changes.

## Static Analysis and Quality Checks

The existing CI workflow compiles Python sources, validates the OpenCode workflow YAML, checks tracked secrets/local databases and runs the deterministic test suite on Python 3.11, 3.12 and 3.13.

## Security and Secrets Checks

The reader is restricted to the DEV repository and performs GET requests only. The optional token is held in memory for request headers and is not logged, persisted or included in exception messages. No credentials are embedded in index entries. The publisher writes only validated event envelopes and source references. No live API call is part of CI.

## CI/CD Evidence

Pull request: https://github.com/bc-austine/DVB-AROS-DEV/pull/31

Latest PR validation run: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50655032023

All four jobs passed.

## Known Limitations

The central index has a 500-event MVP capacity. It fails closed when full; archival or partitioning must be implemented before that limit is reached. The GitHub API reader has no automatic retry, token rotation or quota bypass. The runtime is explicitly invoked and does not create a scheduler. No live GitHub API, notification provider or Android handset test is claimed.

## Outstanding Issues and Blockers

A no-cost, operator-controlled invocation schedule and archival strategy for the central index remain future work. The runtime still requires an explicitly supplied provider before delivery. Provider acceptance is not evidence of handset receipt.

## Deviations from the Approved Task

No deviation. This increment adds the missing discovery and import bridge while preserving zero-budget, read-only Operations Plane access and explicit delivery authority.

## Handover and Recommended Next Steps

After CI passes, implement index archival before capacity is reached and add controlled integration tests for the publisher's central-index branch update. Keep the reader read-only and require explicit configuration for any notification provider.

## Approval Required

This is a draft implementation proposal. No merge, release, deployment, PROD change, paid service, credential configuration, scheduler activation or live notification delivery is requested or authorised. Project Director approval remains required for consequential actions.
