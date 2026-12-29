# Dataset Transaction Composition

## Purpose
Extend the accepted transaction-scoped persistence boundary to the persistent dataset catalogue and the research associations that bind immutable dataset versions to projects and questions.

## Implemented
- Added `DatasetDomainTransaction` and `SQLiteDatasetDomainUnitOfWork`.
- Bound dataset record, immutable dataset version, project/dataset link, question/dataset link and audit repository capabilities to one SQLite-owned transaction.
- Bound views reject calls after transaction exit.
- Dataset version updates remain rejected by the underlying repository; new versions must be registered.
- Added tests for shared transaction connection, escaped-view invalidation and immutable-version enforcement.
- Exported the transaction types from the persistence package.

## Boundaries
This slice establishes transaction composition but does not yet migrate a persistent dataset registration/link application service to it. The existing manifest-loading utility is a separate in-memory/offline facility and is not represented as the persistent dataset catalogue. No schema migration or manifest digest algorithm change is included.

## Limitations
SQLite remains the only adapter. The composition is not a PostgreSQL implementation. Existing dataset service wiring and any remaining raw-connection call paths require a follow-on migration and integration review. No per-file integrity history, external data acquisition or compute provisioning is added.

## Next Steps
1. Locate and migrate the persistent dataset registration and project/question association application-service entry points to this transaction.
2. Prove dataset record/version/link plus audit atomicity with repository-backed integration tests.
3. Add service-level tests for version numbering, manifest validation, provenance and immutable version semantics.
4. Continue with experiment transaction composition after dataset service migration.
