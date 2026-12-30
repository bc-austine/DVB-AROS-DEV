# ADR-0005: Phases 2–8 local MVP boundary

- **Status:** Implemented on `feat/phases-2-8-mvp-integration`; Technical Lead review and Project Director decision pending
- **Date:** 18 December 2026
- **Related:** Issue #9, ADR-0001, ADR-0002, ADR-0004, System Architecture §17

## Context

Issue #9 authorised an accelerated, integrated, locally runnable MVP spanning Phases 2–8 from the verified Phase 1 head. The Project Director decision of 18 December 2026 approved the architecture delta and branch approach subject to three mandatory clarifications: test-only approval simulation, additive and version-gated migration that preserves Phase 1 data, and evidence that each phase has executable behaviour rather than placeholder completion.

## Decision

Implement one coherent Operations Plane vertical slice with these boundaries:

1. **Schema migrations are additive and version-gated.** Version 1 databases retain their existing tables, records and behaviour. Version 2 adds the Operations Plane dependency, specialist, evidence, checkpoint and handover structures. Version 3 adds checkpoint-to-handover linkage through the `checkpoint_ids` column. Migrations preserve existing data, reject unsupported future schema versions, and roll back completely when a migration fails. Unsupported or unversioned databases must not receive speculative DDL.
2. **Approval is never inferred.** `TaskOrchestrator` consults `ApprovalService` for a recorded, matching, unexpired decision before enqueue, dispatch and completion. The default verifier denies. The demo and integration fixtures use an explicitly labelled test-only verifier that is not authentication and not a Project Director decision.
3. **Typed, provider-neutral contracts.** A stable specialist identity owns an assignment; worker, coding-agent, quality-gate and compute adapters sit behind protocols. Only deterministic local implementations and zero-side-effect dry runs are provided.
4. **Fail-closed verification.** A task cannot be accepted without passing local evidence. Evidence records store a command description, exit code and output digest, never raw output or secrets. The local command quality gate is hardened under QG-SEC-001 (PR #9): execution is restricted to approved typed command profiles and trusted working-directory roots. Arbitrary caller-supplied command execution is not permitted.
5. **Continuity is durable and bounded.** Checkpoints and handovers persist in SQLite; resume validates code commit and last valid checkpoint. Retry decisions are bounded to retry, one fallback and a terminal state.
6. **Read-only local dashboard.** A CLI renders phases, tasks, blockers, approvals, evidence and checkpoints without printing secrets or raw metadata.
7. **Two-plane separation retained.** CI validates code and reports evidence. No runtime dependency on this development session, Codespaces, OpenCode, Kaggle or Colab is introduced.

Additive enum members (`OPERATIONAL_TASK_EXECUTION`, `EvidenceStatus`, `RetryAction` and additional audit event types) are local implementation details of this increment. No existing enum member or persisted schema semantic was changed except through the explicitly versioned, additive migrations described above.

## Consequences

The MVP demonstrates real local behaviour end to end. Live provider calls, GitHub writes by the runtime, compute provisioning, production authentication, AFNB delivery, hosted dashboard and competition submission remain unimplemented and explicitly deferred. Mocks and dry-run adapters are not represented as live integrations.

The schema history is v1 (Phase 1 baseline), v2 (additive Operations Plane structures), and v3 (additive checkpoint-to-handover linkage). The migration tests are the executable authority for the supported upgrade paths, data preservation, rollback and rejection of unsupported future versions.

This ADR records an implementation boundary, not Phase 1 acceptance, merge approval, release or deployment authority.
