# DVB-AROS CI/CD Architecture and Implementation Specification

**Version:** 1.1  
**Date:** 19 December 2026  
**Status:** Approved amendment for DEV implementation; remaining Operations Plane integration is pending

## 1. Purpose

Define a provider- and device-independent CI/CD system for DVB-AROS. GitHub Actions supplies repository-native automation; AROS remains responsible for task orchestration, approval policy, durable reports, checkpoints and notifications.

CI/CD validates engineering work. It does not replace the AROS task manager, approval manager or Project Director.

## 2. Design principles

- Zero-budget first: use GitHub Actions within the repository's available allowance; do not purchase runners, minutes, add-ons or external services.
- Same checks regardless of whether an implementation agent ran on the HP, Redmi or another authorised environment.
- Least-privilege workflow permissions; read-only by default.
- Pin third-party actions to reviewed immutable commit SHAs before production use.
- No secrets in source, logs, artefacts, task reports or notifications.
- No automatic merge, release publication, external submission or production deployment.
- Fail closed: required acceptance checks must pass before a task is eligible for technical review.
- Reproducible, auditable runs tied to commit SHA, branch, workflow run and task ID where available.

## 3. Responsibilities and boundaries

| Component | Responsibility |
|---|---|
| GitHub Actions | Trigger workflows, install dependencies, run static checks/tests, produce build artefacts and publish workflow status |
| AROS Engineering Manager | Track branches and PRs, associate task IDs, inspect check results and enforce task gates |
| AROS Event/Audit Manager | Persist workflow event summaries and state transitions |
| AROS CRCE | Save checkpoint and recovery state independently of CI |
| AFNB | Notify the Project Director after a durable report/checkpoint exists and relevant CI state is known |
| Project Director | Approve merges, releases, deployments, paid usage and other gated actions |

GitHub Actions is not the primary agent runtime and must not be treated as a substitute for Kaggle/Colab GPU compute.

## 4. Trigger catalogue

| Trigger | Workflow behaviour | Gate |
|---|---|---|
| pull_request opened, synchronised, reopened, ready for review | Run PR validation | Required checks must pass |
| push to feature branches | Run fast validation | Report status; no merge |
| push to main | Run post-merge validation | Main changes must already have been approved/merged |
| workflow_dispatch | Run an authorised manual validation/build | User-initiated; no privileged side effects by default |
| workflow_run completed | AROS event receiver may reconcile workflow outcome | Verify repository, workflow, run and commit identity |
| schedule | Optional periodic dependency/security/health checks | No automatic remediation or upgrades |
| release tag / published release event | Prepare release validation and artefacts | Publishing remains approval-gated |

Avoid using pull_request_target to check out or execute untrusted PR code. Use ordinary pull_request for validation. Isolate any future privileged operation in a separate workflow after trust and approval checks.

## 5. CI stages and quality gates

### Stage A — Static and repository checks
- Validate formatting and lint rules once selected by the project.
- Run type checks if/when the project adopts a type checker.
- Check for accidental .env files, credentials, private keys and generated database files.
- Validate workflow YAML and project configuration.
- Introduce dependency vulnerability checks only after tooling and false-positive policies are defined.

### Stage B — Automated tests
- Install the project in a clean environment.
- Run unit tests and integration tests.
- Use deterministic fixtures and mocked external services.
- Do not require live provider credentials or network calls for the core test suite.
- Publish machine-readable test results where practical.

### Stage C — Build and package validation
- Build a distributable package when packaging is implemented.
- Verify package metadata and installation in a clean environment.
- Store build outputs as workflow artefacts with appropriate retention.

### Stage D — Acceptance evaluation
- Compare workflow results with the task's explicit acceptance criteria.
- AROS records pass/fail/skipped status and links to the run.
- A failed required check blocks the task from READY_FOR_REVIEW or ACCEPTED.
- A passing workflow is evidence, not an approval decision.

## 6. CD stages and release controls

Initial CD scope is continuous delivery, not continuous deployment:
1. Validate the selected commit.
2. Build reproducible artefacts.
3. Generate release notes/provenance metadata.
4. Store artefacts for review.
5. Request Project Director approval.
6. Publish or deploy only through a separately authorised action.

Automatic production deployment is disabled by default. No production environment, cloud host or paid service is assumed in the MVP.

## 7. AROS event integration

The initial integration should be reconciliation-friendly and avoid an unauthenticated public webhook.

Preferred sequence:
1. GitHub Actions completes and records conclusion, run URL, workflow name, event, branch and head SHA.
2. AROS polls or receives a verified event through a future GitHub App/webhook adapter.
3. AROS verifies repository identity, allowed workflow, expected branch, task/commit association and terminal run state.
4. AROS stores an idempotent CI event keyed by repository + workflow run ID + attempt.
5. Task state is recalculated against required checks.
6. AROS creates or updates the completion report and checkpoint.
7. AFNB queues a notification only after the report and checkpoint are durably stored.

Do not trust arbitrary webhook payloads. A future webhook receiver must validate GitHub's signature, reject replay/duplicate deliveries, impose request-size/time limits and acknowledge only after durable queueing. Verify conclusions against GitHub's authoritative workflow-run record.

## 8. Task lifecycle integration

Suggested states:
- DRAFT
- READY
- IN_PROGRESS
- BLOCKED
- VALIDATING
- READY_FOR_REVIEW
- REVISION_REQUIRED
- APPROVED
- COMPLETED
- FAILED
- CANCELLED

Rules:
- Agent claims completion -> VALIDATING, not COMPLETED.
- Required CI checks pass -> eligible for READY_FOR_REVIEW.
- Required CI check fails -> REVISION_REQUIRED or BLOCKED, with failure evidence.
- Best-Chinoziem Austine Chukwuemeka (Technical Lead & Solution Architect) review -> recommendation, not Project Director approval.
- Project Director approval -> APPROVED; completion follows the task's approval policy.
- A CI pass alone must never transition a task to APPROVED.

## 9. Security and permissions

- Workflow permissions must be explicit and minimal.
- Use read-only contents and pull-requests permissions for validation unless justified otherwise.
- Never expose repository secrets to untrusted fork PRs.
- Pin actions to full commit SHAs and review updates.
- Do not run privileged deployment/release steps in the same job that executes untrusted code.
- Do not print environment variables or secret-bearing command output.
- Use GitHub-hosted secrets only for future integrations that genuinely require them.
- Protect the default branch with required PR review and required status checks where repository settings and plan permit. If unavailable, document the limitation and enforce review procedurally.

## 10. Failure handling and reliability

- Distinguish failed, cancelled, timed out, skipped and neutral workflow conclusions.
- Retry only transient failures and keep retries bounded.
- Never treat cancelled/skipped required checks as passed.
- AROS must tolerate duplicate and out-of-order event delivery.
- Persist run IDs and commit SHAs to correlate reruns.
- On CI outage, preserve task/checkpoint state and mark validation unavailable; do not silently bypass the gate.
- AFNB notifications must be deduplicated and include task ID, concise result, run/report link and next required action.

## 11. Initial workflow set

Implement incrementally:
1. .github/workflows/ci.yml: PR and feature-branch push validation, Python test matrix, dependency installation and pytest.
2. .github/workflows/opencode-task.yml: manually dispatched OpenCode engineering execution, isolated publisher, PR/checkpoint publication and always-run outcome reporting. The workflow becomes dispatchable when merged into the repository default branch.
3. Manual build workflow once package/build commands exist.
4. Optional scheduled maintenance only after core CI is stable.

Do not add a workflow that calls commands or test paths which do not yet exist. Inspect the actual project tree and pyproject.toml first. If Phase 1 code is incomplete, implement the workflow alongside the corresponding package/test foundation or label a scaffold as non-blocking.

## 12. Implementation sequence

1. Inspect repository, current branch, package metadata and existing tests.
2. Confirm supported Python versions and exact install/test commands.
3. Add minimal CI workflow with least privilege and no secrets.
4. Validate YAML and run equivalent commands locally.
5. Open a PR and verify GitHub Actions executes on the PR.
6. Configure required status checks and branch protection if available.
7. Add structured CI result model and persistence to AROS.
8. Add GitHub workflow-run reconciliation adapter.
9. Connect validated task transitions to CRCE and AFNB.
10. Add controlled artefact build and release approval workflow.
11. Consider deployment only after a deployment target and security model are explicitly approved.

## 13. Acceptance criteria

- PR and feature-branch pushes trigger the expected validation workflow.
- Workflow uses supported Python versions and exact project install/test commands.
- Workflow permissions are minimal and explicit.
- No secrets are required for core CI.
- Required tests run and results are visible on the PR.
- Failed, cancelled or skipped required checks do not pass the task gate.
- Workflow run is correlated with repository, commit SHA and task ID where available.
- Duplicate events do not create duplicate task transitions or notifications.
- CI success never grants human approval.
- CD artefacts are reviewable; publication/deployment remains approval-gated.
- Implementation report includes workflow run links and actual outcomes.

## 14. Out of scope for the initial MVP

- Paid runners, paid CI services or hosted orchestration.
- Production deployment or automatic public releases.
- GPU/large-scale Kaggle competition execution.
- Automatic merging.
- Secrets passed to untrusted PR workflows.
- CI workflows that bypass platform quotas or approvals.
- Assuming GitHub Actions can keep a local HP runtime alive or notify a device while AROS services are offline.


## 15. Approved amendment — OpenCode development runner

**Authority:** ADR-0006, accepted by the Project Director on 19 December 2026.

The earlier statement that GitHub Actions is not the primary agent runtime is superseded for the **Development Plane only**. GitHub Actions is now the authorised ephemeral execution environment for OpenCode engineering assignments. This does not make GitHub Actions an Operations Plane compute provider and does not replace Kaggle/Colab or other workload-specific compute.

The detailed execution, permission isolation, evidence, CRCE recovery, PR publication, failure reporting and zero-budget requirements are defined in [OpenCode GitHub Actions Runner Architecture](OPENCODE_GITHUB_ACTIONS_RUNNER.md). That specification takes precedence where this document's earlier workflow assumptions differ.

OpenCode executes in a read-only agent job. A separate publisher job creates a DEV feature branch and PR from validated patch artefacts. Independent CI and human review remain mandatory. No automatic merge, release, deployment or PROD promotion is permitted.
