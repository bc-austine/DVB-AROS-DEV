# PR Completion Report — Windows Process-Scan Self-Exclusion

## Executive Summary

This PR adds a defence-in-depth correction to the Windows local OpenCode process scanner. The Python parsing stage independently excludes the current runner process ID from parsed PowerShell process-scan results. This prevents the local runner from identifying itself as an already-running OpenCode process when the PowerShell-side filter is ineffective or when the returned process list contains the runner PID. The change is narrowly scoped to the DEV repository and does not alter lock coordination, process matching rules for other processes, publication, release or deployment behaviour.

## Objectives and Scope

The objective is to correct the regression identified by the Windows process-scan test, where the current runner PID (999 in the test fixture) was returned alongside a genuine OpenCode PID (111). Scope is limited to the Windows process-scan result parsing in `scripts/runner/distributed_runtime.py` and this PR-specific completion report. No unrelated refactoring or platform behaviour change is intended.

## Requirements Addressed

- Exclude the current Python runner process from Windows OpenCode process-scan results.
- Preserve valid detected OpenCode process IDs.
- Retain defence in depth rather than relying solely on PowerShell-side filtering.
- Keep the fix deterministic and covered by the existing regression test.
- Keep all work within the DEV repository and preserve the approval-gated PR workflow.

## Implementation Details

After the PowerShell output is decoded and normalised into process rows, the Python layer now filters out any row whose `ProcessId` equals the current Python process ID. The function continues to return sorted process ID strings and does not expose raw process command lines. Rows without a `ProcessId` remain excluded. The regression test includes PID 999 as the current runner and PID 111 as a separate OpenCode process; the expected result retains 111 and excludes 999.

## Files Changed

- `scripts/runner/distributed_runtime.py` — added Python-side current-process PID exclusion to the Windows process-scan result parser.
- `documentation/implementation/pr-reports/PR-4-completion-report.md` — this PR-specific completion and validation record.

## Architecture and Design Decisions

The correction is deliberately applied after parsing PowerShell output so that Python enforces the invariant independently of the shell command's own self-exclusion logic. This protects against shell-filter regressions and makes the behaviour testable without depending on a live Windows process table. The change does not modify the shared GitHub lock, local OS lock, process-tree supervision, lock heartbeat, stale-lock recovery, or trusted publisher. Linux/macOS process scanning is unchanged.

## Tests Executed

- Regression test: `test_windows_process_scan_returns_only_process_ids`, verifying that the current runner PID is omitted while another matching OpenCode PID is retained.
- Phase 1 deterministic pytest suite on Python 3.11, 3.12 and 3.13.
- Distributed runtime CI matrix on Ubuntu, Windows and macOS with Python 3.11 and 3.12.
- PR completion report validation using `scripts/validate_pr_completion_report.py`.

## Test Results

The first Phase 1 run on commit `466e318912babd559117b457a04e7cdc5963c7d4` passed the Python 3.11, 3.12 and 3.13 test jobs but failed the completion-report validation because the required PR #4 report file was absent. The distributed runtime matrix passed across Ubuntu, Windows and macOS on Python 3.11 and 3.12.

After the report was added, the follow-up Phase 1 run completed successfully: run [50538829052](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50538829052), with all four jobs passing (completion report validation and Python 3.11, 3.12 and 3.13 tests). The follow-up distributed runtime run [50538829114](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50538829114) also completed successfully, with all six Ubuntu, Windows and macOS/Python 3.11 and 3.12 jobs passing. Thus, the latest verified PR #4 head at the time of this report had 10/10 CI jobs passing.

## Static Analysis and Quality Checks

The successful Phase 1 jobs compiled the Python sources, validated the OpenCode workflow YAML, ran the deterministic test suite for all three configured Python versions, and validated the PR completion report. The distributed runtime workflow's configured platform checks passed on all six matrix combinations. The passing results are recorded in the two follow-up Actions runs linked above.

## Security and Secrets Checks

The code change introduces no credentials, secrets, network calls, permissions or new dependencies. It returns only process ID strings and continues not to expose raw process command lines from the process scan. No API keys or tokens are added to the repository. No PROD repository, credential or resource is accessed.

## CI/CD Evidence

- Follow-up Phase 1 CI run: [50538829052](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50538829052) — all four jobs passed.
- Follow-up Distributed OpenCode Runtime CI run: [50538829114](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50538829114) — all six matrix jobs passed.
- PR #4: [Windows process-scan self-exclusion](https://github.com/bc-austine/DVB-AROS-DEV/pull/4).

These results apply to the previously verified head commit `ffaba200c4f68048a71e4aaad0d1139c55f9be51`. Any subsequent commit must complete its required checks before merge.

## Known Limitations

This regression test validates the parser's exclusion behaviour using a controlled process-list fixture; it is not a complete end-to-end test of every Windows process-launch configuration. The broader local runtime still requires a real authorised Windows-PC smoke test before operational activation. This PR does not establish that unmanaged OpenCode processes on other PCs can be detected; process scanning remains local to the current PC, while shared coordination applies to participating AROS-managed runners.

## Outstanding Issues and Blockers

- Re-run and confirm all required checks on the latest head after this report correction.
- Complete independent technical review of the stacked PRs.
- Perform the separately planned local-PC smoke and failure-injection tests before operational activation.

## Deviations from the Approved Task

No material scope deviation occurred. The implementation remains a minimal Python-side guard in the Windows process-scan parser. The PR-specific completion report records the final validation evidence. No paid services, new provider credentials, production resources, releases or deployments were used.

## Handover and Recommended Next Steps

Confirm that all required checks pass on the final PR #4 head, then complete the independent review of the stacked PRs. After the PR stack is reviewed, schedule the authorised local-PC smoke tests and lock/process failure-injection exercises. A successful merge of this corrective PR into the PR #3 implementation branch does not constitute operational acceptance or authorise merging to `main`, activation, release, deployment or DEV-to-PROD promotion.

## Approval and Governance

This is a DEV-only corrective PR. The Project Director retains final approval authority. The Project Director has approved merging PR #4 into PR #3's implementation branch and has authorised independent review of PRs #1–#4. No merge to `main`, release, deployment, activation or DEV-to-PROD promotion is authorised by that approval.
