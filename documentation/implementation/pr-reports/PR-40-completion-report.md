# PR Completion Report — Local OpenCode Runner Foundations

## Executive Summary

PR #40 now contains the first activation-gated local OpenCode coordinator, shared local/Actions locking, immutable runtime-source verification, isolated agent and publisher environments, and local-aware execution reporting. The Actions workflow uses the same shared lock, the same pinned OpenCode CLI version, and exact workflow-commit checks for its executor and publisher.

The implementation remains inactive on the workstation. The coordinator defaults to plan-only; execution requires both an explicit --activate flag and a Project Director approval reference. No local OpenCode process, provider authentication, model invocation, merge, release or PROD operation was performed.

## Objectives and Scope

- Keep all runner implementation in the existing PR #40, based directly on feat/phases-2-8-mvp-integration.
- Restrict execution to the authorised DEV MVP integration branch.
- Prevent agent access to operator credentials and normal OpenCode configuration.
- Pin coordinator, policy, lock, verifier, executor and publisher code to one immutable Git commit.
- Prevent overlapping local and GitHub Actions executions through a shared lock.
- Produce execution reports, recovery evidence and durable CRCE checkpoints through the existing MVP services.
- Keep local execution explicitly approval-gated and inactive until the Project Director authorises a smoke test.

## Architecture and Design Decisions

1. **One reviewed runtime revision.** The coordinator, local runtime policy, shared lock, runtime verifier, OpenCode executor and trusted publisher must all be byte-identical to tracked files in one clean checkout at a full 40-character commit SHA. The task worktree is separate from this trusted runtime checkout.
2. **Two-layer execution exclusion.** A non-blocking local OS file lock is acquired first, followed by the repository-wide GitHub-ref lock. Git fetch, worktree creation, task context reading and OpenCode launch occur only after both locks are held.
3. **Compare-and-swap lock history.** The shared lock ref is retained. Initial acquisition uses atomic ref creation; reacquisition, heartbeat, release and stale recovery use non-force fast-forward updates. Stale recovery requires explicit owner-dead confirmation, exact owner ID and exact lock SHA.
4. **Separate trust domains.** The agent receives a temporary HOME, XDG directories, isolated Git configuration and no GitHub or provider credentials. Git network protocols are restricted to file operations. The trusted publisher receives a separate temporary HOME and only its own GitHub token; it resets repository-local credential helpers, permits HTTPS only and disables Git hooks.
5. **One CLI version and one free model.** Local and Actions execution pin OpenCode CLI 2.7.0. The local coordinator selects the reviewed free model opencode/deepseek-v4.1-flash-free; it does not accept arbitrary model or provider credentials.
6. **No implicit activation.** The local coordinator prints a plan and exits by default. It can proceed only when explicitly invoked with --activate and a non-empty --approval-reference.
7. **No production path.** The coordinator validates the official HTTPS origin bc-austine/DVB-AROS-DEV and the feat/phases-2-8-mvp-integration base branch. PROD remains separate and untouched.

## Requirements Addressed

- Exact DEV base allowlist: feat/phases-2-8-mvp-integration only. The main branch does not contain the required runner scripts and is not an execution target.
- Separate OpenCode HOME, USERPROFILE, XDG config/data/cache/state/runtime and temporary directories.
- Isolated Git global config, disabled system Git config, cleared credential helpers, blocked SSH and file-only Git network protocols for the agent.
- Isolated publisher HOME and Git config, with only the trusted GH_TOKEN, a dedicated GitHub CLI credential helper, HTTPS-only Git transport and an empty Git hooks directory.
- Reject isolated-home paths outside their exact dedicated child directories and reject symlink escapes.
- Verify the exact bytes of all six trusted runner source files against the pinned Git commit.
- Acquire the local OS lock and shared DEV lock before repository fetch, worktree mutation, context reading or OpenCode execution.
- Check local origin, branch, clean worktree and exact equality with the fetched remote base commit; do not auto-stash, reset or pull the user's checkout.
- Verify shared-lock ownership before OpenCode launch, before trusted publication, before publisher launch and after publisher completion.
- Terminate the managed process tree on lock ownership loss, timeout or interruption.
- Publish fallback evidence after an agent process error when lock ownership remains valid; preserve local evidence and worktrees if trusted publication cannot be confirmed.
- Reuse the existing execution-reporting and CRCE publication services rather than creating parallel report/checkpoint schemas.
- Correctly label local execution reports and avoid fabricating GitHub Actions run URLs.
- CI validates changed PR completion reports on push events as well as on pull_request events.
- CI installs and verifies the pinned OpenCode CLI version without making a model call.

## Implementation Details

### Local runtime policy

Added scripts/runner/local_runtime_policy.py:
- validate_dev_base_ref
- validate_opencode_version
- prepare_isolated_home
- build_agent_environment
- LocalRuntimePolicyError

The agent environment allowlists selected OS/process variables, overrides home/config/data/cache/state/runtime/temp paths, disables global/system Git credentials, and restricts Git transport to local file operations. Isolated directories and Git config files receive restrictive permissions on POSIX systems.

### Immutable runtime bundle

Added scripts/runner/runtime_bundle.py with verify_runtime_bundle. It requires a full commit SHA, checks the checkout HEAD, rejects dirty checkouts, requires tracked regular files, rejects symlinks and path escapes, and compares each trusted script byte-for-byte with git show at the pinned commit.

The nine pinned files are:
- scripts/runner/run_local.py
- scripts/runner/local_runtime_policy.py
- scripts/runner/shared_lock.py
- scripts/runner/runtime_bundle.py
- scripts/runner/crce_restore.py
- scripts/runner/linux_sandbox.py
- scripts/runner/local_supervisor.py
- scripts/runner/execute_opencode.py
- scripts/runner/publish_execution.py

The running coordinator, policy, shared-lock and verifier modules are also compared with their copies in the pinned runtime checkout before execution proceeds.

### Shared and local locks

Added scripts/runner/shared_lock.py:
- GlobalLease for the repository-wide shared execution lock;
- LocalProcessLock for workstation-level OS exclusion;
- explicit recover_stale_lock;
- CLI commands for acquire, verify, release and recover.

The local lock is a non-blocking OS file lock and stores only a PID and random owner identifier. The shared lock records owner, task, environment, base commit and heartbeat. It uses atomic first acquisition and non-force compare-and-swap updates for subsequent ownership changes. It is never deleted and recreated during ordinary release or recovery.

### Activation-gated local coordinator

Added scripts/runner/run_local.py. Its default mode prints a plan and performs no sync, worktree changes or OpenCode launch. Actual execution requires --activate and --approval-reference.

When explicitly authorised, the coordinator:
- verifies the official HTTPS DEV origin and allowed integration branch;
- acquires the local OS lock and shared GitHub lock before fetching;
- rejects dirty, detached, wrong-branch or stale local checkouts;
- fetches the authorised branch into its explicit remote-tracking ref without changing the user's working branch;
- creates separate runtime, task and publisher worktrees;
- verifies the immutable runtime bundle and running coordinator modules;
- checks OpenCode CLI version 2.7.0;
- runs the executor with the isolated agent environment and free model;
- monitors lock ownership and terminates the process tree on loss or interruption;
- retrieves the GitHub token only after agent execution, then starts the isolated trusted publisher;
- publishes fallback evidence when the agent fails but lock ownership remains valid;
- preserves local evidence and worktrees when publication or lock release is uncertain.

The local coordinator has not been run on the HP workstation.

### Trusted publisher and reporting

Updated scripts/runner/publish_execution.py:
- labels local executions as authorised local workstation runs;
- emits a GitHub Actions URL only when a real Actions run ID exists;
- preserves interrupted as a distinct fallback outcome;
- resets repository-local credential helpers, uses only the supplied GitHub CLI token helper, restricts Git transport to HTTPS and disables repository hooks.

The publisher continues to validate changed paths and patch content, publish execution reports/checkpoints, and create CRCE handover bundles using the existing MVP services.

### GitHub Actions workflow

Updated .github/workflows/opencode-task.yml:
- pins OpenCode CLI to 2.7.0 and verifies the installed version;
- isolates agent home, XDG, runtime and temporary directories;
- disables agent Git credentials and network Git protocols;
- acquires the shared DEV lock before the agent job;
- requires dispatch from the authorised MVP branch;
- checks agent and publisher checkouts against the exact workflow SHA;
- verifies lock ownership before execution and publication;
- releases only the lock created by that workflow in an always-run cleanup job;
- retains the Actions concurrency group and always-run outcome reporting.

Updated .github/workflows/ci.yml to validate changed completion reports on push events, in addition to pull_request validation, and to install/check the pinned OpenCode CLI without invoking a model.

## Files Changed

- .github/workflows/ci.yml
- .github/workflows/opencode-task.yml
- documentation/implementation/pr-reports/PR-40-completion-report.md
- scripts/runner/local_runtime_policy.py
- scripts/runner/publish_execution.py
- scripts/runner/run_local.py
- scripts/runner/runtime_bundle.py
- scripts/runner/shared_lock.py
- tests/test_local_runtime_policy.py
- tests/test_local_runner.py
- tests/test_publisher_report.py
- tests/test_runtime_bundle.py
- tests/test_shared_lock.py

## Tests Executed

Added 60 deterministic tests:
- 8 local runtime policy and credential-isolation tests;
- 10 immutable runtime bundle tests;
- 21 shared-lock and local OS-lock tests;
- 17 local coordinator, activation, credential-boundary, path and process-supervision tests;
- 4 publisher reporting, credential and Git-hook isolation tests.

No local Python test command or workstation smoke test was performed. All test evidence is from GitHub Actions.

## Test Results

The current repository suite contains 261 tests. All 261 passed on Python 3.11, 3.12 and 3.13 in PR-triggered run 52521275183 (commit 562033fc3027f267cb5d2846b3ae8b170ffa43ad). The same run passed the Windows and macOS runner-platform test jobs, the pinned OpenCode CLI 2.7.0 verification, and PR completion-report validation.

The test matrix covers shared-lock contention and compare-and-swap behaviour, owner verification, local OS-lock exclusion, isolated-home path containment, symlink rejection, byte-exact runtime source pinning, publisher credential boundaries, local-versus-Actions report identity, interruption handling, process-tree termination, CRCE restore/tamper checks, startup recovery, and Linux sandbox command construction plus fail-closed executor wiring. The sandbox executor tests mock the bubblewrap launcher; they do not prove an actual bubblewrap namespace was established.

## Static Analysis and Quality Checks

GitHub Actions successfully:
- compiled Python source, tests and runner scripts;
- parsed the updated OpenCode workflow YAML;
- installed OpenCode CLI 2.7.0 and verified its version without a model invocation;
- ran the deterministic test suite on Python 3.11, 3.12 and 3.13.

The new runtime helpers use the Python standard library and add no package dependency.

## Security and Secrets Checks

The agent process receives no GitHub/GH CLI token, Actions credential, provider API key, cloud credential, proxy credential, operator OpenCode home or normal Git credential helper. Git network protocols are restricted to file operations.

The trusted publisher runs in a separate temporary home and receives only its dedicated GH_TOKEN. It resets any repository-local credential helper, uses the GitHub CLI credential helper, allows HTTPS only and disables hooks. The publisher token is never passed to the OpenCode agent.

The immutable runtime verifier checks the exact bytes of the coordinator, policy, shared lock, verifier, executor and publisher against one clean commit. The task worktree is separate from the trusted runtime and publisher worktrees.

These controls are not a substitute for OS-level sandboxing. The OpenCode permission policy, allowed-path validation and separate task workspace remain necessary.

## CI/CD Evidence

PR #40: https://github.com/bc-austine/DVB-AROS-DEV/pull/40

- Initial PR CI: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52503593371
- Isolation hardening matrix: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52504169088
- Runtime-bundle matrix: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52504713339
- Shared-lock and workflow matrix: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52505378969
- 202-test matrix: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52507090192
- 225-test matrix, completion-report validation and pinned CLI verification: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52510564036
- Follow-up report-revision validation: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52510672536

The push-triggered CI run 52510564036 passed report validation, all 225 tests on Python 3.11, 3.12 and 3.13, and the OpenCode CLI 2.7.0 install/version check. The subsequent report-evidence update was also validated successfully in run 52510672536.

## Known Limitations

- The local coordinator is activation-gated and has not been run on the HP workstation. No local OpenCode process, provider authentication or model invocation occurred.
- The GitHub Actions shared-lock workflow has not been manually dispatched. Live GitHub API lock acquisition/release and end-to-end workflow behaviour remain unverified.
- Windows and macOS CI passed the local lock, coordinator safeguard and supervisor test subset. These are automated platform tests, not controlled workstation execution tests.
- A detached, credential-free local supervisor now watches the coordinator process independently and writes crash diagnostics plus a non-durable interrupted fallback if the coordinator exits without its completion marker. It preserves an already durable publisher report. This detects coordinator process termination while the operating system remains running; it cannot write during a power outage. A subsequent coordinator startup now scans prior run directories under both locks, distinguishes durable publisher reports from incomplete runs, and records recovery evidence without deleting or overwriting prior work.
- CRCE restoration is implemented behind the explicit `--resume` option. Under both locks, the coordinator discovers only durable incomplete checkpoints for the exact task and base commit, validates branch ancestry and bundle/report identity, verifies the patch digest and allowed paths, applies the patch to the isolated task worktree, imports the CRCE bundle through `CheckpointSnapshotService.restore_bundle`, and supplies a resume-context file to the agent. Dedicated integration and tamper-detection tests passed in the expanded 256-test matrix.
- The supervisor is pinned in the same immutable runtime bundle and is launched in a separate process session with a minimal environment. No controlled workstation smoke test has been performed.
- The local runner requires the workstation checkout to be clean and exactly at the fetched remote MVP base commit. It does not auto-stash, reset, merge or pull the user's checkout.

## Outstanding Issues and Blockers

Issue #38 remains open. Remaining work includes:
- Live GitHub API lock acquisition/release validation;
- Windows and macOS runner-platform test jobs both passed in run 52521275183;
- Controlled Actions workflow smoke test after explicit approval;
- Controlled HP workstation smoke test after remote CI and governance review.

## Deviations from the Approved Task

This implementation remains within the existing PR #40. It does not port PR #3 wholesale, create another pull request, merge or approve any PR, activate local execution, release or deploy, or touch PROD. PR #39 remains a separate governance reference.

## Handover and Recommended Next Steps

1. Complete the independent local fallback/supervisor work.
2. Add Windows and macOS CI coverage for local locking, process detection and process-tree termination.
3. Validate the shared-lock workflow through a controlled Actions dispatch only after explicit Project Director approval.
4. Once remote implementation and CI are complete, request a controlled HP workstation smoke test with explicit approval.
5. Keep PR #40 draft and unmerged until the Project Director has reviewed and authorised it.

## Approval Required

PR #40 remains a draft proposal for independent review. It must not be approved or merged without explicit Project Director authorisation. Local OpenCode execution remains inactive. No release, deployment, PROD operation or DEV-to-PROD promotion occurred.
\n\n

## Latest implementation and CI update

The executor now invokes OpenCode through the Linux bubblewrap command builder whenever the local Linux coordinator sets `AROS_LINUX_SANDBOX_REQUIRED=1`. If bubblewrap validation or command construction fails, the executor raises an error and does not launch OpenCode unsandboxed. Four tests cover command construction, missing workspace rejection, executor sandbox invocation and refusal of an unsandboxed fallback. These tests mock the launcher; a real namespace-level integration test remains outstanding.

The runtime bundle now pins nine runner files, including CRCE restoration, Linux sandboxing and the independent supervisor. Startup reconciliation runs under both locks, checks prior run metadata and process liveness, preserves durable reports, and records local interrupted fallback evidence for incomplete runs.

Latest PR-triggered run 52521275183 for commit `562033fc3027f267cb5d2846b3ae8b170ffa43ad` passed all seven jobs: 261 tests on Python 3.11, 3.12 and 3.13; Windows and macOS runner-platform tests; pinned OpenCode CLI 2.7.0 verification; and completion-report validation.

## Remaining acceptance gates

- Run a real bubblewrap namespace integration test in Linux CI, including checks that the host home and sensitive host paths are inaccessible and that only the task workspace is writable.
- Validate live shared-lock acquisition, heartbeat, compare-and-swap release and stale-owner recovery against the GitHub API without starting an OpenCode model task.
- Review Actions/local mutual exclusion and all crash/recovery paths against the actual workflow.
- Reconcile the governance document in PR #39 with the final enforced implementation.
- Only after remote review, request explicit Project Director approval for any controlled Actions or HP workstation smoke test. No local activation is authorised by this report.

PR #40 remains draft and unmerged. Passing CI is necessary but is not sufficient for merge approval.
