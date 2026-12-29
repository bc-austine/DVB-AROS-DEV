# Experiment Transaction Composition

## Purpose
The experiment registry now uses a transaction-scoped persistence composition for its persistent write operations. The SQLite adapter binds experiment records, result records, immutable dataset-version reads and audit events to one owned transaction.

## Transaction boundary
`SQLiteExperimentDomainUnitOfWork` yields an `ExperimentDomainTransaction` with:
- experiment repository view (records, lifecycle, result/evidence metadata and archive operations);
- dataset-version repository view (read-only binding validation);
- append-only audit event view.

Each view delegates repository methods with the same adapter-owned connection. Views reject use after the transaction context exits. Audit events are constructed through the injected `AuditService` (preserving its configured repository, ID factory and clock) and appended through the transaction-bound audit view. Application service methods do not receive or pass raw connection/session objects.

## Service migration
`ExperimentRegistryService` now uses the unit of work for:
- experiment creation and dataset-version binding validation;
- descriptive updates and their audit events;
- lifecycle transitions, result upsert and transition audit;
- evidence/result updates and evidence audit;
- archival and archival audit.

Approval authorisation remains a separate, fail-closed service decision before execution start or archival. This slice does not bypass approval checks or combine approval decision persistence with the experiment transaction. Dataset versions remain immutable.

## Validation
Integration contract tests cover shared connection identity across experiment, dataset and audit views, transaction-handle invalidation after exit, and rollback on an exception. Existing experiment governance tests continue to cover approval-gated execution/archive, immutable dataset binding, pre-run evidence rejection and lifecycle integrity. Final-head GitHub Actions passed on commit `dfa232399d6175d6d4ae577a2be1afe796c57554`: push workflow `52629751459` and pull-request workflow `52629738802`; Python 3.11, 3.12 and 3.13 each passed 325 tests. The PR completion-report validator also passed.

## Limitations
SQLite remains the only adapter. This does not provide PostgreSQL portability, live experiment execution, external compute provisioning, or a new evidence storage system. The approval decision and experiment action remain separate transactions by design; durable idempotency/command correlation is not introduced here.
