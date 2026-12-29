# DVB-AROS-ADR-PERSISTENCE-002 — Transaction-Scoped Repository Composition

- Status: Accepted — Project Director approval recorded 29 December 2026
- Date: 29 December 2026
- Decision owners: Project Director (approval), Technical Lead & Solution Architect (technical review)
- Scope: DEV persistence architecture; no production changes

## 1. Context

DVB-AROS now has a database-independent UnitOfWork/session shape and typed repository capability ports. The current contracts are an incomplete boundary: repository port methods still expose an optional `connection` argument, services pass the yielded persistence session into repository methods, and the public PersistenceSession protocol exposes `execute()`. Concrete repositories still use SQLite connections, SQL, row mapping and SQLite exception handling.

This means application services are insulated from importing sqlite3, but they still know about a transaction-session parameter. The persistence API is not yet a clean application-facing repository boundary.

The current Database implementation also owns one long-lived SQLite connection. The earlier FastAPI thread-affinity issue showed that connection ownership must be addressed deliberately. Converting synchronous endpoints to async did not provide a durable concurrency architecture.

## 2. Decision

Adopt a transaction-scoped repository composition model.

The application-facing unit-of-work contract will yield a `PersistenceTransaction`, not a raw database session. A transaction exposes typed repository capabilities already bound to the active transaction:

```python
with unit_of_work.transaction() as tx:
    project = tx.projects.get_or_raise(project_id)
    tx.projects.update_governed(updated_project)
    tx.audit_events.append(event)
```

Repository methods exposed through the transaction will not accept a connection/session parameter. The transaction owns the lifecycle and atomicity; repositories cannot independently commit, roll back or close it.

The raw session/cursor and SQL execution interfaces become private implementation details of persistence adapters. Application services must not import or call them.

## 3. Transaction contract

The proposed public contract is:

- `UnitOfWork.transaction() -> ContextManager[PersistenceTransaction]`.
- `PersistenceTransaction` exposes typed repository ports for the supported domain capabilities.
- All repositories in one transaction share the same underlying transaction boundary.
- Repository methods are synchronous in the initial SQLite adapter and must not outlive the transaction context.
- The transaction context commits on normal exit and rolls back on exception.
- Nested transaction behaviour must be explicit. The SQLite adapter may use savepoints for nested scopes, but the public contract must not expose savepoint names or SQLite details.
- A transaction is invalid after its context exits. Calls on escaped repository handles must fail deterministically rather than use a closed connection.
- Read-only operations may initially use the same transaction context; a separate read-session abstraction is deferred unless it materially improves performance or isolation.

## 4. Repository capability design

Existing capability ports will be revised to remove `connection` parameters. Governed operations remain explicit and narrow; for example, project lifecycle and governed-scope writes must not be replaced with a generic unrestricted update method.

The transaction will expose these capability groups as the adapter supports them:

- Core: projects, tasks, task dependencies, evidence.
- Governance: approval requests, approval decisions and audit events.
- Research: objectives, questions, methodology versions and milestones.
- Associations and data: project/task, question/task, milestone/task, milestone dependencies, dataset records, immutable dataset versions, project/dataset and question/dataset.
- Execution: experiments and experiment results.
- Workforce and continuity: specialists, checkpoints and handover packages.

Ports are capabilities, not a requirement to expose every repository to every service. Service constructors should receive the narrowest transaction/application capability they require.

## 5. Adapter design

Introduce an adapter-owned transaction composition boundary. The SQLite adapter will:

1. Acquire a connection for the transaction.
2. Begin the transaction using the existing atomicity policy.
3. Construct transaction-bound repository adapters using that connection.
4. Yield a PersistenceTransaction containing only typed repository capabilities.
5. Commit or roll back.
6. Invalidate transaction-bound repository views and release/close the connection in all exit paths.

SQLite-specific SQL, row conversion, JSON storage, integrity-error mapping and connection lifecycle remain inside the adapter. Domain services and application API code do not receive sqlite3.Connection, sqlite3.Row or raw SQL access.

The initial adapter must preserve schema version 4 and existing data. No ORM or paid dependency is required.

## 6. SQLite connection ownership and concurrency

The current shared long-lived connection is not an acceptable final service concurrency model.

The SQLite adapter should use one connection per active transaction/request, with explicit ownership by the transaction context. Connections must not be shared across worker threads. File-backed databases should use independent connections with foreign-key enforcement and the configured busy timeout on every connection.

For in-memory tests, use a deliberately configured shared-memory URI and a keeper connection, or a fixture-managed temporary file. Tests must not accidentally create isolated databases per connection.

SQLite still serialises writers. Keep transactions short and do not perform model calls, external I/O, long-running computation or user waits inside a database transaction. The initial adapter remains a single-host/local persistence mode, not a multi-node database.

## 7. Service migration strategy

Use small vertical slices; do not convert all services in one high-risk change.

1. Introduce the new PersistenceTransaction protocol alongside the existing UnitOfWork contract, without changing runtime behaviour.
2. Implement the SQLite transaction composition adapter and prove multi-repository atomicity and rollback.
3. Migrate the research project create/transition/scope-change path and its audit writes to transaction-scoped repositories.
4. Migrate research child, dataset, experiment, approval, task, workforce and continuity services in separate slices.
5. Migrate API composition and tests to the new unit-of-work provider.
6. Remove connection parameters from public ports after all service callers have migrated.
7. Retire the legacy raw-session contract only when repository-wide usage and CI confirm no remaining consumers.

Compatibility adapters may temporarily preserve existing service behaviour, but they must be explicitly marked transitional and must not become the permanent abstraction.

## 8. Audit and approval invariants

- Domain changes and their corresponding audit events must remain in the same transaction where they are currently atomic.
- Approval decisions remain recorded through ApprovalService and the fail-closed authority verifier.
- Consequential actions remain approval-gated.
- No transaction composition layer may manufacture or infer an authenticated actor.
- No direct API or repository call may bypass governed domain services.
- Audit records remain append-only through application-facing capabilities.
- Dataset versions remain immutable.
- Experiment lifecycle, evidence and archive controls remain unchanged.

## 9. Testing and acceptance criteria

The first implementation slice must demonstrate:

- A single transaction can write a research project and its audit event atomically.
- An exception after the first write rolls back both records.
- Repositories in one transaction share the same transaction boundary.
- A repository handle used after transaction exit fails deterministically.
- No application-facing repository port method accepts a raw connection/session parameter.
- A service can be tested with in-memory/fake repository ports and a fake unit of work without SQLite imports.
- File-backed SQLite transactions use separate owned connections and do not cross thread boundaries.
- Concurrent read/write tests produce deterministic, documented outcomes under SQLite's single-writer model.
- Existing schema v4 and existing migration tests remain unchanged.
- The full Python 3.11/3.12/3.13 CI matrix passes.

No PostgreSQL implementation or production deployment is an acceptance criterion for this phase.

## 10. Consequences

### Benefits

- Removes persistence-session plumbing from application services.
- Makes repository capabilities easier to fake and test.
- Establishes an explicit atomic boundary for multi-repository operations.
- Clarifies ownership and lifecycle of SQLite connections.
- Creates a cleaner seam for a future PostgreSQL adapter without prematurely provisioning it.

### Costs and risks

- Requires coordinated migration of service and repository contracts.
- Transaction-bound repository views must be invalidated safely.
- Existing tests and fixtures that rely on the shared in-memory connection need deliberate adaptation.
- The adapter composition layer adds code and must avoid becoming a service locator with unrestricted access.
- SQLite remains a single-writer database; this design does not remove that limitation.

## 11. Alternatives considered

### Keep passing `connection` to repository methods

Rejected as the permanent design. It exposes transaction mechanics in application-facing interfaces and makes services responsible for session plumbing.

### Put SQL behind repository ports but keep the current UnitOfWork session

Acceptable as a short-term transitional state, but it does not remove the raw-session contract or establish transaction-scoped repository ownership.

### Move immediately to PostgreSQL

Rejected for this phase. It would add provisioning and operational cost before the common repository and transaction contracts are stable. The architecture boundary should be completed first.

### Introduce an ORM now

Rejected. An ORM would not by itself resolve transaction ownership, governed service boundaries or the current SQLite thread-affinity problem. It would add migration and dependency scope without a demonstrated need.

## 12. Governance

This ADR was accepted by the Project Director on 29 December 2026. The first implementation is authorised on DEV within the stated scope. PRs remain draft/open/unmerged until separately approved; no production, merge, release, PostgreSQL provisioning or data migration is authorised. Any implementation must remain on DEV, zero-budget, with PRs draft/open/unmerged until explicitly approved. No production, merge, release, PostgreSQL provisioning or data migration is authorised by this design document.
