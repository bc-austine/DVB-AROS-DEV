# PR #9 Completion Report — QG-SEC-001 Secure Local Quality Gate

## Executive Summary

This PR implements the QG-SEC-001 security remediation for the DVB-AROS local MVP. The previous quality gate accepted arbitrary caller-provided command tuples and executed them as subprocesses. The replacement accepts only a closed set of centrally defined command profiles, requires an existing task, restricts the working directory to an approved trusted root, applies a timeout, and records non-secret evidence and audit metadata.

The work is submitted as draft PR #9 against `feat/phases-2-8-mvp-integration`. It has not been merged. Initial CI correctly exposed remaining legacy call sites and the mandatory missing completion report; those issues are being remediated in this branch. Final CI evidence is pending and must be checked against the latest head before this PR can be considered verified.

## Objectives and Scope

### Objective

Remove arbitrary command execution from the local quality gate without expanding the MVP into live providers, remote compute, external GitHub operations or production deployment.

### In scope

- Fixed, typed command profiles: `pytest`, `compileall`, `pip_check`, and `mvp_demo`.
- Existing-task validation before execution.
- Exact trusted-root working-directory validation after path and symlink resolution.
- Shell-free process execution, no stdin, bounded timeout, and POSIX process-group termination on timeout.
- Digest-only output evidence, fixed evidence type and audit event.
- Migration of existing integration, unit-test and demo call sites to approved profiles.
- Regression tests for the security boundary.

### Out of scope

- Live AI/provider execution, remote compute or external service calls.
- GitHub publisher or OpenCode runner changes.
- Real authentication or Project Director identity-provider integration.
- PROD, release, deployment, PR merge or external submission.
- Paid services, paid infrastructure or new runtime dependencies.

## Requirements Addressed

| Requirement | Implementation | Status |
|---|---|---|
| Reject arbitrary executable and arguments | Closed `QualityCommandProfile` enum and central immutable argument vectors | Implemented |
| Prevent shell injection | `Popen(..., shell=False)`; caller cannot supply shell text | Implemented |
| Validate task identity | Task must exist in `TaskRepository` before execution | Implemented |
| Restrict working directory | Resolved path must exactly match a configured existing trusted root | Implemented |
| Reject traversal and symlink escapes | Strict path resolution occurs before trusted-root comparison | Implemented |
| Bound execution | Positive timeout; POSIX process group is terminated on timeout | Implemented |
| Avoid raw output/secret persistence | Output is hashed; raw stdout/stderr is not stored in evidence | Implemented |
| Bind evidence type | Evidence type is fixed to `quality_gate` | Implemented |
| Preserve audit history | Evidence record is followed by an `EVIDENCE_RECORDED` audit event | Implemented |
| Remove unsafe test/demo calls | Existing quality-gate call sites now use named profiles | Implemented |

## Implementation Details

### Command profiles

`QualityCommandProfile` defines four permitted operations. The caller selects only a profile. It cannot provide or override the executable, append arguments, choose an evidence type, or pass a shell fragment.

- `PYTEST`: current interpreter, `-m pytest -q`.
- `COMPILEALL`: current interpreter, `-m compileall -q src tests`.
- `PIP_CHECK`: current interpreter, `-m pip check`.
- `MVP_DEMO`: current interpreter, `scripts/run_mvp_demo.py`.

### Working-directory policy

The default trusted root is discovered only when the service module is inside a source checkout containing both `pyproject.toml` and `src/dvbaros`. If that cannot be established (for example, a non-editable installed package), callers must configure trusted roots explicitly; the service fails closed rather than guessing a broad system directory. Explicit roots must exist and be directories. The requested working directory is resolved strictly, then must equal one of the configured roots. This rejects traversal, symlink escapes and unapproved subdirectories.

### Process and evidence handling

Execution uses `subprocess.Popen` with an argument vector, `shell=False`, closed file descriptors, disabled stdin and merged output pipes. The process is bounded by the configured timeout. On POSIX, a new session is created and the whole process group is killed on timeout. The Windows fallback currently kills the direct process; descendant-process cleanup on Windows remains a known limitation.

Only the output digest, exit code, status, profile, timeout and redacted command display are retained. Raw process output is not persisted. Evidence is always recorded as `quality_gate` and is associated with an existing task.

### Existing call-site migration

- The shared test fixture now injects `TaskRepository` into the quality gate.
- Integration, adapter, dashboard and orchestrator tests use approved profiles.
- The local MVP demo uses approved profiles for prerequisite and main quality checks.
- The new unit tests exercise allowed and rejected inputs, task validation, trusted-root policy, symlink resolution, evidence/audit recording and timeout status.

## Files Changed

- `src/dvbaros/services/quality_gate.py` — replaces arbitrary command execution with fixed profiles and trusted-root enforcement.
- `tests/conftest.py` — injects task repository into the quality-gate fixture.
- `tests/integration/test_mvp_integration.py` — replaces inline Python commands with a safe profile.
- `tests/unit/test_quality_gate.py` — adds security regression coverage.
- `tests/unit/test_adapters.py` — migrates quality-gate tests to fixed profiles and injected timeout behaviour.
- `tests/unit/test_dashboard.py` — migrates dashboard evidence setup.
- `tests/unit/test_orchestrator.py` — migrates passing/failing evidence tests without arbitrary commands.
- `scripts/run_mvp_demo.py` — wires the task repository and safe profiles into the demonstration.

## Architecture and Design Decisions

- **Allowlist over sanitisation:** do not attempt to sanitise caller-supplied command strings; do not accept them.
- **Typed profiles:** command identity and arguments are owned by the service, not task text or agent input.
- **Exact root matching:** commands run only from an explicitly configured repository/workspace root, not arbitrary nested paths.
- **No shell:** subprocess receives a fixed argument vector.
- **Evidence minimisation:** hash process output and discard raw content rather than persisting it.
- **Fail closed:** missing tasks, invalid profiles and unapproved working directories raise before process execution.
- **No new runtime dependency:** implementation uses Python standard library and existing project repositories/services.

## Tests Executed

The branch was pushed and GitHub Actions CI was triggered. Initial CI exposed a missing completion report and legacy call sites. A subsequent run exposed one assertion that incorrectly treated the `output_digest` field name as raw output. These were corrected. The latest-head GitHub Actions run completed successfully across all four jobs. No local test execution is claimed; verification evidence below is from GitHub-hosted CI.

## Test Results

| Check | Current evidence |
|---|---|
| First CI attempt | Failed; identified legacy call sites and missing report |
| Intermediate CI | Failed on one test assertion that matched the `output_digest` field name |
| Python 3.11 | **152 passed** |
| Python 3.12 | **152 passed** |
| Python 3.13 | **152 passed** |
| PR completion report validation | **Passed** |

A failed initial run is retained as diagnostic evidence and is not represented as a successful verification. The final report must be updated with exact run IDs and results once the latest commit's CI completes.

## Static Analysis and Quality Checks

The latest-head repository CI workflow completed Python compilation, OpenCode workflow YAML validation and the deterministic pytest suite on Python 3.11, 3.12 and 3.13. All passed. No separate linter or type checker is configured as part of this change.

## Security and Secrets Checks

- No credentials, tokens, passwords, private keys or secret values were added.
- Caller-supplied commands and arguments are no longer accepted by the quality-gate API.
- The subprocess is invoked without a shell and without stdin.
- The working directory must resolve to an approved trusted root.
- Raw output is not stored in evidence or audit metadata.
- Task IDs, profile names, status and exit code are recorded for traceability.
- The timeout handler kills the POSIX process group. Windows descendant-process cleanup is not yet equivalent and is recorded below.

## CI/CD Evidence

Latest implementation-head PR-triggered run: [50555167420](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50555167420), head `6e7ea6cf6830624a7eddee1a30cf69560bec527c`, completed successfully.

- [PR completion report](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50555167420/job/155992843822) — success.
- [Tests (Python 3.11)](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50555167420/job/155992844163) — success, 152 passed.
- [Tests (Python 3.12)](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50555167420/job/155992844167) — success, 152 passed.
- [Tests (Python 3.13)](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50555167420/job/155992844095) — success, 152 passed.
- CI also completed Python compilation and OpenCode workflow YAML validation within each test job.
- Earlier failed runs are retained as diagnostic history and are not treated as acceptance evidence.

## Known Limitations

- The Windows timeout fallback kills the direct child process, not necessarily all descendants. POSIX process-group termination is implemented and is the path exercised by GitHub-hosted Ubuntu CI.
- The four profiles are deliberately fixed. New quality checks require a reviewed code change to the profile allowlist.
- The `pytest` profile runs the repository test suite, not a caller-selected test path.
- Evidence stores a digest rather than raw output, so detailed diagnostics must be collected through a separately controlled and redacted diagnostic channel if later required.
- The latest-head CI run is green on Ubuntu/Python 3.11–3.13. Windows process-tree termination remains a known limitation.

## Outstanding Issues and Blockers

1. Obtain a fresh CI run on the latest PR #9 head and confirm all four jobs pass.
2. Review the Windows process-tree timeout limitation if Windows is an intended execution platform for this MVP increment.
3. Complete independent review of the quality-gate implementation and its regression tests.
4. Keep the PR open pending explicit Project Director approval. No merge is authorised by this report.

## Deviations from the Approved Task

The implementation also migrated existing adapter, dashboard, orchestrator and demo call sites because the new safe API made the old arbitrary-command calls invalid. This was necessary to preserve the MVP's existing tests and demonstration flow. No provider, compute, authentication, GitHub publisher or production scope was added.

## Handover and Recommended Next Steps

1. Confirm the corrected-head CI run completes successfully across Python 3.11, 3.12, 3.13 and PR report validation.
2. Inspect any failing job logs and remediate only the evidenced issue.
3. Conduct an independent review of command-profile ownership, trusted-root validation, timeout cleanup and evidence/audit behaviour.
4. Continue the MVP acceptance sequence: migration/recovery, approval/audit, integration, dashboard and end-to-end demonstration.
5. Do not merge this PR without explicit Project Director approval.

## Approval Required

- Technical implementation is submitted for independent review; review completion is not claimed.
- Project Director merge approval: not granted.
- Release/deployment approval: not requested or granted.
- PR #9 remains draft/open and unmerged.
- PR #7 remains untouched and unmerged.
- PROD remains untouched.
