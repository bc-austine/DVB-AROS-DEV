# Research Domain Transaction Composition — Child Entities and Task Associations

## Purpose
Extend the accepted transaction-scoped persistence boundary from research projects and audit events to the first group of child research entities and task associations.

## Included capabilities
- Research objectives.
- Research questions and governed answer/status transitions.
- Immutable methodology versions and governed review-state transitions.
- Research milestones and governed lifecycle transitions.
- Milestone dependency edges and cycle checks.
- Milestone-to-task links.
- Project-to-task and question-to-task links.
- Task/evidence reads required for milestone completion validation.
- Audit events committed atomically with each mutation.

## Composition
`SQLiteResearchDomainUnitOfWork` composes only the repository capabilities supplied by the service wiring. Each capability is bound to one adapter-owned transaction connection. Service code calls repository methods without passing a connection. Every bound view checks transaction liveness and rejects use after context exit.

The unit of work does not expose raw SQL or a persistence session. It remains a SQLite adapter implementation and uses the existing `Database.transaction()` connection ownership and nested savepoint behaviour.

## Service migration
- Objective creation validates project ownership, inserts the objective and appends its audit event in one transaction.
- Question creation and status/answer transitions use transaction-bound question and project repositories; answer summary and evidence history remain audited.
- Methodology version numbering, insertion and audit are atomic. Review updates and audit events share a transaction; existing approval requirement for approval status is preserved.
- Milestone creation, dependency creation, task linking and lifecycle transition use bound repositories. Cycle detection and completion blocker checks run against transaction-bound reads before the final write. Existing milestone exception approval remains required when completion conditions are unmet.
- Project/task and question/task links validate both endpoints, persist the link and append audit in one transaction.

## Tests
Integration tests verify child-record plus audit commit, rollback of both after an exception, and deterministic invalidation of escaped repository views. Existing child-service tests continue to exercise lifecycle rules, answer history, methodology versioning, approval gates, dependency cycle checks, task/evidence completion conditions and reopening history.

## Scope boundaries
Dataset records/versions and project/question dataset associations are intentionally deferred to the next slice. Experiment, approval, task orchestration, specialist and continuity repositories are not migrated here. Legacy repository port signatures still accept optional connection parameters for unmigrated callers; removing those parameters remains a later repository-wide migration.

No schema changes, PostgreSQL adapter, data migration, new dependency, production deployment, API exposure or PROD modification is included.
