# DVB-AROS System Architecture

**Version:** 1.2  
**Date:** 16 December 2026  
**Status:** Proposed baseline — Project Director approval required

## 1. Purpose

DVB-AROS coordinates AI-assisted research and engineering with persistent task state, traceable evidence, provider-independent specialist identities and human approval gates. The platform is designed to support managed research programmes across different domains and research objectives.

A foundational distinction governs this architecture: **building DVB-AROS and running DVB-AROS are separate lifecycles**. Development tools and workspaces must not dictate or become runtime dependencies of the Operations Plane.

## 2. Governance

| Role | Responsibility |
|---|---|
| Project Director | Strategy, priorities, budget, baseline approval, releases and external submissions |
| Best-Chinoziem Austine Chukwuemeka (Technical Lead & Solution Architect) | Architecture, specifications, technical review, QA and release recommendations |
| Coding agents | Bounded implementation, test execution and implementation reporting |
| GitHub | Versioned source, issues/PRs, decisions, evidence and releases |

OpenCode, Aider or another authorised coding agent may be selected for development. None has approval authority. A coding agent must not infer approval from silence; approval-required operations fail closed.

## 3. Foundational separation: two planes

### 3.1 Development Plane — building DVB-AROS

The Development Plane creates, tests, maintains and releases the DVB-AROS software. It includes:
- Human development control from an authorised mobile or desktop device.
- Replaceable workspaces, such as a local workstation, GitHub Codespaces or another suitable environment.
- Replaceable coding agents, such as OpenCode, Aider and other supported tools.
- Development runtimes, compilers, package managers, test tools and CI.
- Git branches, pull requests, code review, build artefacts and release preparation.

Development environments and coding agents are tools used to produce DVB-AROS. They are not operational execution environments or the operational AI workforce.

### 3.2 Operations Plane — running DVB-AROS

The Operations Plane runs the deployed DVB-AROS application and coordinates its workloads. It includes:
- The deployed Orchestrator and durable operational state.
- Specialist workforce identities, instructions, queues and task histories.
- Model/provider adapters and model health/usage monitoring.
- Coding-agent adapters for authorised operational software-development tasks, where enabled.
- Execution-environment adapters for authorised compute platforms such as Kaggle and Colab.
- Operational dependency and compatibility management.
- Task dependencies, checkpoints, experiment records, audit events, notifications, approvals and reporting.
- The mobile operations interface used from an authorised device.

Normal Operations Plane operation must not require a Development Plane workspace to remain online. Operational findings may create development issues, but must not silently modify production code.

### 3.3 Plane independence and controlled interaction

The planes have separate lifecycles, release/version states, runtime configurations, dependency manifests, credentials, permission scopes, environment registries, health monitoring, logs, quotas and failure handling.

They interact through explicit versioned artefacts and approved interfaces:
1. Development produces a versioned release artefact.
2. Tests and acceptance evidence accompany the artefact.
3. The Project Director authorises deployment or upgrade where required.
4. Operations records the deployed version and can roll back to an approved prior version.
5. Operational findings may create development issues, but do not silently modify operational code.

### 3.4 Development dependency management

Development dependencies include language runtimes, package managers, compilers, linters, test frameworks, build tools and development-only libraries. They are specified and locked for reproducible builds. They are not automatically installed in operational compute environments.

### 3.5 Operational dependency management

Operational dependency management is separate from development dependency management. For each workload it records:
- Required language/runtime and version constraints.
- Required packages and version constraints or lockfile.
- System libraries and external binaries.
- Model SDKs, model artefacts and tokenisers where relevant.
- Hardware requirements, including accelerator type, memory and driver/runtime compatibility.
- Platform-specific setup instructions and restrictions.
- Package hashes, source and licence metadata where practical.

Before execution, the manager profiles the target environment, evaluates compatibility and installs only workload-required dependencies where permitted. It records the resolved environment snapshot with the run. It must not assume every platform permits arbitrary installation or persistent caching.

## 4. Architectural principles

- Zero-budget first; no paid services or silent upgrades.
- Local-first Phase 1 foundation; no server is required for Phase 1.
- Provider-independent model gateway and notification delivery.
- Persistent specialist identity separate from the underlying model or coding tool.
- SQLite initially, behind repository boundaries to permit later migration.
- Explicit task dependencies, checkpoints, retries and handovers.
- Independent verification and immutable audit history where practical.
- Notifications are review signals, never approval decisions.
- No platform quota circumvention or unauthorised automation.
- Development-plane failures and Operations-plane failures must be distinguishable.

## 5. Logical Operations Plane components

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
11. **Operational Dependency Manager:** checks workload runtime dependencies against the selected environment.
12. **Experiment Registry:** versioned specifications, code references, datasets, metrics and evidence.
13. **Agent Feedback and Notification Bridge (AFNB):** converts verified task/phase outcomes and approval/blocker events into durable, deduplicated notification events; delivers them through replaceable channels and preserves delivery state.
14. **Dashboard/Reporting:** status, approvals, blockers, quota warnings, notification health and project reports.

Only local data models and foundation primitives are in Phase 1. AFNB and the other integrations are later increments and must not be pulled into Phase 1 implementation.

## 6. Specialist roles

- Algorithm Researcher
- Compiler Engineer
- Data Scientist
- Verification Engineer
- Research Analyst
- Performance Engineer

A specialist has a stable ID, role, instructions, status, task queue, history, model assignment and handover record. Changing its underlying model or execution provider must not create a new specialist identity.

## 7. Operational execution environments

Kaggle, Colab and other authorised compute platforms are operational execution targets. The Operations Plane selects them according to workload requirements, platform rules, available capacity, quotas and compatibility. GitHub Actions may support CI and lightweight jobs but is not assumed to provide GPU research capacity.

Environment switching must preserve task identity, code version, input/data references, dependency specification, configuration and checkpoint/evidence state. A task resumes only when the target environment passes compatibility checks. If in-memory state cannot be migrated, the task restarts from its last valid checkpoint. Never imply seamless migration where it is not technically possible.

No account rotation or quota circumvention is permitted. If no suitable free environment is available, queue or pause the task and notify the Project Director.

## 8. Phase 1 technology choices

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

## 9. Core data contracts

The Phase 1 foundation should define validated models for:
- Specialist agent and model-provider configuration.
- Task and task dependency.
- Approval request and approval decision.
- Provider/quota health event.
- Context handover package.
- Experiment specification and result.
- Operational execution environment and capability profile (foundational metadata only).
- Workload dependency specification and resolved environment snapshot (foundational metadata only).
- Compute job/checkpoint.
- Audit event.

Development workspace and coding-agent integration records may be added in a later Development Plane integration phase; they must not be conflated with operational compute jobs or specialist agents. All records require stable IDs and UTC timestamps. Status fields must use constrained enumerations. Models must reject malformed data rather than silently coerce unsafe values.

Future task-notification work will add a provider-neutral notification event, delivery attempt and outbox record. Do not add live notification credentials or network calls to the Phase 1 domain foundation.

## 10. Persistence and audit

SQLite is the initial local store for the Phase 1 foundation. Use parameterised SQL and explicit transactions. Keep database access behind repository classes. Include schema versioning or a migration-ready mechanism. Audit records should capture event type, actor, entity type/ID, timestamp and non-secret structured metadata.

The final deployment must provide durable operational persistence independent of any temporary development workspace. AFNB will use a durable outbox so task completion is not coupled to notification network availability. Event creation and completion evidence must be persisted before delivery is attempted.

## 11. Safety and approvals

Approval is mandatory for:
- Competition submissions.
- Paid spending or enabling paid services.
- External publication or release.
- Protected baseline changes.
- Production deployment.
- Destructive data operations.
- GitHub merges where protection or policy requires human review.
- Changes to approved operational provider, compute or security policies.

Phase 1 implements approval primitives only; it must not perform these external actions. A push notification, notification tap or Best-Chinoziem Austine Chukwuemeka (Technical Lead & Solution Architect) review prompt must never be treated as approval.

## 12. Reliability and continuity

- Bounded retries only.
- Distinguish transient failure, rate limiting, quota exhaustion, authentication failure and provider outage.
- Do not claim exact quota values unless the provider exposes them.
- Persist task state and checkpoints before long-running work.
- On provider or environment failure, pause/reassign only eligible tasks; do not silently discard context.
- Preserve code commit, dependency snapshot, input references, execution configuration and checkpoint metadata.
- If no suitable free provider or environment is available, queue the task.
- Notification delivery uses a persistent outbox, deduplication and bounded retries.
- Distinguish provider acceptance from confirmed handset delivery.
- If the local runtime is offline, retain pending notification events until it resumes; do not promise immediate delivery.

## 13. Experiment integrity

Every experiment must record its ID/objective, code commit, dataset/version and hash where feasible, dependency specification and resolved environment snapshot, configuration and seed where applicable, environment/compute platform, start/end time, execution status, metrics/evidence locations, and reviewer/verification status.

Never combine results from different code versions or materially different environments as if they were one run. Never fabricate benchmark results.

## 14. Security

- Keep development and operational credentials separate.
- Use least-privilege, environment-specific credentials.
- Secrets only in environment variables or approved secret stores.
- .env is gitignored; .env.example contains placeholders only.
- No secret values in logs, test fixtures or handover exports.
- Minimise personal and sensitive data in prompts and archives.
- Push notifications contain only minimal, non-sensitive metadata and links to access-controlled GitHub records.
- Notification topics and access tokens are secrets and must never be committed.
- A coding agent must not automatically inherit operational production credentials.

## 15. Mobile control

An authorised mobile device may be used as a human control interface, not a required compute host. A responsive mobile interface should provide development status and review links, operational task/agent status, environment/provider health, approval requests, notifications, blockers, quota warnings and experiment/evidence summaries. Heavy builds, tests and research computation execute in their respective environments, not by default on the phone.

## 16. CI/CD and event-driven engineering

GitHub Actions is the repository CI engine. Pull requests and feature-branch pushes trigger validation; main-branch pushes trigger post-merge validation; manual dispatch supports explicitly requested builds. Scheduled maintenance is optional and must not silently upgrade dependencies.

CI validates code and reports evidence. AROS reconciles workflow outcomes against task IDs, commit SHAs and acceptance criteria. Required checks must pass before a task is eligible for review. CI success never grants human approval.

Initial CD is continuous delivery of reviewable build artefacts. Automatic merges, public releases and production deployment remain disabled unless separately authorised. The detailed trigger catalogue, quality gates, security rules, event integration and acceptance criteria are in [CI/CD Architecture](CI_CD_ARCHITECTURE.md).

## 17. Roadmap

1. **Foundation:** domain schemas, configuration, local persistence, audit, approvals and CI.
2. **Operational task lifecycle:** task state, dependencies and approval workflow.
3. **Operational workforce:** specialist registry and queues.
4. **ModelOps:** model gateway, provider health and continuity.
5. **Context continuity:** archive, handover and validation.
6. **Operational execution:** environment registry, capability profiles, dependency compatibility, checkpoints and experiment management.
7. **Mobile operations interface:** responsive monitoring and approvals.
8. **Development Plane integrations:** coding-agent and development-workspace adapters, isolated workspaces, build evidence and controlled release workflow.
9. **AFNB:** durable outbox, ntfy Android push MVP, delivery retries and review prompts.
10. **Engineering event reconciliation:** GitHub workflow status and branch/PR traceability.
11. **Controlled end-to-end pilot:** a cross-domain research pilot research programme.

Each phase requires acceptance evidence and Project Director approval before expanding scope.

## 18. Architectural decision reference

The two-plane separation is recorded in ADR-0002. ADR-0001 remains applicable to the initial local-first software foundation, but does not prescribe the final operational deployment environment. ADR-0003 records the GitHub Actions CI/CD decision. ADR-0005 records the Phases 2–8 local MVP boundary.

## 19. Phases 2–8 local MVP increment

The authorised increment adds a deterministic local vertical slice: an orchestrator with durable task queue and dependency checks, a stable specialist workforce with mock workers, provider-independent coding-agent and compute dry-run adapters, a local quality gate with non-secret evidence, checkpoint/handover continuity with bounded retries, and a read-only CLI dashboard. SQLite schema version 2 is additive and version-gated against the verified Phase 1 baseline.

All approval decisions used by the local demonstration come from an explicitly labelled test-only verifier fixture. Production wiring remains fail-closed. No live provider, GitHub write, compute provisioning, authentication, credential, deployment or external submission capability is included. The detailed boundary and limitations are in ADR-0005.
