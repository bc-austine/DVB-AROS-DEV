# ADR-0003: GitHub Actions CI/CD and AROS Event Integration

- **Status:** Proposed — Project Director review required
- **Date:** 16 December 2026
- **Decision owners:** Project Director (approval); Best-Chinoziem Austine Chukwuemeka (Technical Lead & Solution Architect) (recommendation)

## Context

DVB-AROS needs consistent validation across multiple coding devices and agent environments. It also needs reliable evidence before a task can be presented for review or trigger an AFNB notification. GitHub is the engineering source of truth and the project requires a zero-budget-first design.

## Decision

Adopt GitHub Actions as the initial repository CI engine. Use pull-request and feature-branch push triggers for validation, post-merge validation for the default branch, and manual dispatch for explicitly requested builds. Add workflow-run reconciliation to AROS as a later integration.

Use continuous delivery for build artefacts initially. Do not enable automatic production deployment, automatic merges or public release publication.

CI results are evidence for AROS task gates, not approval. A task may become ready for review only after all required checks pass. The Project Director retains approval authority.

## Consequences

### Positive
- Same automated checks regardless of the device or coding agent.
- PR-visible test evidence and traceability to commit SHAs.
- Event-driven basis for task lifecycle updates and AFNB notifications.
- No separate CI server required for the initial MVP.

### Constraints and risks
- GitHub Actions usage and free allowances depend on repository visibility and account terms; verify before expanding workloads.
- Workflow events must be verified and processed idempotently.
- Untrusted PR code must not receive privileged secrets.
- A local AROS service cannot receive events or send push notifications while offline unless a separately approved reachable runtime/queue exists.
- CI success cannot establish correctness beyond the tests and checks actually run.

## Implementation

See [CI/CD Architecture and Implementation Specification](../architecture/CI_CD_ARCHITECTURE.md). Implement the minimal workflow only after inspecting the actual package commands and test structure.
