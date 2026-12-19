# PR Completion Report — Windows Process-Scan Self-Exclusion

## Executive Summary

This PR adds a defence-in-depth correction to the Windows local OpenCode process scanner. The Python parsing stage now independently excludes the current runner process ID from parsed PowerShell process-scan results. This prevents the local runner from identifying itself as an already-running OpenCode process when the PowerShell-side filter is ineffective or when the returned process list contains the runner PID. The change is narrowly scoped to the DEV repository and does not alter lock coordination, process matching rules for other processes, publication, release or deployment behaviour.

## Objectives and Scope

The objective is to correct the regression identified by the Windows process-scan test, where the current runner PID (999 in the test fixture) was returned alongside a genuine OpenCode PID (111). Scope is limited to the Windows process-scan result parsing in `scripts/runner/distributed_runtime.py`, its existing regression test, and this PR-specific completion report. No unrelated refactoring or platform behaviour change is intended.

## Requirements Addressed

- Exclude the current Python runner process from Windows OpenCode process-scan results.
- Preserve valid detected OpenCode process IDs.
- Retain defence in depth rather than relying solely on PowerShell-side filtering.
- Keep the fix deterministic and covered by the existing regression test.
- Keep all work within the DEV repository and preserve the approval-gated PR workflow.

## Implementation Details

After the PowerShell output is decoded and normalised into process rows, the Python layer now filters out any row whose `ProcessId` equals the current Python process ID. The function continues to return sorted process ID strings and does not expose raw process command lines. Rows without a `ProcessId` remain excluded. The existing test fixture includes PID 999 as the current runner and PID 111 as a separate OpenCode process; the expected result retains 111 and excludes 999.

## Files Changed

- `scripts/runner/distributed_runtime.py` — added Python-side current-process PID exclusion to the Windows process-scan result parser.
- `documentation/implementation/pr-reports/PR-4-completion-report.md` — added this PR-specific completion and validation record.

## Architecture and Design Decisions

The correction is deliberately applied after parsing PowerShell output so that Python enforces the invariant independently of the shell command's own self-exclusion logic. This protects against shell-filter regressions and makes the behaviour testable without depending on a live Windows process table. The change does not modify the shared GitHub lock, local OS lock, process-tree supervision, lock heartbeat, stale-lock recovery, or trusted publisher. Linux/macOS process scanning is unchanged.

## Tests Executed

- Existing regression test: `test_windows_process_scan_returns_only_process_ids`, which verifies that the current runner PID is omitted while another matching OpenCode PID is retained.
- Phase 1 deterministic pytest suite on Python 3.11, 3.12 and 3.13.
- Distributed runtime CI matrix on Ubuntu, Windows and macOS with Python 3.11 and 3.12.
- PR completion report validation using `scripts/validate_pr_completion_report.py`.

## Test Results

The GitHub Actions run associated with commit `466e318912babd559117b457a04e7cdc5963c7d4` completed the Python 3.11, 3.12 and 3.13 test jobs successfully. The distributed runtime matrix also passed across Ubuntu, Windows and macOS on Python 3.11 and 3.12. The PR completion report job failed because the required PR #4 report file did not yet exist; this report is the corrective addition for that specific validation failure. The report validator must be rerun against the commit containing this file before the PR can be considered fully green. No claim is made that the follow-up validation has passed until GitHub Actions confirms it.

## Static Analysis and Quality Checks

The Phase 1 jobs successfully compiled the Python sources, validated the OpenCode workflow YAML, and ran the deterministic test suite for all three configured Python versions. The distributed runtime workflow's configured platform checks passed. The completion report validator is a standard-library-only script that checks the presence and substance of all required report sections; this document supplies those sections for PR #4. The follow-up CI run remains the authoritative check of this report.

## Security and Secrets Checks

The code change introduces no credentials, secrets, network calls, permissions or new dependencies. It returns only process ID strings and continues not to expose raw command-line contents from the process scan. No API keys or tokens are added to the repository. No PROD repository, credential or resource is accessed.

## CI/CD Evidence

- Phase 1 CI run: [50538360540](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50538360540). Python 3.11, 3.12 and 3.13 test jobs passed; the PR completion report job failed solely because the PR #4 report file was missing.
- Distributed runtime CI run: [50538360512](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50538360512). The Ubuntu, Windows and macOS jobs for Python 3.11 and 3.12 passed.
- PR #4: [Windows process-scan self-exclusion](https://github.com/bc-austine/DVB-AROS-DEV/pull/4).

The follow-up Phase 1 run triggered by this report addition must pass before acceptance.

## Known Limitations

This regression test validates the parser's exclusion behaviour using a controlled process-list fixture; it is not a complete end-to-end test of every Windows process-launch configuration. The broader local runtime still requires a real authorised Windows-PC smoke test before operational activation. This PR does not establish that unmanaged OpenCode processes on other PCs can be detected; process scanning remains local to the current PC, while shared coordination applies to participating AROS-managed runners.

## Outstanding Issues and Blockers

- Confirm that the PR #4 completion-report validation passes on the commit containing this report.
- Confirm that all required PR checks remain green on the latest head commit.
- Complete independent technical review of the stacked PRs.
- Perform the separately planned local-PC smoke and failure-injection tests before operational activation.

## Deviations from the Approved Task

No material scope deviation occurred. The implementation remains a minimal Python-side guard in the Windows process-scan parser. Adding this PR-specific completion report is a CI-required documentation correction and does not expand runtime functionality. No paid services, new provider credentials, production resources, merges, releases or deployments were used.

## Handover and Recommended Next Steps

Allow GitHub Actions to run against the new commit and inspect the PR completion report validator and all required checks. If the report validator passes and the runtime matrix remains green, proceed to independent review of the patch and its regression coverage. Keep PR #4 in draft until the Project Director has reviewed the evidence and explicitly approved any status change or merge. After the PR stack is reviewed, schedule the authorised local-PC smoke tests and lock/process failure-injection exercises.

## Approval Required

This is a draft, DEV-only corrective PR. The Project Director retains final approval authority. No merge, release, deployment, activation, change to `main`, or DEV-to-PROD promotion is authorised by this report.
