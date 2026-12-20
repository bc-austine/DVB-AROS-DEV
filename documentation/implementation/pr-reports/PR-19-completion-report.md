# PR #19 Completion Report — Latest Quality-Gate Evidence

## Executive Summary

This increment closes a stale-evidence acceptance defect. Task acceptance previously queried only records whose status was PASSED and then selected the latest among those records. A newer failed quality-gate run was therefore ignored when an older passing record existed.

Acceptance now selects the latest quality-gate record regardless of status and requires that latest record to be PASSED. EvidenceRepository also orders equal captured_at timestamps by SQLite rowid descending, preserving insertion order for records created within the same timestamp resolution. A regression test covers an older passing result followed by a newer failed result with identical timestamps.

## Objectives and Scope

The objective is to prevent an earlier passing quality-gate result from authorising task acceptance after a more recent quality-gate failure.

In scope:
- Select the latest quality-gate evidence without filtering by status.
- Require the latest record to have PASSED status.
- Add a regression test with a prior pass and a newer failure.

Out of scope: evidence schema changes, remote artefact verification, provider integration, authentication, workflow changes, deployment, release and PROD.

## Requirements Addressed

- Task acceptance must be based on the latest quality-gate result.
- A newer failed or error result must invalidate an older passing result for acceptance.
- Evidence remains append-only and retains its existing persistence schema.
- The task must remain VALIDATING when its latest quality-gate result is not passing.

## Implementation Details

TaskOrchestrator.accept now calls EvidenceRepository.latest_for_task with evidence_type set to quality_gate and no status filter. It then explicitly checks that the returned record exists and has EvidenceStatus.PASSED. This prevents the repository query from hiding newer failed or error records.

The regression test adds an older PASSED record and a newer FAILED record for a task in VALIDATING state. Acceptance must raise EvidenceRequiredError and leave the task in VALIDATING.

## Files Changed

- src/dvbaros/services/orchestrator.py
- src/dvbaros/persistence/evidence_repository.py
- tests/unit/test_orchestrator.py
- documentation/implementation/pr-reports/PR-19-completion-report.md

## Architecture and Design Decisions

Evidence remains append-only. The acceptance service enforces that the newest quality-gate result is authoritative. The repository orders records by captured_at descending and rowid descending as a tie-breaker. No schema migration or evidence-record field is required.

The comparison uses the repository's existing captured_at ordering. This increment addresses the identified case where a later failed result was hidden by a status-filtered query; it does not introduce code-commit provenance or remote artefact attestation.

## Tests Executed

A regression test was added to create an older passing quality-gate record and a newer failing record, then attempt task acceptance. The expected behaviour is rejection with the task remaining VALIDATING.

No local test execution is claimed. GitHub Actions is the verification environment for this repository change.

## Test Results

The first CI run exposed an additional equal-timestamp ordering issue: the existing lifecycle test creates failed and passing records under a fixed clock, and ID-based tie-breaking could select the earlier failure. The repository ordering was corrected to use insertion order for equal timestamps. The updated full test suite and Python compilation checks must pass in GitHub Actions before this PR is considered technically verified. Results will be recorded from actual workflow evidence.

## Static Analysis and Quality Checks

The repository CI workflow compiles src, tests and scripts, validates the OpenCode workflow YAML, and runs pytest on Python 3.11, 3.12 and 3.13. These checks are expected to run against the pull-request merge ref. No separate linter or type checker is configured for this increment.

## Security and Secrets Checks

No credentials, tokens, passwords, private keys, network calls, subprocess execution or new dependencies were introduced. The change strengthens acceptance evidence handling without modifying approval authority or external access. The tie-breaker uses SQLite's built-in rowid and introduces no new dependency or schema change.

## CI/CD Evidence

Pull request #19 targets feat/phases-2-8-mvp-integration. The first run (50626133340) passed report validation and Python 3.13 but exposed the equal-timestamp evidence ordering defect in the Python 3.11 and 3.12 test jobs. The insertion-order tie-breaker correction is now committed; updated CI evidence is pending.

## Known Limitations

This change checks the latest quality-gate record using captured_at and insertion order for ties. It does not bind evidence cryptographically to a source commit, verify remote artefact contents or establish real Project Director identity. Those capabilities remain outside this local deterministic MVP increment.

## Outstanding Issues and Blockers

1. Confirm the stale-evidence regression test and full suite pass in GitHub Actions.
2. Confirm Python 3.11, 3.12 and 3.13 jobs pass.
3. Complete independent review of evidence ordering and acceptance semantics.
4. Obtain explicit Project Director approval before any merge.

## Deviations from the Approved Task

No material scope deviation. The change is limited to latest quality-gate evidence selection and its regression test. No rate-limit investigation was performed because development is continuing unless the issue recurs.

## Handover and Recommended Next Steps

Inspect the pull-request CI results and confirm the regression case on all supported Python versions. Continue the remaining MVP hardening work through separately scoped changes and evidence-backed tests. If the OpenCode rate-limit issue recurs, pause the affected operation and investigate the observed failure separately.

## Approval Required

PR #19 is draft and unmerged. No merge, approval, release, deployment or promotion is requested or authorised. PR #7 and PR #13 remain untouched and unmerged. PROD remains untouched.
