# DVB-AROS System Architecture

**Version:** 1.1  
**Date:** 16 December 2026  
**Status:** Proposed baseline — Project Director approval required

## 1. Purpose
DVB-AROS coordinates AI-assisted research and engineering with persistent task state, traceable evidence, provider-independent specialist identities and human approval gates. The platform is designed to support managed research programmes across different domains and research objectives.

## 2. Governance

| Role | Responsibility |
|---|---|
| Project Director | Strategy, priorities, budget, baseline approval, releases and external submissions |
| Technical Lead | Architecture, specifications, technical review, QA and release recommendations |
| OpenCode | Bounded implementation, test execution and implementation reporting |
| GitHub | Versioned source, issues/PRs, decisions, evidence and releases |

OpenCode must not infer approval from silence. Approval-required operations fail closed.

## 3. Architectural principles
- Zero-budget first; no paid services or silent upgrades.
- Local-first MVP; no server is required for Phase 1.
- Provider-independent model gateway and notification delivery.
- Persistent specialist identity separate from the underlying model.
- SQLite initially, with repository boundaries to permit later migration.
- Explicit task dependencies, checkpoints, retries and handovers.
- Independent verification and immutable audit history where practical.
- Notifications are review signals, never approval decisions.
- No platform quota circumvention or unauthorised automation.

## 4. Logical components
1. **Core Orchestrator:** later coordinates tasks and specialist agents.
2. **Task Manager:** task lifecycle, ownership, priorities and acceptance criteria.
3. **Dependency Manager:** dependency graph, blockers and reassignment eligibility.
4. **Approval Manager:** records approval requests and decisions; denies gated actions without approval.
5. **Event/Audit Manager:** records state changes and actor/action/time metadata.
6. **Workforce Manager:** specialist identities, role instructions, queues and KPIs.
7. **Model Gateway/ModelOps:** provider adapters, health, bounded retries and model replacement.
8. **Context/Handover Manager:** task context, decisions, artefacts and continuity validation.
9. **Engineering Manager:** Git branches, PRs, checks and release workflow.
10. **Compute Resource Manager:** authorised Kaggle, Colab and other compute job coordination.
11. **Experiment Registry:** versioned specifications, code references, datasets, metrics and evidence.
12. **Agent Feedback and Notification Bridge (AFNB):** converts verified task/phase outcomes and approval/blocker events into durable, deduplicated notification events; delivers them through replaceable channels and preserves delivery state.
13. **Dashboard/Reporting:** status, approvals, blockers, quota warnings, notification health and project reports.

Only local data models and foundation primitives are in Phase 1. AFNB is a later increment and must not be pulled into Phase 1 implementation.

## 5. Specialist roles
- Algorithm Researcher
- Compiler Engineer
- Data Scientist
- Verification Engineer
- Research Analyst
- Performance Engineer

A specialist has a stable ID, role, instructions, status, task queue, history, model assignment and handover record. Changing its model must not create a new specialist identity.

## 6. Phase 1 technology choices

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
The foundation should define validated models for agent and model-provider configuration; tasks and dependencies; approval requests and decisions; provider/quota health events; handover packages; experiment specifications/results; compute jobs/checkpoints; and audit events.

Future task-notification work will add a provider-neutral notification event, delivery attempt and outbox record. Do not add live notification credentials or network calls to the Phase 1 domain foundation. All records require stable IDs and UTC timestamps. Status fields must use constrained enumerations. Models must reject malformed data rather than silently coerce unsafe values.

## 8. Persistence and audit
SQLite is the initial local store. Use parameterised SQL and explicit transactions. Keep database access behind repository classes. Include schema versioning or a migration-ready mechanism. Audit records should capture event type, actor, entity type/ID, timestamp and non-secret structured metadata.

AFNB will use a durable outbox so task completion is not coupled to notification network availability. Event creation and completion evidence must be persisted before delivery is attempted.

## 9. Safety and approvals
Approval is mandatory for competition submissions, paid spending or enabling paid services, external publication or release, protected baseline changes, production deployment, destructive data operations, and GitHub merges where protection or policy requires human review.

Phase 1 implements approval primitives only; it must not perform these external actions. A push notification, notification tap or the Technical Lead review prompt must never be treated as approval.

## 10. Reliability
- Bounded retries only.
- Distinguish transient failure, rate limiting, quota exhaustion, authentication failure and provider outage.
- Do not claim exact quota values unless the provider exposes them.
- Persist task state and checkpoints before long-running work.
- On provider failure, pause/reassign only eligible tasks; do not silently discard context.
- If no suitable free provider is available, queue the task.
- Notification delivery uses a persistent outbox, deduplication and bounded retries.
- Distinguish provider acceptance from confirmed handset delivery.
- If the local runtime is offline, retain pending notification events until it resumes; do not promise immediate delivery.

## 11. Compute
Kaggle, Colab and GitHub Actions are separate execution environments. GitHub Actions is suitable for CI and lightweight jobs, not assumed GPU research. Do not rotate accounts or bypass limits. Compute adapters begin as interfaces/stubs until platform-specific authorised workflows are designed.

## 12. Experiment integrity
Every experiment must record its ID/objective, code commit, dataset/version and hash where feasible, configuration and seed where applicable, environment/compute platform, start/end time, execution status, metrics/evidence locations, and reviewer/verification status. Never combine results from different code versions as if they were one run. Never fabricate benchmark results.

## 13. Security
- Secrets only in environment variables or approved secret stores.
- `.env` is gitignored; `.env.example` contains placeholders only.
- Least-privilege GitHub permissions.
- No secret values in logs, test fixtures or handover exports.
- Minimise personal and sensitive data in prompts and archives.
- Push notifications contain only minimal, non-sensitive metadata and links to access-controlled GitHub records.
- Notification topics and access tokens are secrets and must never be committed.

## 14. CI/CD and event-driven engineering

GitHub Actions is the repository CI engine. Pull requests and feature-branch pushes trigger validation; main-branch pushes trigger post-merge validation; manual dispatch supports explicitly requested builds. Scheduled maintenance is optional and must not silently upgrade dependencies.

CI validates code and reports evidence. AROS reconciles workflow outcomes against task IDs, commit SHAs and acceptance criteria. Required checks must pass before a task is eligible for review. CI success never grants human approval.

Initial CD is continuous delivery of reviewable build artefacts. Automatic merges, public releases and production deployment remain disabled unless separately authorised.

The detailed trigger catalogue, quality gates, security rules, event integration and acceptance criteria are in [CI/CD Architecture](CI_CD_ARCHITECTURE.md).

## 15. Roadmap

1. Foundation: schemas, configuration, local persistence, audit, tests and GitHub Actions CI.
2. Task lifecycle and approval workflow, including CI-backed validation states.
3. Specialist registry and queues.
4. Model gateway and provider health.
5. Context archive, checkpoint and handover.
6. Engineering event reconciliation, GitHub workflow status and branch/PR traceability.
7. Agent Feedback and Notification Bridge: durable outbox, ntfy Android push MVP, delivery retries and review prompts.
8. Experiment and compute management.
9. Dashboard and GitHub reporting.
10. Controlled end-to-end pilot for a cross-domain research pilot research.

Each phase requires acceptance evidence and Project Director approval before expanding scope.
