# PR #10 Completion Report — Migration and Checkpoint Recovery Integrity

## Executive Summary

This increment strengthens persistence and recovery guarantees in the DVB-AROS local MVP.

Checkpoint creation previously wrote the checkpoint, handover package and two audit events through separate repository transactions. A failure part-way through could leave a partial continuity record. These writes now share one SQLite transaction. Checkpoint restoration likewise updates status and records its audit event atomically.

The change adds regression coverage for version 2 to version 3 migration rollback, unversioned database protection, schema initialisation idempotency, and atomic CRCE import conflict handling.

## Scope

### Implemented
- Expose a repository unit-of-work transaction for coordinated persistence operations.
- Allow `AuditService.append` and `AuditService.record` to participate in a caller-owned SQLite transaction.
- Make checkpoint creation, handover creation and both associated audit events atomic.
- Make checkpoint status restoration and its audit event atomic.
- Test rollback of checkpoint save when an audit write fails.
- Test rollback of restore status when its audit write fails.
- Test version 2 to version 3 migration rollback, including schema version and existing handover preservation.
- Test that unversioned databases are rejected without DDL or data loss.
- Test schema initialisation idempotency.
- Test CRCE import conflict handling to prove checkpoint and handover inserts roll back.

### Not in scope
Live AI/provider execution, remote compute, GitHub publisher or OpenCode runner changes, real authentication, PROD, release, deployment, merge, paid services or new runtime dependencies.

## Files Changed
- `src/dvbaros/persistence/repositories.py` — repository transaction entry point.
- `src/dvbaros/services/audit_service.py` — optional caller-owned transaction connection.
- `src/dvbaros/services/checkpoint.py` — atomic save and restore.
- `tests/unit/test_checkpoint.py` — save and restore rollback tests.
- `tests/unit/test_schema_v2.py` — migration rollback, unversioned database and idempotency tests.
- `tests/unit/test_checkpoint_snapshot.py` — CRCE import conflict rollback test.

## Design and Behaviour

### Checkpoint save
The checkpoint, handover package and both audit events now use one transaction. If any write raises, all writes are rolled back.

### Checkpoint restore
The service reads the exact checkpoint, verifies existence, restorable status and exact code-commit match, then updates status and writes `CHECKPOINT_RESTORED` in one transaction. An audit failure cannot leave an unaudited restored status.

The actor ID remains an identity label at this local MVP boundary, not real authentication or Project Director identity proof.

### Migration safety
The schema remains version 3. No new schema version or production migration is introduced. Tests simulate a v2→v3 DDL failure and assert that the version marker, columns and existing handover data remain unchanged. An unversioned database containing tables is rejected without DDL. Repeated initialisation of the current schema is safe.

### CRCE import
The import path already used one transaction. A new conflict test verifies that an audit event ID collision with different data rejects the import and rolls back the attempted checkpoint and handover inserts.

## Verification

GitHub Actions run [50555517031](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50555517031) was triggered on the implementation branch. At report creation, the Python 3.11, 3.12 and 3.13 jobs were still running. Final results will be recorded after completion. No local test execution is claimed.

## Acceptance Criteria

- [x] Checkpoint and handover records are saved in one transaction.
- [x] Both checkpoint-save audit events share that transaction.
- [x] Restore status and restore audit event share one transaction.
- [x] CRCE import conflict cannot leave partial checkpoint/handover inserts.
- [x] Version 2 migration failure leaves schema version and columns unchanged.
- [x] Unversioned databases with existing tables receive no DDL.
- [x] Current schema initialisation is repeatable.
- [ ] Full CI passes on Python 3.11, 3.12 and 3.13 on the final PR head.
- [ ] Independent technical review completed.
- [ ] Project Director merge approval granted.

## Risks and Limitations

- The repository unit-of-work assumes the checkpoint, handover and audit services use the same `Database` instance. Current MVP wiring and CRCE restore construction satisfy this assumption.
- SQLite transaction guarantees apply to the database file only. They do not make external artefact storage or remote GitHub publication atomic with SQLite.
- Checkpoint locations and code-commit references are persisted metadata; this increment does not fetch or verify remote artefact contents.
- Test-only approval fixtures remain test-only and do not constitute real Project Director authentication.

## Governance

- Target: `feat/phases-2-8-mvp-integration`.
- Source: `feature/migration-recovery-acceptance`.
- This PR is draft and unmerged.
- No PR was approved or merged.
- PR #7 was not modified.
- PROD was not accessed or modified.
- No paid service, infrastructure or quota was used.

## Handover

After final CI completes, inspect any failures and correct only evidenced issues. Then independently review transaction ownership and rollback behaviour, followed by the wider MVP acceptance run. Do not merge without explicit Project Director approval.
