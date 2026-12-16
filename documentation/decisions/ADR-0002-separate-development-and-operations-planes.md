# ADR-0002: Separate Development and Operations Planes

- **Status:** Accepted — Project Director approved
- **Approval date:** 2026-12-16
- **Date proposed:** 2026-12-16
- **Supersedes:** No prior decision; clarifies the scope of ADR-0001

## Context

DVB-AROS is being built using replaceable coding tools and development workspaces such as OpenCode, Aider and local or hosted development environments. Once built, DVB-AROS will coordinate specialist agents, model providers and operational execution environments such as Kaggle and Colab.

Treating these as one environment lifecycle creates avoidable coupling. An operational workload must not depend on a development workspace remaining online, and changing the coding agent must not require changes to operational compute configuration. Operational dependency installation must not alter the development toolchain.

## Decision

Establish two independently managed architectural planes:

1. **Development Plane:** builds, tests, maintains and releases DVB-AROS. Its replaceable components include development workspaces, coding agents, toolchains, development dependencies, CI and release tooling.
2. **Operations Plane:** runs the deployed DVB-AROS application and manages its workforce, model providers, authorised operational coding-agent integrations, compute environments, workload dependencies, tasks, checkpoints, experiments, approvals and reporting.

The planes have separate lifecycles, configurations, dependency manifests, credentials, permissions, health monitoring and recovery procedures.

They interact through versioned release artefacts, explicit APIs/events and controlled deployment approvals. The Operations Plane must not require a Development Plane workspace to remain online during normal operation.

An authorised mobile device may be used as a human control interface for both planes through responsive mobile interfaces. It is not assumed to host heavy builds or research computation.

## Consequences

### Positive
- Coding tools and development workspaces can be changed independently.
- Operational compute can switch between authorised providers without changing the development setup.
- Development failures and operational failures are distinguishable.
- Credentials and permissions can be scoped to the relevant plane.
- Operational workloads can remain available when a development workspace is stopped.

### Trade-offs
- Two sets of environment and dependency configuration must be maintained.
- Explicit interfaces and release artefacts are required between the planes.
- Additional monitoring and lifecycle management are needed.

### Constraints
- Do not implement both planes fully in Phase 1.
- Phase 1 establishes the Operations Plane's local domain/governance foundation only.
- Development workspace and coding-agent adapters are later Development Plane integrations.
- Operational environment provisioning and automatic migration are later Operations Plane capabilities.
- No paid service, quota circumvention or unapproved external action is permitted.

## Alternatives considered

- **Single shared environment:** rejected because it couples development tooling to operational execution and makes failures difficult to isolate.
- **Build and operate entirely from the phone:** rejected because the phone is the control interface, not the default compute host.
- **Separate systems with no integration:** rejected because versioned artefacts, approvals and operational feedback need a controlled connection.

## Review conditions

Revisit this decision if deployment topology, security boundaries, multi-user requirements or operational availability requirements materially change.
