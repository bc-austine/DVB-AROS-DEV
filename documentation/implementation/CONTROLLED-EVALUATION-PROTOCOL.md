# DVB-AROS Local MVP — Controlled Evaluation Protocol

**Status:** Evaluation protocol for the formally accepted local deterministic MVP  
**Decision authority:** Project Director  
**Environment:** Local DEV evaluation only  
**Production:** Explicitly out of scope; PROD must remain untouched

## 1. Purpose

Verify that the accepted deterministic MVP behaves reliably in a controlled local environment and collect reproducible evidence for defects, limitations and follow-on work. This protocol does not expand the accepted MVP scope.

## 2. Non-negotiable controls

- Do not merge any pull request or branch to `main`.
- Do not create a release, deploy, promote across accounts or alter PROD.
- Do not use production credentials, production datasets or live customer information.
- Use synthetic or test data only.
- Keep coding-agent and compute adapters in dry-run mode.
- Do not dispatch OpenCode against `feat/phases-2-8-mvp-integration` while its wildcard shell permissions diverge from the exact-command policy proposed in PR #7.
- Keep PR #7 open and untouched. No PR approval or merge is implied by this protocol.
- Use free local tooling only. Do not incur charges or activate paid services.
- Stop and report if a test attempts an external write, requests a paid resource, accesses production, or exceeds the approved local scope.

## 3. Baseline and workspace preparation

1. Record the exact integration-branch commit SHA used for the evaluation. The acceptance package was based on integration commit `bc3066f31465756139bb0fa9bdaf4852ebea3a9f`; verify the branch head before checkout and record any difference.
2. Use a separate local working directory and a clean Git worktree. Do not reuse a workspace containing unrelated changes.
3. Confirm the active branch and remote before running commands. The active evaluation branch must be `feat/phases-2-8-mvp-integration`; never switch to or write to `main`.
4. Inspect the documented setup instructions and dependency lock/pinning files before installing anything.
5. Prefer an existing local Python environment or free system packages. Do not install globally or run commands that modify unrelated projects.
6. Record OS, Python version, commit SHA, dependency installation outcome and workspace path in the evaluation log.

## 4. Evaluation work packages

### EV-01 — Baseline integrity
- Confirm clean worktree and expected branch/commit.
- Confirm no production credentials or live service configuration are present.
- Confirm the adapters are configured for dry-run behaviour.
- Evidence: command outputs and environment summary with secrets redacted.

### EV-02 — Automated regression
- Run the repository's documented test command.
- Where locally available, run the supported Python versions 3.11, 3.12 and 3.13 in separate isolated environments.
- Record exact commands, exit codes, pass/fail/skip counts and logs.
- Do not claim matrix coverage for a runtime that was not actually run.

### EV-03 — Deterministic end-to-end demonstration
- Run the documented local MVP demonstration.
- Verify dependency-aware task lifecycle, specialist registration/assignment, dry-run coding-agent and compute adapters, approved quality-gate evidence, checkpoint persistence/reopen/restore, dashboard visibility and unauthorised-action rejection.
- Evidence: demo output and relevant test/audit records.

### EV-04 — Governance and negative-path checks
- Verify unauthorised task enqueue is rejected and audited.
- Verify quality-gate commands remain restricted to approved typed profiles and trusted working-directory roots.
- Verify approval expiry and invalid decision/principal handling fail safely.
- Verify checkpoint, handover and audit persistence remain transactionally consistent under the existing tests.
- Do not attempt destructive or production-targeted tests.

### EV-05 — Usability and operational observation
- Inspect the local read-only dashboard for task, approval, evidence, checkpoint and audit visibility.
- Record confusing states, missing information, setup friction and recovery steps.
- Do not treat the test-only Project Director verifier as real authentication.

## 5. Defect classification

- **Blocker:** violates isolation, governance, data integrity or causes an unsafe external/production action. Stop evaluation immediately.
- **Critical:** core task, approval, audit, quality-gate or checkpoint behaviour is unusable or unsafe.
- **Major:** a required local MVP capability fails or produces materially misleading state.
- **Minor:** usability, documentation or non-blocking reliability issue.
- **Observation:** limitation already documented or enhancement outside accepted MVP scope.

Every defect must include an ID, environment/commit, reproduction steps, expected and actual behaviour, severity, logs/evidence and a proposed disposition. Redact secrets and personal data.

## 6. Evidence and reporting

Maintain an evaluation record containing:
- Evaluation ID and date.
- Evaluator and environment.
- Exact commit SHA and branch.
- Commands and test results.
- Work-package status: passed, failed, blocked or not run.
- Defect register with evidence references.
- Deviations from this protocol.
- Final recommendation: continue controlled evaluation, remediate, or close evaluation.

Do not edit application code in the evaluation workspace as an unrecorded test fix. Defects requiring code changes must be raised as separately scoped work on a dedicated branch, reviewed and tested independently. No PR approval or merge is authorised by this protocol.

## 7. Exit criteria

The evaluation can be recommended complete when:
- Baseline integrity is confirmed.
- Regression and deterministic demo results are recorded.
- Governance and negative-path checks are evidenced.
- Dashboard and usability observations are recorded.
- All blockers and critical defects are resolved or explicitly accepted by the Project Director.
- A final evaluation report states limitations and recommends the next safe development increment.

Completion of this protocol does not grant production readiness, merge, release, deployment, cross-account promotion or PROD authority.
