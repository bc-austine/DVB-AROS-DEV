# PR #20 Completion Report — Combined MVP Hardening Validation

## Executive Summary

This pull request combines three independently developed MVP hardening corrections on one isolated branch so that their interactions can be tested against the same integration baseline. The corrections address false cycle detection in shared-prerequisite graphs, approval ordering during task dispatch, and stale quality-gate evidence during task acceptance. The combined change also makes evidence ordering deterministic when timestamps are identical.

## Objectives and Scope

The objective is to verify that all three corrections coexist without regression. The change is limited to the local deterministic MVP in the DEV repository.

In scope:
- Correct iterative dependency cycle detection for valid DAGs with shared prerequisites.
- Require recorded dispatch approval before dependency checks can cause state transitions.
- Require the latest quality-gate evidence to have PASSED status.
- Use insertion order to break equal evidence timestamps.
- Run the combined GitHub Actions test suite on Python 3.11, 3.12 and 3.13.

Out of scope: OpenCode live inference, model-provider requests, authentication integrations, schema migrations, PROD, deployment, release and paid services.

## Requirements Addressed

- Shared prerequisites in a valid directed acyclic graph must not be reported as a cycle.
- A true back-edge to a node on the active DFS path must still be detected as a cycle.
- An unauthorised dispatch must not change a READY task to BLOCKED or trigger dependency evaluation.
- Denied dispatch attempts must produce the existing gated-action denial audit event.
- Task acceptance must be based on the latest quality-gate record, not an older passing record hidden by status filtering.
- When quality-gate records share a timestamp, the later inserted record must be treated as the latest.
- The implementation must remain local, deterministic and free of new paid or external dependencies.

## Implementation Details

The dependency service now uses iterative depth-first traversal with separate active and completed node sets. Only a revisit to a node on the active traversal path is considered a cycle; revisiting a fully explored node is allowed.

The orchestrator now validates dispatch approval before checking dependencies. This prevents an unauthorised caller from triggering a BLOCKED state transition before the approval denial is recorded.

For acceptance, the orchestrator retrieves the latest quality-gate record without filtering by status, then explicitly requires PASSED. The evidence repository orders records by captured_at descending and SQLite rowid descending as a tie-breaker. This preserves insertion order for records with identical timestamps without changing the database schema.

## Files Changed

- src/dvbaros/services/task_dependencies.py
- src/dvbaros/services/orchestrator.py
- src/dvbaros/persistence/evidence_repository.py
- tests/unit/test_orchestrator.py
- documentation/implementation/pr-reports/PR-20-completion-report.md

## Architecture and Design Decisions

The corrections preserve the existing service boundaries and persistence model. Cycle detection remains iterative and linear in the reachable graph. Dispatch continues to use the existing approval service and audit event contract. Evidence remains append-only and uses SQLite's built-in rowid as a deterministic tie-breaker. No schema migration, new dependency, external API or provider integration is introduced.

## Tests Executed

Three regression tests are included in the combined test suite:
1. A diamond-shaped dependency graph with a shared prerequisite is not classified as cyclic.
2. An unauthorised dispatch against a task with an unmet prerequisite leaves the task READY, records GATED_ACTION_DENIED and does not record a dependency check for that task.
3. A newer failed quality-gate record with the same timestamp as an older passing record prevents acceptance.

The existing lifecycle and other repository tests remain in the same suite. GitHub Actions is the authoritative verification environment for this combined pull request.

## Test Results

The first combined workflow attempt exposed a report-path validation issue, not a Python test failure. The canonical report filename was then added. The next run exposed the validator's required section-heading contract, so this report has been expanded to include all required sections.

The current combined Python test jobs are still running. No passing combined test count is claimed until all three Python versions complete successfully. The separate PRs #17, #18 and #19 previously passed their own CI runs, but those results do not replace this combined validation.

## Static Analysis and Quality Checks

The repository CI workflow performs Python source compilation, OpenCode workflow YAML validation and the deterministic pytest suite on Python 3.11, 3.12 and 3.13. The PR completion report is also checked by scripts/validate_pr_completion_report.py. The combined run must pass all of these checks before this change is considered technically verified.

No additional linter or type checker is configured for this increment.

## Security and Secrets Checks

The change introduces no credentials, API keys, passwords, private keys, network calls, subprocess execution, new dependencies or external service integrations. The approval change strengthens an existing authorisation boundary. No production credentials, configurations or resources are accessed.

## CI/CD Evidence

Pull request #20 is open as a draft and targets feat/phases-2-8-mvp-integration. Initial run 50630835088 failed because the canonical report filename was missing. Run 50630880507 then began with the canonical file present, but report validation identified missing required headings. This report update addresses that validation contract and should trigger a further run.

The combined Python jobs in run 50630880507 were still in progress at the time of this report update. Results will be recorded only from completed GitHub Actions jobs.

## Known Limitations

This validation covers the local deterministic MVP only. It does not verify live OpenCode inference, external model-provider availability, real identity authentication, remote execution, production deployment or cross-account promotion. SQLite rowid ordering is specific to the current SQLite persistence implementation and is not a portable database abstraction.

## Outstanding Issues and Blockers

1. Confirm the completion-report validator passes.
2. Confirm Python compilation and OpenCode workflow YAML validation pass.
3. Confirm the combined pytest suite passes on Python 3.11, 3.12 and 3.13.
4. Review any combined-run failures and make only evidence-backed corrections.
5. Complete Project Director review before any merge.

## Deviations from the Approved Task

No material deviation. The work remains within the planned combined validation of PRs #17, #18 and #19. A report-path and report-structure correction was required to satisfy the repository's existing completion-report validator. No rate-limit investigation or live provider request was performed.

## Handover and Recommended Next Steps

Inspect the next GitHub Actions run for PR #20. If all jobs pass, retain the three individual PRs and the combined validation PR as separate reviewable changes until the Project Director decides the promotion and merge sequence. If a test fails, inspect the exact failing assertion and logs before changing code.

## Approval Required

PR #20 is draft and unmerged. No merge, approval, release, deployment or promotion is requested or authorised. PRs #7 and #13 remain untouched and unmerged. PRs #17, #18 and #19 remain open and unmerged. PROD remains untouched. All work uses the existing free GitHub Actions environment; no paid services or model-provider usage is introduced.
