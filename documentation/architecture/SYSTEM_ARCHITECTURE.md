# DVB-AROS System Architecture

**Version:** 1.1  
**Date:** 16 December 2026  
**Status:** Proposed baseline — Project Director approval required

## 1. Purpose

DVB-AROS coordinates AI-assisted research and engineering with persistent task state, traceable evidence, provider-independent specialist identities and human approval gates. The platform is designed to support managed research programmes across different domains and research objectives.

A foundational distinction governs this architecture: **building DVB-AROS and running DVB-AROS are separate lifecycles**. Development tools and development environments must not dictate or become runtime dependencies of the operational system.

## 2. Governance

| Role | Responsibility |
|---|---|
| Project Director | Strategy, priorities, budget, baseline approval, releases and external submissions |
| Technical Lead | Architecture, specifications, technical review, QA and release recommendations |
| Coding agents | Bounded implementation, test execution and implementation reporting |
| GitHub | Versioned source, issues/PRs, decisions, evidence and releases |

OpenCode, Aider, Antigravity or another coding agent may be selected for development. None has approval authority. OpenCode is not a permanent architectural dependency.

## 3. Foundational separation: two planes

### 3.1 Development Plane — building DVB-AROS

The Development Plane exists to create, test, maintain and release the DVB-AROS software.

It includes:
- Human development control from an authorised mobile or desktop device.
- Replaceable development workspaces, such as GitHub Codespaces, a local workstation or another suitable environment.
- Replaceable coding agents, such as OpenCode, Aider and other supported tools.
- Development runtimes, compilers, package managers, test tools and CI.
- Git branches, pull requests, code review, build artefacts and release preparation.

Development environments and coding agents are tools used to produce DVB-AROS. They are not the operational execution environments or operational AI workforce.

### 3.2 Operations Plane — running DVB-AROS

The Operations Plane exists to operate the deployed DVB-AROS system and coordinate its workloads.

It includes:
- The deployed Orchestrator and durable operational state.
- Specialist workforce identities, instructions, queues and task histories.
- Model/provider adapters and model health/usage monitoring.
- Coding-agent adapters for operational software-development tasks, where enabled.
- Execution-environment adapters for authorised compute platforms such as Kaggle, Colab and other suitable providers.
- Operational dependency and compatibility management.
- Task dependencies, checkpoints, experiment records, audit events, notifications and approvals.
- The mobile operations interface used from an authorised device.

The Operations Plane must not require the Development Plane to remain online in order to continue normal operation. It may request a new software build or maintenance change, but that is a controlled development workflow.

### 3.3 Plane independence and controlled interaction

The planes have separate lifecycles, release/version states, runtime configurations, dependency manifests, credentials and permission scopes, environment registries, health monitoring, logs, quotas and failure handling.

They interact through explicit versioned artefacts and approved interfaces:
1. Development produces a versioned release artefact.
2. Tests and acceptance evidence accompany the artefact.
3. The Project Director authorises deployment or upgrade where required.
4. Operations records the deployed version and can roll back to an approved prior version.
5. Operational findings may create development issues, but must not silently modify production code.

## 4. Development Plane architecture

### 4.1 Development environment manager

Manages development workspaces independently of operational compute:
- Workspace provisioning and teardown.
- Repository checkout and branch/worktree isolation.
- Development runtime and toolchain installation.
- Development dependency lockfiles and caches.
- Build/test execution and artefact production.
- Workspace health, quota awareness and recovery.

Examples include Codespaces, local development environments and other authorised workspaces. These are alternatives, not mandatory runtime dependencies.

### 4.2 Coding-agent adapter

Provides a replaceable integration boundary for coding tools:
- OpenCode
- Aider
- Antigravity or Gemini-family coding tools where supported and eligible
- Other compatible coding agents

The adapter contract should standardise task assignment, repository/branch context, tool permissions, progress events, diffs, test evidence, usage/quota observations and handover packages. Tool-specific features remain behind adapters. Do not assume every tool exposes the same API or supports unattended operation.

Multiple agents must not edit the same working tree concurrently. Use isolated branches or worktrees and integrate through review.

### 4.3 Development dependency management

Development dependencies include language runtimes, package managers, compilers, linters, test frameworks, build tools and development-only libraries. They are specified and locked for reproducible builds. They are not automatically installed in operational compute environments.

## 5. Operations Plane architecture

### 5.1 Core operational components

1. **Core Orchestrator:** coordinates operational tasks and specialist agents.
2. **Task Manager:** task lifecycle, ownership, priorities and acceptance criteria.
3. **Task Dependency Manager:** dependency graph, blockers and reassignment eligibility.
4. **Approval Manager:** records approval requests and decisions; denies gated actions without approval.
5. **Event/Audit Manager:** records state changes and actor/action/time metadata.
6. **Workforce Manager:** specialist identities, role instructions, queues and KPIs.
7. **Model Gateway/ModelOps:** provider adapters, health, bounded retries and model replacement.
8. **Context/Handover Manager:** task context, decisions, artefacts and continuity validation.
9. **Operational Coding-Agent Manager:** assigns authorised code tasks to compatible coding-agent adapters.
10. **Execution Environment Manager:** selects and manages operational compute environments for workloads.
11. **Operational Dependency Manager:** checks and prepares workload-specific runtime dependencies in the selected execution environment.
12. **Experiment Registry:** versioned specifications, code references, datasets, metrics and evidence.
13. **Dashboard/Reporting and Notifications:** status, approvals, blockers, quota warnings and project reports.

### 5.2 Specialist roles

- Algorithm Researcher
- Compiler Engineer
- Data Scientist
- Verification Engineer
- Research Analyst
- Performance Engineer

A specialist has a stable ID, role, instructions, status, task queue, history, model assignment and handover record. Changing its underlying model or execution provider must not create a new specialist identity.

### 5.3 Operational execution environments

Kaggle, Colab and other authorised compute platforms are operational execution targets. The Operations Plane selects them according to workload requirements, platform rules, available capacity, quotas and compatibility. GitHub Actions may support CI and lightweight scheduled jobs but is not assumed to provide GPU research capacity.

Environment switching must preserve task identity, code version, input/data references, dependency specification, configuration and checkpoint/evidence state. A task resumes only when the target environment passes compatibility checks. If an in-memory state cannot be migrated, the task restarts from its last valid checkpoint. Never imply seamless migration where it is not technically possible.

No account rotation or quota circumvention is permitted. If no suitable free environment is available, queue or pause the task and notify the Project Director.

### 5.4 Operational dependency management

This is separate from development dependency management. For each workload it records:
- Required language/runtime and version constraints.
- Required packages and version constraints or lockfile.
- System libraries and external binaries.
- Model SDKs, model artefacts and tokenisers where relevant.
- Hardware requirements, including accelerator type, memory and driver/runtime compatibility.
- Platform-specific setup instructions and restrictions.
- Package hashes, source and licence metadata where practical.

Before execution, the manager profiles the target environment, evaluates compatibility and installs only the workload's required dependencies where permitted. It records the resolved environment snapshot with the run. It must not assume that every platform permits arbitrary installation or persistent package caching.

## 6. Phase 1 technology choices

Phase 1 builds a small local foundation for the Operations Plane's durable domain and governance primitives. Development tools used to implement Phase 1 remain outside the application architecture.

| Concern | Initial choice | Reason |
|---|---|---|
| Language | Python 3.11+ | Accessible ecosystem |
| Validation | Pydantic | Explicit typed contracts |
| Persistence | SQLite | Local, zero-cost, simple |
| Tests | pytest | Lightweight automated verification |
| CI | GitHub Actions | Repository-integrated checks |
| Configuration | Environment variables | Avoid secrets in source |
| Logs | Python logging | No additional service required |

No orchestration framework is required in Phase 1.

## 7. Core data contracts

The foundation should define validated models for:
- Specialist agent and model-provider configuration
- Task and task dependency
- Approval request and approval decision
- Provider/quota health event
- Context handover package
- Experiment specification and result
- Operational execution environment and capability profile
- Workload dependency specification and resolved environment snapshot
- Compute job/checkpoint
- Audit event

Development workspace and coding-agent integration records may be added in a later Development Plane integration phase; they must not be conflated with operational compute jobs or specialist agents.

All records require stable IDs and UTC timestamps. Status fields must use constrained enumerations. Models must reject malformed data rather than silently coerce unsafe values.

## 8. Persistence and audit

SQLite is the initial local store for the Phase 1 foundation. Use parameterised SQL and explicit transactions. Keep database access behind repository classes. Include schema versioning or a migration-ready mechanism. Audit records should capture event type, actor, entity type/ID, timestamp and non-secret structured metadata.

The final deployment must provide durable operational persistence independent of any temporary development workspace. Phase 1's local SQLite choice is a development-stage foundation, not a decision that production operations must run inside Codespaces or on the phone.

## 9. Safety and approvals

Approval is mandatory for:
- Competition submissions
- Paid spending or enabling paid services
- External publication or release
- Protected baseline changes
- Production deployment
- Destructive data operations
- GitHub merges where protection or policy requires human review
- Changes to approved operational provider, compute or security policies

Phase 1 implements approval primitives only; it must not perform these external actions.

## 10. Reliability and continuity

- Bounded retries only.
- Distinguish transient failure, rate limiting, quota exhaustion, authentication failure and provider outage.
- Do not claim exact quota values unless the provider exposes them.
- Persist task state and checkpoints before long-running work.
- On provider or environment failure, pause/reassign only eligible tasks; do not silently discard context.
- Preserve code commit, dependency snapshot, input references, execution configuration and checkpoint metadata.
- If no suitable free provider or environment is available, queue the task.
- Keep development-plane failures separate from operations-plane health. A failed coding workspace must not be reported as an operational compute failure.

## 11. Experiment integrity

Every experiment must record:
- Experiment ID and objective
- Code commit or immutable code reference
- Dataset/version and data hash where feasible
- Dependency specification and resolved environment snapshot
- Configuration and random seed where applicable
- Environment and compute platform
- Start/end time and execution status
- Metrics and raw evidence locations
- Reviewer and verification status

Never combine results from different code versions or materially different environments as if they were one run. Never fabricate benchmark results.

## 12. Security

- Keep development and operational credentials separate.
- Use least-privilege, environment-specific credentials.
- Secrets only in environment variables or approved secret stores.
- .env is gitignored; .env.example contains placeholders only.
- No secret values in logs, test fixtures or handover exports.
- Minimise personal and sensitive data in prompts and archives.
- A coding agent must not automatically inherit operational production credentials.

## 13. Mobile control

An authorised mobile device may be used as a human control interface, not a required compute host. Provide a responsive mobile interface for:
- Development status and review links.
- Operational agent/task status.
- Environment and provider health.
- Approval requests.
- Notifications, blockers and quota warnings.
- Experiment and evidence summaries.

The mobile interface controls the relevant plane through authenticated APIs. Heavy builds, tests and research computation execute in their respective development or operational environments, not by default on the phone.

## 14. Roadmap

1. **Foundation:** domain schemas, configuration, local persistence, audit, approvals and CI.
2. **Operational task lifecycle:** task state, dependencies and approval workflow.
3. **Operational workforce:** specialist registry and queues.
4. **ModelOps:** model gateway, provider health and continuity.
5. **Context continuity:** archive, handover and validation.
6. **Operational execution:** environment registry, capability profiles, dependency compatibility, checkpoints and experiment management.
7. **Mobile operations interface:** responsive monitoring and approvals.
8. **Development Plane integrations:** coding-agent and development-workspace adapters, isolated workspaces, build evidence and controlled release workflow.
9. **Controlled end-to-end pilot:** a cross-domain research pilot research programme.

Each phase requires acceptance evidence and Project Director approval before expanding scope.

## 15. Architectural decision reference

The two-plane separation is recorded in ADR-0002. ADR-0001 remains applicable to the initial local-first software foundation, but does not prescribe the final operational deployment environment.
