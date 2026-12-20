# PR Completion Report

## Executive Summary

Replaced bounded recent-event replay in the AFNB audit bridge with a durable chronological cursor. Audit page reads, notification outbox writes and cursor advancement now share one SQLite transaction, so a crash cannot advance the cursor without preserving the corresponding outbox records.

## Objectives and Scope

- Prevent older audit events from being skipped when the audit stream exceeds one polling batch.
- Persist a stable cursor ordered by audit timestamp and event ID.
- Process events in bounded chronological batches.
- Make outbox insertion and cursor advancement atomic.
- Preserve additive, version-gated SQLite migrations and backwards data compatibility.

## Requirements Addressed

- Additive schema v5 migration creates a dedicated notification bridge cursor table.
- Audit repository supports stable keyset pagination after a timestamp/event-ID pair.
- Cursor repository rejects backwards movement.
- Bridge advances across both handled and intentionally ignored audit records.
- Repeated polling resumes after the last committed event without rescanning the full recent history.
- Rollback preserves both cursor and outbox consistency.

## Implementation Details

Added `NotificationBridgeCursorRepository` and schema v5. `AuditEventRepository.list_after` implements keyset pagination. `AuditNotificationBridge.sync_recent` now opens one database transaction, reads the cursor, fetches the next batch, enqueues mapped terminal task events, and advances the cursor for each examined record. Existing repository nested transactions use savepoints within the outer unit of work.

## Files Changed

- `src/dvbaros/persistence/database.py`
- `src/dvbaros/persistence/notification_bridge_repository.py`
- `src/dvbaros/persistence/repositories.py`
- `src/dvbaros/services/audit_notification_bridge.py`
- `tests/unit/test_audit_notification_bridge.py`
- `tests/unit/test_schema_v2.py`
- `tests/unit/test_ntfy_provider.py`
- `documentation/implementation/pr-reports/PR-25-completion-report.md`

## Architecture and Design Decisions

The cursor is scoped by a stable bridge name, allowing independent consumers to maintain separate progress. The `(occurred_at, event_id)` pair gives deterministic ordering even when timestamps tie. Cursor updates and outbox insertion are part of the same transaction. No external delivery occurs in the bridge.

## Tests Executed

Added coverage for bounded multi-batch processing, cursor replay avoidance, same-timestamp ordering, atomic rollback of cursor and outbox, schema v4-to-v5 migration, and ntfy numeric priority mapping.

## Test Results

An initial GitHub Actions run exposed two defects: cursor timestamps used a different serialisation format from the audit repository, and one v1 migration assertion still expected schema version 4. Both were corrected by using the repository's canonical JSON timestamp and updating the expected migrated version to 5. The corrected run is pending. No passing result is claimed until CI completes.

## Static Analysis and Quality Checks

The repository CI workflow validates the supported Python matrix, compilation and completion report. No separate linter or type checker is claimed.

## Security and Secrets Checks

The cursor contains only audit timestamps and event IDs. It does not store notification bodies, provider topic URLs or credentials. The bridge continues to enqueue only redacted, minimal notification summaries and does not send network requests.

## CI/CD Evidence

Pull request: https://github.com/bc-austine/DVB-AROS-DEV/pull/25

GitHub Actions results are pending. The PR remains a draft and is not merged.

## Known Limitations

The cursor bridge is not yet scheduled by a worker process. It requires a single logical cursor owner per bridge name; concurrent callers are serialised by SQLite's immediate transaction. Provider delivery and handset confirmation remain separate concerns.

## Outstanding Issues and Blockers

A controlled scheduler and lifecycle integration are still needed before notifications are delivered automatically. Live ntfy configuration and handset delivery are deliberately excluded.

## Deviations from the Approved Task

No deviation. The increment hardens audit-to-outbox reliability without enabling delivery or changing Project Director approval controls.

## Handover and Recommended Next Steps

After CI passes, implement a controlled, bounded worker invocation path with explicit opt-in configuration, safe shutdown, stale-claim recovery and no automatic live provider invocation until authorised.

## Approval Required

This is a draft implementation proposal. No merge, release, deployment, PROD change, paid service, credential configuration or live notification delivery is requested or authorised. Project Director approval remains required for consequential actions.
