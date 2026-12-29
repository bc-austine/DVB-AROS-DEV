# Persistence Portability Implementation — Phase 1

- Architecture decision: DVB-AROS-ADR-PERSISTENCE-001 (approved direction)
- Implementation ID: DVB-AROS-PERSISTENCE-PORTS-001
- Status: Initial unit-of-work contract implemented; SQLite remains the only adapter.

## Purpose

Begin moving application services away from the concrete SQLite database manager without changing current persistence behaviour, schema version 4, or runtime dependencies.

## Implemented

- Added src/dvbaros/persistence/contracts.py with structural UnitOfWork, PersistenceSession, PersistenceCursor and PersistenceRow protocols.
- Added src/dvbaros/persistence/ports.py with the ResearchProjectRepositoryPort capability contract.
- Aligned the SQLite research-project repository's transaction parameter annotations with the PersistenceSession contract.
- Updated ResearchProjectService and research child services to depend on ResearchProjectRepositoryPort rather than the concrete ResearchProjectRepository.
- The UnitOfWork contract describes atomic transaction ownership and session lifetime.
- The session contract is deliberately narrow. Application services must not issue SQL directly; SQL remains the responsibility of repository adapters.
- Exported the contracts from dvbaros.persistence.
- Updated ResearchProjectService, the research child application services and TaskOrchestrator to depend on UnitOfWork rather than importing the concrete Database type.
- Added contract tests proving that the existing SQLite Database structurally satisfies the unit-of-work/session protocols, the SQLite project repository satisfies the project repository port, and rollback semantics remain intact.

## Current boundary and limitations

This is the first implementation slice, not completion of PostgreSQL portability.

- Existing repository implementations remain SQLite-specific: they contain SQLite SQL, row conversion and integrity-error mapping.
- Some service composition roots and services that construct concrete repositories remain SQLite-wired.
- No PostgreSQL adapter, SQLAlchemy abstraction, driver, migration history or server has been introduced.
- The UnitOfWork protocol currently describes the transaction/session shape; a future adapter must satisfy the same contract and repository capability contracts.
- The existing SQLite connection lifecycle remains unchanged. This slice does not claim to solve FastAPI event-loop blocking or multi-thread connection ownership.
- No schema changes or data migration.

## Next implementation phases

1. Extend typed repository capability protocols to task, approval, audit, research child entities, datasets, experiments, workforce and continuity.
2. Move concrete SQLite repository classes behind an explicitly named SQLite adapter package while preserving import compatibility during migration.
3. Introduce a unit-of-work implementation that owns transaction-scoped repositories, eliminating raw connection parameters from application services.
4. Define SQLite transaction/session concurrency and API request lifecycle; add concurrency tests and remove the temporary event-loop workaround only when the replacement is proven.
5. Add backend-neutral contract tests and an explicit PostgreSQL compatibility matrix. PostgreSQL adapter work remains a separate, gated phase.

## Acceptance position

Phase 1 acceptance is limited to a structural unit-of-work contract, selected service dependency inversion and regression tests. The architecture is not yet PostgreSQL-ready for deployment; the remaining repository and connection lifecycle work must be completed first.
