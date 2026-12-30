# Persistence Transaction Composition — First Vertical Slice

## Purpose
Implement the accepted `DVB-AROS-ADR-PERSISTENCE-002` boundary for research project and audit operations. A service enters one unit-of-work context and receives typed repositories already bound to the transaction:

```python
with project_audit_uow.transaction() as tx:
    tx.projects.add(project)
    tx.audit_events.append(event)
```

Application code does not pass a database connection to either repository capability.

## Components
- `PersistenceTransaction`: protocol exposing `projects` and `audit_events`.
- `SQLiteProjectAuditUnitOfWork`: composes the two repositories over one `Database.transaction()`.
- `SQLitePersistenceTransaction`: concrete transaction view.
- Bound repository views: check transaction liveness before every operation and delegate using the adapter-owned connection.
- `Database.transaction()`: owns one connection for an outer transaction, commits on success, rolls back on exception, and closes the connection on all exit paths. Nested scopes on the same thread use savepoints.

## Connection Ownership
File-backed databases open a fresh SQLite connection for each outer transaction. Each connection receives row mapping, foreign-key enforcement and the configured busy timeout. A keeper connection is retained for schema maintenance and for the lifetime of shared in-memory test databases. The keeper is not used for ordinary transaction work.

The adapter uses `BEGIN IMMEDIATE`, so SQLite continues to serialise writers. The design does not claim multi-node support or concurrent write parallelism. Transactions must remain short; no model calls, network requests or long computations belong inside them.

## Service Migration
ResearchProjectService now uses transaction-bound project and audit views for:
- project creation;
- lifecycle transitions after existing approval checks; and
- approved scope changes.

Project state and corresponding audit event are committed or rolled back together. Approval checks and actor values remain owned by the application/governance layer.

## Tests
The new integration suite checks:
- project and audit commit in one transaction;
- rollback of both records after an exception;
- visibility of both repositories within one transaction;
- deterministic failure when a bound repository is used after exit; and
- distinct file-backed connection objects across worker threads.

## Current Boundary and Limitations
This is deliberately a first vertical slice. Other repositories and services continue using the transitional raw-session contract. Public repository port signatures have not yet been globally rewritten, because doing so before migrating every caller would break existing service paths. Subsequent slices should migrate child research entities, datasets, experiments, approvals, tasks, workforce and continuity, then remove legacy connection parameters and retire the raw-session contract.

Schema version 4 is unchanged. SQLite is the only adapter. No PostgreSQL provisioning, migration, production deployment, API exposure or new paid dependency is included.
