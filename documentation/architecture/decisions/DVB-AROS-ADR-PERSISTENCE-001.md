# DVB-AROS Persistence Portability Architecture Decision Record

- **Document ID:** DVB-AROS-ADR-PERSISTENCE-001
- **Status:** Accepted — Project Director approval recorded 29 December 2026
- **Date:** 29 December 2026
- **Scope:** DEV architecture; no production change
- **Related work:** Research Project Management (PR #43); Project Director API Slice 1A/1B (PR #45)

## 1. Context

DVB-AROS currently uses SQLite for its local MVP. This is appropriate for a zero-budget, single-instance development and early operational footprint: it has no database server to administer, supports durable local persistence, and is sufficient while write concurrency and operational scale remain modest.

The current persistence implementation is not yet database-independent. The Database class owns a sqlite3.Connection, configures SQLite pragmas, uses SQLite-specific schema discovery and migrations, and exposes SQLite transaction semantics. Repositories accept Database and/or sqlite3.Connection, construct SQLite SQL, and map sqlite3.Row values. Existing repository abstractions therefore provide useful organisation but do not yet constitute a portable persistence boundary.

The API work also exposed a SQLite connection thread-affinity failure when synchronous endpoints accessed an application-owned connection from FastAPI worker threads. Making affected handlers asynchronous avoided that observed cross-thread access in the current MVP, but synchronous SQLite operations inside async handlers can still block the event loop. This is a tactical workaround, not a final concurrency architecture.

Replacing SQLite immediately would add operational and dependency costs without resolving these abstraction and connection-lifecycle issues by itself.

## 2. Decision proposed

Retain SQLite as the supported persistence adapter for the current local MVP. Do not introduce PostgreSQL as a runtime dependency or migrate the current database in this decision.

Establish a database-independent persistence contract before introducing further database-coupled domain functionality or expanding consequential API writes. The target boundary is:

Research domain services → repository contracts + unit-of-work contract → persistence adapters → database engine

SQLite remains the first adapter. PostgreSQL may be added later as a separate adapter when explicit operational triggers and implementation approval are met.

This ADR records the accepted architecture direction. It does not by itself authorise production deployment, PostgreSQL provisioning, data migration or production cutover; those remain subject to separate explicit approval.

## 3. Architectural requirements

### 3.1 Domain and application layer

- Domain entities, validation, lifecycle rules, approval policy, evidence rules, canonicalisation and research workflows must not import sqlite3, PostgreSQL drivers, SQLAlchemy-specific types or vendor-specific row types.
- Application services depend on repository and unit-of-work contracts, not concrete database connections.
- Actor identity, correlation context and approval decisions remain application concerns and must not be inferred from database connection state.
- Dataset manifest canonicalisation and SHA-256 integrity semantics remain independent of the selected database. RFC 8785 canonical JSON bytes and raw-file digest rules must not change during a database migration.

### 3.2 Repository contracts

- Define explicit, typed protocols or abstract contracts for each repository capability actually consumed by services.
- Keep query semantics, ordering, pagination, uniqueness and not-found behaviour consistent across adapters.
- Do not expose raw connections, cursors or vendor row objects to services.
- Make transaction participation explicit so multiple repository operations can commit or roll back atomically.
- Avoid a generic repository abstraction that obscures domain-specific queries or forces inefficient query patterns.

### 3.3 Unit of work and connection lifecycle

- Introduce a unit-of-work/transaction contract that owns transaction boundaries and coordinates repositories.
- Define connection/session ownership, lifetime, concurrency and cleanup explicitly.
- Do not share one SQLite connection across unrelated request threads.
- For the current FastAPI deployment, select and test one deliberate persistence execution model: request-scoped connections/sessions, a safe serialised database worker, or a proven async adapter. Do not rely on async def alone as a concurrency solution.
- Keep database transactions short. AI, network, compute and long-running research work must execute outside open database transactions.
- Preserve atomicity for approval, audit and protected state transitions.

### 3.4 Adapter and schema strategy

- Confine SQLite SQL, pragmas, sqlite3.Row, SQLite error translation and SQLite migration mechanics to the SQLite adapter.
- Maintain backend-specific migration histories or migration implementations with a common schema-version contract. Do not assume SQLite DDL can be replayed unchanged on PostgreSQL.
- Use portable logical data types and explicit serialisation rules. Document where backend-specific types or constraints are intentionally used.
- Define uniqueness, foreign-key, check-constraint, index, isolation and transaction behaviour as requirements, not incidental SQLite behaviour.
- PostgreSQL adapter work must include its own migrations, connection configuration, transaction handling, error mapping and operational documentation.
- Do not add SQLAlchemy, Alembic, asyncpg, psycopg or other persistence dependencies until a separately approved design and zero-budget dependency review establish the need.

## 4. Migration and compatibility strategy

1. Contract first: inventory every service-to-repository interaction and define the minimum interfaces and unit-of-work semantics.
2. SQLite adapter extraction: move current SQLite implementation behind those contracts without changing domain behaviour or schema version 4.
3. Contract tests: run the same repository and transaction behaviour suite against SQLite and, when implemented, PostgreSQL.
4. Compatibility audit: identify SQLite-specific SQL, implicit type coercions, ordering assumptions, JSON handling, timestamp representation, foreign-key behaviour and locking assumptions.
5. PostgreSQL adapter: implement only after a separately approved work item, with backend-specific migrations and parity tests.
6. Data migration: use a documented, repeatable, validated export/import process. Verify record counts, relationships, constraints, representative values, audit continuity and dataset digest invariance before any cutover.
7. Cutover: require a backup, restore rehearsal, maintenance/consistency plan, rollback path and explicit Project Director approval. No dual-write scheme is assumed.

No production cutover or live migration is implied by this ADR.

## 5. Performance and scaling considerations

SQLite is suitable while DVB-AROS is a local or single-instance service with modest write concurrency, short transactions and compute work performed outside the database. It can remain useful beyond a toy prototype; the decision to migrate should be based on measured workload and operational requirements, not on a presumption that PostgreSQL is automatically faster.

PostgreSQL becomes a stronger candidate when one or more of the following are demonstrated:

- multiple application workers or service instances need concurrent writes;
- sustained concurrent agent/task/audit writes cause measurable lock contention or queueing;
- multiple users require shared service operation and stronger concurrent transaction handling;
- portfolio, evidence or activity queries exceed agreed latency budgets despite appropriate indexes and query optimisation;
- backup, restore, availability, access-control or operational requirements exceed the acceptable local SQLite operating model.

Before migration, establish baseline measurements: read/write throughput, p50/p95 latency, lock wait/busy frequency, transaction duration, database size, query plans, API concurrency and recovery time. Set workload-specific thresholds in a later operational ADR; do not invent universal numerical thresholds here.

PostgreSQL may improve concurrent write throughput and shared-service operations, but it adds server administration, credentials, backups, monitoring, network/security configuration and recovery responsibilities. It does not automatically fix inefficient queries, long transactions, poor indexes or unsafe application concurrency.

## 6. Security, governance and recoverability

- Database credentials must be supplied through approved secret/configuration mechanisms, never committed to Git.
- Production credentials and data remain separate from DEV.
- Database adapter changes must preserve audit records, approval boundaries and actor attribution.
- Backup and restore procedures must be tested before a production database cutover.
- Integrity hashes establish consistency with the recorded digest; they do not establish source authenticity or provenance.
- No database migration may bypass domain services, approval controls or audit requirements.

## 7. Consequences

### Positive

- Avoids premature PostgreSQL operational cost while preserving a credible migration path.
- Prevents new domain features from becoming more deeply coupled to SQLite.
- Makes transaction and connection ownership explicit, addressing the class of API thread-affinity defect observed in the current implementation.
- Allows future adapters to be validated against shared contracts.
- Protects dataset integrity and audit semantics from database choice.

### Costs and risks

- The abstraction and adapter extraction require deliberate engineering and contract tests.
- Some existing repositories and SQL queries will need refactoring.
- A portability layer can become over-generalised; interfaces must remain small and driven by actual service needs.
- SQLite and PostgreSQL differ in locking, DDL, JSON, type coercion and transaction behaviour; portability cannot be assumed from a shared Python interface alone.
- A future migration still requires operational resources, backups, validation and a controlled cutover.

## 8. Alternatives considered

### A. Replace SQLite with PostgreSQL immediately

Not recommended for the current zero-budget local MVP. It adds infrastructure and administration before a demonstrated workload or operational need, and does not itself repair the current persistence coupling.

### B. Keep SQLite indefinitely and defer abstraction

Rejected. Further direct use of SQLite-specific connections, rows and SQL would increase migration cost and make service/API concurrency harder to reason about.

### C. Adopt an ORM immediately as the portability solution

Not selected. An ORM can help, but does not automatically establish correct unit-of-work semantics, connection lifecycle, backend migration discipline or domain independence. The project should first define the contracts and assess candidate libraries against those requirements and zero-budget constraints.

### D. Maintain SQLite now and establish a portable boundary

Recommended. It balances the current MVP constraints with future multi-user and multi-worker needs.

## 9. Acceptance criteria for a future implementation work item

- Domain and application services contain no database-vendor imports or raw SQL.
- Repository contracts and a unit-of-work contract are documented and typed.
- SQLite-specific connection, row, SQL, error and migration handling is contained in the SQLite adapter.
- SQLite schema version 4 data remains readable and existing migrations remain non-destructive.
- Transaction rollback, nested transaction policy, uniqueness, foreign keys, ordering, pagination and error translation have contract tests.
- API concurrency tests demonstrate safe connection ownership without cross-thread connection reuse or event-loop blocking from unbounded synchronous database work.
- Approval and audit writes remain atomic where required.
- RFC 8785 and SHA-256 dataset integrity outputs remain byte-for-byte unchanged.
- No PostgreSQL dependency or service is introduced in the SQLite-only extraction.
- A PostgreSQL adapter is separately approved and passes the same contract suite before any migration proposal.
- Backup, restore, migration verification and rollback evidence are required before any production cutover.

## 10. Approval boundary

**Decision:** Accepted by the Project Director on 29 December 2026. The accepted direction is to retain SQLite for the current zero-budget MVP while establishing database-independent repository and unit-of-work contracts and preserving a future PostgreSQL adapter path.

This architecture approval is distinct from approval to merge any pull request, deploy a release, add paid infrastructure, provision PostgreSQL, migrate data or change PROD. Those actions require separate explicit approval. DEV implementation work must continue to preserve SQLite behaviour, schema v4 compatibility, audit/approval controls and the zero-budget constraint.
