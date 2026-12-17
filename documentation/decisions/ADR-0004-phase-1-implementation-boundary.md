# ADR-0004: Phase 1 implementation boundary

- **Status:** Proposed — Technical Lead review required; not an approval decision
- **Date:** 17 December 2026
- **Related:** ADR-0001, ADR-0002 (both), ADR-0003, Phase 1 implementation brief

## Context

The Phase 1 brief requires local Operations Plane state, configuration, audit and approval primitives. It explicitly excludes live model/provider calls, autonomous agents, platform automation, dashboard/deployment and notification delivery.

## Decision

Implement a single Python package with these boundaries:

- Pydantic v2 models and constrained enums are the only domain contracts.
- `pydantic-settings` reads explicitly named `DVB_AROS_*` environment variables; no secret fields are defined.
- SQLite is accessed only through repository classes using parameterised SQL and explicit transactions.
- Audit events are append-only domain records.
- Approval helpers fail closed: a gated callable runs only when a matching, unexpired, recorded approval exists.
- Tests use in-memory SQLite, fixed clocks and mock-free local fixtures; no API key or network access is required.
- CI runs install and pytest only; no release, publish or deployment step is enabled.

## Consequences

The foundation is small, auditable and replaceable. Later provider, compute and notification adapters can be added behind interfaces without changing the two-plane separation. The current SQLite schema covers tasks, approvals, decisions and audit events only; other domain records are validated but not yet persisted.

This ADR records implementation boundaries. It does not approve a production baseline, external action or scope expansion.
