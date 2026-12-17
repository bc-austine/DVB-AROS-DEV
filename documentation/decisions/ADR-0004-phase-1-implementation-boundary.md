# ADR-0004: Phase 1 implementation boundary

- **Status:** Proposed — Best-Chinoziem Austine Chukwuemeka (Technical Lead & Solution Architect) review required; not an approval decision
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
- Project Director authority is checked through an injected verifier at the service-composition boundary. The default verifier denies all decisions; caller-supplied strings, actor IDs, usernames, enums or `verified=True` claims never establish authority. Rejected attempts are audited as `UNKNOWN` actor type with unverified subject data only. Real authentication is not implemented in Phase 1.
- Free-form JSON-like domain fields (`metadata`, `configuration`, `metrics`) reject secret-like key names recursively in nested dictionaries and lists; legitimate non-secret nested configuration is preserved.
- Tests use in-memory SQLite, fixed clocks and mock-free local fixtures; no API key or network access is required.
- CI runs install and pytest only; no release, publish or deployment step is enabled.

## Consequences

The foundation is small, auditable and replaceable. Later provider, compute and notification adapters can be added behind interfaces without changing the two-plane separation. The current SQLite schema covers tasks, approvals, decisions and audit events only; other domain records are validated but not yet persisted.

This ADR records implementation boundaries. It does not approve a production baseline, external action or scope expansion.

## Trust and validation limitations

- No real authentication, identity provider, network/API call, credential handling or external identity service is implemented. The trusted verifier protocol defines a boundary only; production wiring must deny until a trusted verifier is supplied and reviewed.
- Recursive secret-key validation is a structural guard on key spelling/nesting, not a secret-value scanner and not proof that values are safe.
