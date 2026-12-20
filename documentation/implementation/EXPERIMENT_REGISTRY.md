# Persistent Experiment Registry and Lifecycle Service

This document describes the minimal SQLite-backed experiment registry introduced
for the first research mission. It is a local Operations Plane primitive: no
model provider, Kaggle, Colab, network access, credential, deployment or PROD
dependency is involved.

## Scope and reuse

The registry reuses the existing domain models unchanged:

- `ExperimentSpecification` — the experiment record (objective, code commit,
  dataset reference/version/hash, dependency reference, environment, seed,
  configuration, status, timestamps and metadata).
- `ExperimentResult` — metrics, evidence locations, verification state and the
  run time window.
- `ExperimentStatus` — `planned`, `running`, `completed`, `failed`, `cancelled`.

A small application-level `ExperimentRecord` composes a specification with the
persisted `updated_at`, `started_at`, `ended_at` and non-secret
`evidence_metadata`. It does not add new domain semantics.

## Modules

| Module | Responsibility |
|---|---|
| `src/dvbaros/domain/experiment.py` | `ExperimentRecord`, transition table and validation |
| `src/dvbaros/persistence/experiment_repository.py` | Parameterised SQLite CRUD, filters, result persistence, additive schema |
| `src/dvbaros/services/experiment_registry.py` | Transactional service for create, retrieval, filtering and lifecycle changes |

## Schema and migration decision

Two tables are added: `experiment_records` and `experiment_results` (one result
per experiment, enforced by a unique `experiment_id` and a foreign key with
`ON DELETE RESTRICT`).

The tables are created by `ExperimentRepository.ensure_schema()` using
`CREATE TABLE IF NOT EXISTS` statements executed inside one transaction. The
core `schema_meta` version is deliberately **not** changed: the existing
version-gated v1→v2→v3 migration and its tests remain intact, and opening an
existing database adds only new, empty tables. The service calls
`Database.initialize()` before creating the tables, so an unversioned or
unsupported database is still rejected by the existing guard before any DDL is
executed. This is additive and non-destructive.

## Lifecycle rules

Only forward transitions are accepted:

```text
planned  -> running
planned  -> cancelled
running  -> completed
running  -> failed
running  -> cancelled
```

`completed`, `failed` and `cancelled` are terminal. Any other transition raises
`InvalidExperimentTransitionError`. `create()` requires the specification to be
in the planned state.

Each transition writes the new status, `updated_at`, run-window timestamps and
a result record in a **single transaction**. A cancellation from `planned`
records the cancellation instant as both bounds so the record and result remain
internally consistent. `record_evidence()` updates the stored result and the
non-secret evidence metadata atomically.

The `ExperimentRecord` model additionally enforces status/window consistency on
every read and write: `planned` records have no run timestamps, `running`
records require `started_at`, and terminal records require a complete window.
A corrupted row therefore fails closed instead of being silently returned.

## Lifecycle-safe update API

`update()` is deliberately **details-only**. It may change descriptive fields
(objective, code commit, dataset reference/version/hash, dependency reference,
environment, seed, configuration and metadata), but it can never change:

- identity (`id`) or creation metadata (`created_at`);
- lifecycle state (`status`);
- lifecycle timestamps (`updated_at`, `started_at`, `ended_at`) or
  `evidence_metadata`.

Any attempt to change a protected field raises
`ImmutableExperimentFieldError` before any write and leaves the database
unchanged. This closes the lifecycle bypass: the only supported way to change
status is `transition()`, which calls `validate_transition()`, assigns
consistent timestamps and writes the result record in the same transaction.
The repository's SQL `SET` clause contains only the descriptive allowlist, so
even a defect in the comparison cannot write a lifecycle column. For defence in
depth, `ExperimentRepository.update_status()` also re-validates the transition
and the resulting window against the persisted record before writing, so direct
repository use cannot bypass the service's guarantees.

## Public API (summary)

```python
from dvbaros.services.experiment_registry import ExperimentRegistryService

service = ExperimentRegistryService(database)      # ensures additive schema
record = service.create(specification)             # must be planned
record = service.get_or_raise("EXP-1")
items = service.list(status="running", dataset_reference="public-ds")
record = service.transition("EXP-1", "running")
record = service.transition(
    "EXP-1",
    "completed",
    metrics={"accuracy": 0.91},
    evidence_locations=["reports/local.json"],
    metadata={"reviewer_note": "checked locally"},
)
result = service.record_evidence("EXP-1", metrics={"loss": 0.25})
```

`list()` supports optional filters for status, dataset reference, dataset
version and environment id, plus `limit`/`offset`. `get()` returns `None` for a
missing id; `get_or_raise()` raises `RecordNotFoundError`. Duplicate ids raise
`DuplicateRecordError`. `update()` replaces only descriptive fields (see above);
lifecycle changes must use `transition()`. `delete()` removes a record and its
result atomically.

## Validation and safety

- All SQL is parameterised; identifiers never enter SQL text.
- Pydantic validation rejects malformed identifiers, statuses, seeds and naive
  timestamps.
- Secret-like keys (for example `api_key`, `client_secret`, `access_token`) in
  `configuration`, `metadata`, `metrics` or `evidence_metadata` are rejected
  generically, without echoing the key or value; nested keys are checked too.
- Errors subclass `SafeMessageError`, which redacts secret-like environment
  values before they can be logged.
- A failed transition, a failed result-validation or a rejected update rolls
  back all writes made by that operation.
- Immutable-field checks are performed inside the same transaction as the write,
  using normalised persisted values, so no partial update is possible.

## Verification

Deterministic tests live in `tests/unit/test_experiment_registry.py` and
`tests/integration/test_experiment_registry.py`. They cover CRUD, filtering,
duplicate/missing records, transition rules, status/window consistency,
timestamps, result/evidence metadata, rollback, malformed and secret-like
metadata, deletion, and persistence across a simulated service restart using a
temporary file database.

Regression coverage for the reviewed lifecycle-bypass finding includes direct
`planned → completed` and `planned → failed` update attempts, backwards moves
(`running → planned`, `completed → running`, `failed → planned`,
`cancelled → running`), immutable id/creation-timestamp attempts, unchanged-state
assertions after rejection, and direct repository `update()`/`update_status()`
bypass attempts. A positive test confirms descriptive updates still work while
all lifecycle fields remain untouched.

## Limitations

- Local SQLite only; no concurrent multi-writer coordination beyond SQLite's
  `BEGIN IMMEDIATE` transaction and busy timeout.
- The registry records references and digests only. It does not store raw
  evidence output, credentials or dataset contents.
- No deletion policy or retention schedule is defined; `delete()` is a direct
  repository operation and is not approval-gated.
- Lifecycle transitions are application-validated; there is no separate
  approval gate for starting a local experiment.
