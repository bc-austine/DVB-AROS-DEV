# ADR-0001: Local-first Phase 1 foundation

- **Status:** Proposed
- **Date:** 2026-12-16

## Context
DVB-AROS must begin with zero budget, be usable on a local computer and avoid dependence on paid hosting or provider APIs.

## Decision
Use a Python package, Pydantic validation, SQLite persistence and pytest. Keep provider and compute integrations behind interfaces. Run lightweight CI through GitHub Actions.

## Consequences
- The initial system is simple to install and test locally.
- SQLite is suitable for the first single-user/local phase, not a claim of multi-user distributed scalability.
- Later migration may be required if concurrent multi-user operation is introduced.
- Provider integrations can be tested with mocks before live credentials are configured.
