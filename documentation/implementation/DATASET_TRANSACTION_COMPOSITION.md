# Dataset Transaction Composition

## Purpose
Extend the accepted transaction-scoped persistence boundary to the persistent dataset catalogue and the research associations that bind immutable dataset versions to projects and questions.

## Implemented
- Added `DatasetDomainTransaction` and `SQLiteDatasetDomainUnitOfWork`.
- Bound dataset record, immutable dataset version, project/dataset link, question/dataset link and audit repository capabilities to one SQLite-owned transaction.
- Bound views reject calls after transaction exit.
- Dataset version updates remain rejected by the underlying repository; new versions must be registered.
- Added tests for shared transaction connection, escaped-view invalidation and immutable-version enforcement.
- Migrated DatasetRegistryService dataset creation, version registration, manifest registration, project/question linking and integrity-check audit writes to the transaction-scoped unit of work.
- Project/question existence checks now run inside the same transaction as association insertion and audit append.
- Manifest registration now commits the new dataset record, immutable version and both audit events atomically.
- Exported the transaction types from the persistence package.

## Boundaries
The persistent DatasetRegistryService now uses this transaction composition for catalogue creation, version registration, manifest registration, project/question associations and integrity-check audit writes. The separate DatasetManifestRegistry remains an in-memory, read-only file-verification helper. No schema migration or manifest digest algorithm change is included.

## Limitations
SQLite remains the only adapter. The composition is not a PostgreSQL implementation. Existing dataset service wiring and any remaining raw-connection call paths require a follow-on migration and integration review. No per-file integrity history, external data acquisition or compute provisioning is added.

## Next Steps
1. Validate the final-head CI matrix and review any failures.
2. Expand repository-backed atomicity coverage to association writes and audit failure paths.
3. Review version numbering, manifest validation, provenance and immutable version semantics.
4. Continue with experiment transaction composition after independent review.
