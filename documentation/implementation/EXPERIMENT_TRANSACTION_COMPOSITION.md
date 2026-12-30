# Experiment Transaction Composition

## Purpose
The experiment registry uses a transaction-scoped persistence composition for its persistent write operations. The SQLite adapter binds experiment records, result records, immutable dataset-version reads and audit events to one owned transaction.

## Transaction boundary
`SQLiteExperimentDomainUnitOfWork` yields an `ExperimentDomainTransaction` with:
- experiment repository view (records, lifecycle, result/evidence metadata and archive operations);
- dataset-version repository view (read-only binding validation);
- append-only audit event view.

Each view delegates repository methods with the same adapter-owned connection. Views reject use after the transaction context exits. Audit events are constructed through the injected `AuditService.create_event()` (preserving its configured ID factory and clock) and appended through the transaction-bound view of `AuditService.repository`. Application service methods do not receive or pass raw connection/session objects.

## Service migration
`ExperimentRegistryService` uses the unit of work for:
- experiment creation and dataset-version binding validation;
- descriptive updates and their audit events;
- lifecycle transitions, result upsert and transition audit;
- evidence/result updates and evidence audit;
- archival and archival audit.

Approval authorisation remains a separate, fail-closed service decision before execution start or archival. This slice does not bypass approval checks or combine approval decision persistence with the experiment transaction. Dataset versions remain immutable.

## Validation
Integration contract tests cover shared connection identity across experiment, dataset and audit views, transaction-handle invalidation after exit, and rollback on an exception using real SQLite experiment and audit repositories. Existing experiment governance tests cover approval-gated execution/archive, immutable dataset binding, pre-run evidence rejection and lifecycle integrity. A regression test verifies that experiment audit events use the injected AuditService ID factory and clock.

Final implementation head `e5279ea7c2a1e04159b3899c93a0e20ef7adde9f` passed:
- Push workflow `52631280217`: Python 3.11, 3.12 and 3.13 each passed 326 tests.
- Pull-request workflow `52631285755`: PR completion-report validation passed; Python 3.11, 3.12 and 3.13 each passed 326 tests.

The final documentation-only commits update the execution and PR completion reports. Their resulting branch head must also pass the current PR workflow before the documentation checkpoint is considered complete. CI runs remotely in GitHub Actions; no local workstation test is claimed.

## Technical review notes
Source-level review confirmed transaction ownership, shared connection delegation, view expiry, rollback coverage, audit-provider injection, approval boundaries and immutable dataset-version binding. The audit-provider bypass found during review was corrected and covered by the regression test. This is not an external independent review or submitted GitHub approval.

## Limitations
SQLite remains the only adapter. This does not provide PostgreSQL portability, live experiment execution, external compute provisioning or a new evidence storage system. The approval decision and experiment action remain separate transactions by design; durable idempotency/command correlation is not introduced here. One non-failing Starlette/httpx TestClient deprecation warning appears in each Python CI job.
