# PR #18 Completion Report — Dispatch Approval Ordering

## Executive Summary

This increment closes an approval-ordering defect in TaskOrchestrator.dispatch. Previously, dependency checks ran before dispatch approval was validated. When dependencies were unmet, an unauthorised caller could cause a READY task to transition to BLOCKED, while the approval-denial audit event was not recorded.

Dispatch now validates the matching recorded approval before dependency evaluation. Unauthorised requests fail closed without changing task state or evaluating dependencies.

## Objectives and Scope

The objective is to ensure that no dispatch-related state mutation or dependency evaluation occurs before the caller has a matching recorded approval.

In scope:
- Move dispatch approval validation ahead of dependency checks.
- Add a regression test for an unauthorised dispatch attempt against a task with unmet dependencies.
- Verify the task remains READY and the denial is audited.

Out of scope: schema changes, external providers, remote compute, authentication implementation, workflow changes, deployment, release and PROD.

## Requirements Addressed

- A dispatch attempt must have a matching recorded approval before dispatch processing continues.
- An unauthorised request must not mutate task status.
- A denied gated action must produce a GATED_ACTION_DENIED audit event.
- Dependency checks must not run for an unauthorised dispatch.
- Authorised dispatches with unmet dependencies must retain the existing BLOCKED behaviour.

## Implementation Details

TaskOrchestrator.dispatch now calls the existing approval requirement before TaskDependencyService.check. The approval service continues to record GATED_ACTION_ALLOWED or GATED_ACTION_DENIED using the existing audit contract. The dependency blocker transition is unchanged and is reachable only after approval succeeds.

The regression test creates approved fixture tasks with an unmet prerequisite, then attempts dispatch using a mismatched request ID. It asserts that the attempt raises ApprovalRequiredError, the task remains READY, a denial audit event is present, and no dependency-check audit event was recorded for that task.

## Files Changed

- src/dvbaros/services/orchestrator.py
- tests/unit/test_orchestrator.py
- documentation/implementation/pr-reports/PR-18-completion-report.md

## Architecture and Design Decisions

Approval is the authorisation boundary for operational task execution. Dependency evaluation may lead to a persisted task-state transition, so it must occur only after the authorisation boundary has succeeded. This preserves the existing fail-closed design and avoids adding a second denial mechanism or changing audit event schemas.

## Tests Executed

A regression test was added for an unauthorised dispatch request where the target task has an unmet hard dependency. It checks the exception, persisted task state, denial audit event and absence of a dependency-check event.

No local test execution is claimed. GitHub Actions is the verification environment for this repository change.

## Test Results

The regression test is expected to fail against the previous ordering because the task would be moved to BLOCKED and TaskBlockedError would be raised before approval validation. It is expected to pass with the corrected ordering.

The full existing test suite and Python compilation checks must pass in GitHub Actions before this PR is considered technically verified. Results will be recorded from actual workflow evidence.

## Static Analysis and Quality Checks

The repository CI workflow compiles src, tests and scripts, validates the OpenCode workflow YAML, and runs pytest on Python 3.11, 3.12 and 3.13. These checks are expected to run against the pull-request merge ref. No separate linter or type checker is configured for this increment.

## Security and Secrets Checks

No credentials, tokens, passwords, private keys, network calls, subprocess execution or new dependencies were introduced. The change strengthens the existing approval boundary and does not grant additional permissions. Test-only approval fixtures remain confined to tests and are not real Project Director authentication.

## CI/CD Evidence

Pull request #18 targets feat/phases-2-8-mvp-integration. Source and regression-test commits are present on fix/authorise-dispatch-before-blocking. CI evidence is pending and will be recorded after the workflow run completes.

## Known Limitations

This correction protects the dispatch path. It does not introduce real identity authentication or change the test-only verifier used by the deterministic MVP harness. Production authority verification remains a separate, explicitly deferred integration.

## Outstanding Issues and Blockers

1. Confirm the new regression test and full suite pass in GitHub Actions.
2. Confirm Python 3.11, 3.12 and 3.13 jobs pass.
3. Complete independent review of approval and audit ordering.
4. Obtain explicit Project Director approval before any merge.

## Deviations from the Approved Task

No material scope deviation. The change is limited to dispatch approval ordering and its regression test. No rate-limit investigation was performed because development is continuing unless the issue recurs.

## Handover and Recommended Next Steps

Inspect the pull-request CI results and review the state-preservation and audit assertions. After verification, continue with the remaining MVP evaluation findings as separately scoped corrections. If an OpenCode rate-limit failure recurs during development, pause that affected operation and investigate the actual response.

## Approval Required

PR #18 is draft and unmerged. No merge, approval, release, deployment or promotion is requested or authorised. PR #7 and PR #13 remain untouched and unmerged. PROD remains untouched.
