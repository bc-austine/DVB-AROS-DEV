# ADR-0007: Cross-platform OpenCode execution and free-provider failover

- **Status:** Accepted for DEV implementation
- **Date:** 19 December 2026
- **Decision owner:** Project Director
- **Related:** ADR-0006; OpenCode Distributed Execution Architecture

## Context

The initial OpenCode runner was limited to ephemeral GitHub Actions. The Project Director has approved extending it to authorised local PCs while retaining GitHub Actions. The system must prevent simultaneous managed OpenCode executions across these environments and must refresh the local DEV repository and task context only after it has secured execution ownership.

The existing runner uses OpenCode's built-in free catalogue and stops on a free usage limit. The Project Director has now approved optional independent free-tier providers, each requiring separate free account/key setup where applicable. The zero-budget rule remains absolute.

## Decision

1. Support GitHub Actions and authorised Windows, macOS and Linux PCs through one common runner and policy.
2. Require a shared, atomic DEV repository lock plus a local OS process/advisory lock. Acquire the shared lock before repository synchronisation, project-context refresh or CRCE restoration.
3. Refuse to run when another local OpenCode process is active, or when another managed environment owns the shared lock.
4. Use a versioned free-provider registry with independent quota-scope metadata, explicit enablement and verification evidence.
5. Switch models only for explicit model-scoped failures. For account/provider-wide quota exhaustion, use only a separately authorised independent free provider; otherwise block and wait. Ambiguous quota errors are treated as provider-wide.
6. Never use paid models/services, paid fallbacks, trial credits, auto-recharge, account rotation or quota evasion.
7. Stop the agent if lock ownership is lost; do not publish after lock loss.
8. Preserve independent DEV/PROD identities and all approval gates. No agent may merge, release, deploy or promote to PROD.

## Consequences

- Local PCs can contribute development compute without requiring a paid hosted runner.
- GitHub Actions and local PCs share one serialised execution lane.
- The feature is more complex than the original Actions-only runner; lock races, stale-owner recovery, process detection and credential isolation require dedicated tests.
- A non-participating unmanaged remote PC cannot be detected. All AROS-managed runs must use the coordinator.
- Free provider availability is not guaranteed. If all verified free routes are exhausted, work pauses rather than incurs cost.
- The accepted design is not evidence of implementation. Operational activation requires the acceptance criteria in the architecture specification and explicit Project Director approval.
