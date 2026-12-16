# DVB-AROS System Architecture

**Version:** 1.0  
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
- Provider-independent model gateway.
- Persistent specialist identity separate from the underlying model.
- SQLite initially, with repository boundaries to permit later migration.
- Explicit task dependencies, checkpoints, retries and handovers.
- Independent verification and immutable audit history where practical.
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
12. **Dashboard/Reporting:** status, approvals, blockers, quota warnings and project reports.

Only the local data models and foundation primitives are in Phase 1.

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

The foundation should define validated models for:
- Agent and model-provider configuration
- Task and task dependency
- Approval request and approval decision
- Quota/provider health event
- Context handover package
- Experiment specification and result
- Compute job and checkpoint
- Audit event

All records require stable IDs and UTC timestamps. Status fields must use constrained enumerations. Models must reject malformed data rather than silently coerce unsafe values.

## 8. Persistence and audit

SQLite is the initial local store. Use parameterised SQL and explicit transactions. Keep database access behind repository classes. Include schema versioning or a migration-ready mechanism. Audit records should capture event type, actor, entity type/ID, timestamp and non-secret structured metadata.

## 9. Safety and approvals

Approval is mandatory for:
- Competition submissions
- Paid spending or enabling paid services
- External publication or release
- Protected baseline changes
- Production deployment
- Destructive data operations
- GitHub merges where protection or policy requires human review

Phase 1 implements approval primitives only; it must not perform these external actions.

## 10. Reliability

- Bounded retries only.
- Distinguish transient failure, rate limiting, quota exhaustion, authentication failure and provider outage.
- Do not claim exact quota values unless the provider exposes them.
- Persist task state and checkpoints before long-running work.
- On provider failure, pause/reassign only eligible tasks; do not silently discard context.
- If no suitable free provider is available, queue the task.

## 11. Compute

Kaggle, Colab and GitHub Actions are separate execution environments. GitHub Actions is suitable for CI and lightweight jobs, not assumed GPU research. Do not rotate accounts or bypass limits. Compute adapters begin as interfaces/stubs until platform-specific authorised workflows are designed.

## 12. Experiment integrity

Every experiment must record:
- Experiment ID and objective
- Code commit or immutable code reference
- Dataset/version and data hash where feasible
- Configuration and random seed where applicable
- Environment and compute platform
- Start/end time and execution status
- Metrics and raw evidence locations
- Reviewer and verification status

Never combine results from different code versions as if they were one run. Never fabricate benchmark results.

## 13. Security

- Secrets only in environment variables or approved secret stores.
- `.env` is gitignored; `.env.example` contains placeholders only.
- Least-privilege GitHub permissions.
- No secret values in logs, test fixtures or handover exports.
- Minimise personal and sensitive data in prompts and archives.

## 14. CI/CD and event-driven engineering

GitHub Actions is the repository CI engine. Pull requests and feature-branch pushes trigger validation; main-branch pushes trigger post-merge validation; manual dispatch supports explicitly requested builds. Scheduled maintenance is optional and must not silently upgrade dependencies.

CI validates code and reports evidence. AROS reconciles workflow outcomes against task IDs, commit SHAs and acceptance criteria. Required checks must pass before a task is eligible for review. CI success never grants human approval.

Initial CD is continuous delivery of reviewable build artefacts. Automatic merges, public releases and production deployment remain disabled unless separately authorised.

The detailed design, trigger catalogue, quality gates, security rules, event integration and acceptance criteria are in [CI/CD Architecture](CI_CD_ARCHITECTURE.md).

## 15. Roadmap

1. Foundation: schemas, configuration, local persistence, audit, tests and GitHub Actions CI.
2. Task lifecycle and approval workflow, including CI-backed validation states.
3. Specialist registry and queues.
4. Model gateway and provider health.
5. Context archive and handover, including CRCE.
6. Engineering event reconciliation, GitHub workflow status and branch/PR traceability.
7. AFNB notifications after durable reports and checkpoints.
8. Experiment and compute management.
9. Dashboard and GitHub reporting.
10. Controlled end-to-end pilot for a cross-domain research pilot research.

Each phase requires acceptance evidence and Project Director approval before expanding scope.
