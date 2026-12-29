# Persistence Portability Implementation — Phase 1

- Architecture decision: DVB-AROS-ADR-PERSISTENCE-001 (approved direction)
- Implementation ID: DVB-AROS-PERSISTENCE-PORTS-001
- Status: Initial unit-of-work contract and core task/governance repository capability ports implemented; SQLite remains the only adapter.

## Purpose

Begin moving application services away from the concrete SQLite database manager without changing current persistence behaviour, schema version 4, or runtime dependencies.

## Implemented

- Added src/dvbaros/persistence/contracts.py with structural UnitOfWork, PersistenceSession, PersistenceCursor and PersistenceRow protocols.
- Added src/dvbaros/persistence/ports.py with typed capability contracts for research projects, tasks, approval requests, approval decisions, audit events, task dependencies and verification evidence.
- Aligned the SQLite research-project repository's transaction parameter annotations with the PersistenceSession contract.
- Updated ResearchProjectService and research child services to depend on ResearchProjectRepositoryPort rather than the concrete ResearchProjectRepository.
- The UnitOfWork contract describes atomic transaction ownership and session lifetime.
- The session contract is deliberately narrow. Application services must not issue SQL directly; SQL remains the responsibility of repository adapters.
- Exported the contracts from dvbaros.persistence.
- Updated ResearchProjectService, the research child application services and TaskOrchestrator to depend on UnitOfWork rather than importing the concrete Database type.
- Added contract tests proving that the existing SQLite Database structurally satisfies the unit-of-work/session protocols, the SQLite research-project repository satisfies its port, all six core task/governance/evidence repositories satisfy their capability ports, and rollback semantics remain intact.
- Updated TaskOrchestrator, TaskDependencyService, ApprovalService and AuditService to type injected repository dependencies against capability ports rather than concrete repository classes.

## Phase 2A — Core task and governance capability ports

The follow-on slice defines runtime-checkable structural ports for TaskRepository, ApprovalRequestRepository, ApprovalDecisionRepository, AuditEventRepository, TaskDependencyRepository and EvidenceRepository. The SQLite implementations satisfy these protocols without changing their SQL or persistence behaviour. TaskOrchestrator and TaskDependencyService now accept task/dependency/evidence ports; ApprovalService and AuditService accept approval/audit ports for injected repositories. Existing SQLite-backed default construction remains for compatibility and is still a composition concern to remove in a later slice.

## Current boundary and limitations

This is the first implementation slice, not completion of PostgreSQL portability.

- Existing repository implementations remain SQLite-specific: they contain SQLite SQL, row conversion and integrity-error mapping.
- Some service composition roots and services that construct concrete repositories remain SQLite-wired, including default repository construction in ApprovalService and AuditService.
- Repository methods still accept connection parameters, and concrete implementations still use sqlite3-specific connection, SQL, row and exception types. The protocols describe capability shape; they do not yet provide backend-neutral transaction-bound repository instances.
- No PostgreSQL adapter, SQLAlchemy abstraction, driver, migration history or server has been introduced.
- The UnitOfWork protocol currently describes the transaction/session shape; a future adapter must satisfy the same contract and repository capability contracts.
- The existing SQLite connection lifecycle remains unchanged. This slice does not claim to solve FastAPI event-loop blocking or multi-thread connection ownership.
- No schema changes or data migration.

## Next implementation phases

1. Extend typed repository capability protocols to research child entities, datasets, experiments, workforce and continuity.
2. Move concrete SQLite repository classes behind an explicitly named SQLite adapter package while preserving import compatibility during migration.
3. Introduce a unit-of-work implementation that owns transaction-scoped repositories, eliminating raw connection parameters from application services.
4. Define SQLite transaction/session concurrency and API request lifecycle; add concurrency tests and remove the temporary event-loop workaround only when the replacement is proven.
5. Add backend-neutral contract tests and an explicit PostgreSQL compatibility matrix. PostgreSQL adapter work remains a separate, gated phase.

## Acceptance position

Phase 1 acceptance is limited to a structural unit-of-work contract, selected service dependency inversion and regression tests. The architecture is not yet PostgreSQL-ready for deployment; the remaining repository and connection lifecycle work must be completed first.
