# PR Completion Report — Local OpenCode Runner Foundations

## Executive Summary

This PR advances the local OpenCode runner work tracked by Issue #38. It adds a narrow DEV base-branch policy, an isolated agent environment with Git credential/network isolation, immutable executor/publisher source verification, a shared GitHub-ref execution lock, a local OS process lock, and truthful local-versus-Actions publisher reporting. The existing GitHub Actions workflow now acquires and verifies the same shared lock and pins its executor and publisher checkouts to the exact workflow commit.

This is still a foundation layer. No local OpenCode execution has been activated, and the Actions workflow has not been manually dispatched as part of this work.

## Objectives and Scope

- Restrict this runner implementation to the current MVP integration branch.
- Prevent the agent from inheriting the operator's normal OpenCode home or ambient credentials.
- Require executor and publisher scripts to come from one clean, immutable Git commit.
- Coordinate local and Actions executions through one shared lock.
- Prevent concurrent local coordinators on one workstation with a non-blocking OS file lock.
- Preserve the existing MVP execution-reporting and CRCE contracts.
- Keep all changes on the existing PR #40 branch, based on feat/phases-2-8-mvp-integration.

## Requirements Addressed

- Exact DEV base allowlist: feat/phases-2-8-mvp-integration only. The main branch does not contain the runner executor and publisher scripts, so it is deliberately not an execution target.
- Separate OpenCode home, config, data, cache and state directories.
- Minimal inherited agent environment; GitHub, provider, cloud, proxy-auth and publisher credentials are excluded. Git's global/system credential helpers are disabled for the agent, and Git network protocols are restricted to local file operations.
- Isolated-home child directories must resolve to their exact locations; out-of-root paths and symlink escapes are rejected.
- Executor and publisher must be distinct, tracked regular files in a clean checkout whose HEAD exactly matches a full 40-character commit pin.
- Shared lock first acquisition uses atomic Git ref creation. Reacquisition from a released lock, heartbeats, release and stale recovery use non-force compare-and-swap updates.
- A lock owner must re-check the shared ref and owner record. Ownership loss fails closed.
- Stale recovery requires explicit owner-dead confirmation, exact lock SHA and owner ID, and refuses recovery while the recorded GitHub Actions run remains active.
- The local OS lock uses non-blocking file locking and is automatically released by the operating system after process termination.
- The Actions workflow acquires the shared lock before the agent job, verifies it before agent execution and publication, and marks only its own lock as released in the cleanup job.
- The workflow must be dispatched from the authorised MVP branch. Agent and publisher checkouts are checked against the exact workflow SHA.
- CI validates PR completion reports on pull_request events and validates report files changed by push events, so report revisions are checked without requiring a new PR event.

## Implementation Details

### Isolated local runtime policy

Added scripts/runner/local_runtime_policy.py with:
- validate_dev_base_ref
- prepare_isolated_home
- build_agent_environment
- LocalRuntimePolicyError

The environment builder allows only selected OS/process variables and overrides HOME, USERPROFILE, XDG config/data/cache/state paths and Windows APPDATA/LOCALAPPDATA. It creates an empty isolated Git config, disables system Git configuration and credential helpers, blocks SSH, and restricts Git network protocols to file operations. It does not forward GitHub CLI credentials, OpenCode auth overrides, provider API keys, cloud credentials or proxy variables.

### Immutable runtime source verification

Added scripts/runner/runtime_bundle.py with verify_runtime_bundle. It requires a full commit SHA, checks the checkout HEAD exactly matches, rejects a dirty checkout, and verifies that executor and publisher scripts are distinct, tracked regular files contained within the checkout.

This is the source-identity gate for the future local coordinator. The coordinator must create and use this verified checkout for both executor and publisher, separately from the task worktree.

### Shared and local locks

Added scripts/runner/shared_lock.py with:
- GlobalLease for the repository-wide shared execution lock;
- LocalProcessLock for local OS-level exclusion;
- recover_stale_lock for explicit operator-led recovery;
- CLI commands for acquire, verify, release and recover.

The shared lock ref is retained as an auditable history. A released lock is reacquired by a non-force fast-forward update from the released commit. Competing updates from the same parent cannot both win. Release and recovery also create a new lock-record commit and update the ref with force=false; they do not delete and recreate the lock ref.

The local process lock uses non-blocking OS file locking. It writes only a PID and random owner identifier to the lock file, not credentials or task content.

### GitHub Actions coordination

Updated .github/workflows/ci.yml so changed PR completion reports are validated on push events as well as on pull_request events. Updated .github/workflows/opencode-task.yml:
- Added a lock job that checks out the workflow revision and acquires the shared DEV lock before the agent job.
- Requires the workflow to be dispatched from feat/phases-2-8-mvp-integration.
- Restricts the selectable base branch to that same branch.
- Checks the agent checkout against GITHUB_SHA before running OpenCode.
- Checks the publisher checkout against GITHUB_SHA and verifies lock ownership before publication.
- Adds a cleanup job that releases only the lock owner and SHA created by that workflow.
- Retains the existing Actions concurrency group as an additional Actions-only guard.
- Passes workflow inputs through environment variables rather than interpolating task identifiers directly into shell commands.

## Files Changed

- .github/workflows/ci.yml
- .github/workflows/opencode-task.yml
- documentation/implementation/pr-reports/PR-40-completion-report.md
- scripts/runner/local_runtime_policy.py
- scripts/runner/publish_execution.py
- scripts/runner/runtime_bundle.py
- scripts/runner/shared_lock.py
- tests/test_local_runtime_policy.py
- tests/test_publisher_report.py
- tests/test_runtime_bundle.py
- tests/test_shared_lock.py

## Tests Executed

Added 37 deterministic tests:
- 7 local runtime policy and credential-isolation tests;
- 7 immutable runtime bundle tests;
- 21 shared-lock and local OS-lock tests;
- 2 local-versus-Actions publisher-report tests.

The shared-lock tests cover atomic first acquisition, contention between simulated local and Actions contenders, reacquisition of a released lock, compare-and-swap race failures, owner/SHA checks, heartbeat verification, release and stale recovery. Local OS-lock tests cover exclusion, release, double-acquire rejection and idempotent cleanup.

No local Python test command or workstation smoke test was performed. All test evidence below is from GitHub Actions.

## Test Results

The full repository suite contains 202 tests. All 202 passed on Python 3.11, 3.12 and 3.13 in run 52507090192.

An earlier run exposed one defect in a compare-and-swap test double: the test stub rejected the initial base-ref GET instead of the subsequent lock-ref PATCH. The stub was corrected; the final 202-test matrix passed. No production code change was needed to resolve that test-only failure.

## Static Analysis and Quality Checks

GitHub Actions successfully:
- compiled Python source, tests and runner scripts;
- parsed the updated OpenCode workflow YAML;
- ran the full deterministic test suite on Python 3.11, 3.12 and 3.13.

The new runtime helpers use the Python standard library and add no package dependency.

## Security and Secrets Checks

The agent environment allowlists only selected OS/process variables. It excludes:
- GitHub/GH CLI tokens and Actions credentials;
- provider API keys, including Groq and OpenAI keys;
- OpenCode auth/config override variables;
- cloud credentials;
- proxy variables that may contain credentials;
- the operator's normal HOME and USERPROFILE.

The isolated-home helper verifies that config, data, cache and state directories resolve to the exact dedicated child paths and rejects symlink escapes.

The runtime-bundle helper rejects dirty checkouts and source paths that are missing, untracked, symlinked or outside the pinned checkout.

The shared lock uses exact owner and SHA checks. Heartbeat, release, stale recovery and released-lock reacquisition use non-force updates. A runner must stop if ownership cannot be proven.

These are policy and coordination primitives, not proof of complete runtime isolation. The eventual coordinator must use them, keep the runtime checkout separate from the task worktree, and test the actual OpenCode child process environment and filesystem permissions.

## CI/CD Evidence

PR #40: https://github.com/bc-austine/DVB-AROS-DEV/pull/40

- Initial PR CI, including the completion-report validation job: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52503593371
- Isolation hardening matrix: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52504169088
- Runtime-bundle matrix: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52504713339
- Shared-lock and workflow matrix: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52505378969
- Final 200-test matrix, Python 3.11/3.12/3.13: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52506330471
- Final 202-test matrix including publisher reporting and Git isolation: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52507090192

The earlier matrix runs were push-triggered and therefore skipped the PR-only completion-report validator. CI has now been updated to validate any completion-report file changed by a push. The next push containing this report revision will exercise that validation path.

## Known Limitations

- The local policy, runtime-source verifier, OS lock and shared lease are not yet integrated into a complete local coordinator.
- No repository sync, task-worktree creation, CRCE restoration, OpenCode launch or local publication has been enabled.
- The Actions shared-lock workflow has not been manually dispatched. Live GitHub API permissions, lock acquisition/release and fallback behaviour remain unverified.
- The local OS lock has been tested in the Linux CI environment only. Windows and macOS execution remain unverified.
- The runtime-bundle verifier is not yet wired into a coordinator. The coordinator must use the same verified checkout for executor and publisher and keep it separate from the agent task worktree.
- Independent local fallback reporting and durable local failure recovery remain outstanding.
- An isolated environment does not, by itself, sandbox filesystem access. OpenCode permission policy and a dedicated workspace remain necessary.
- No local runner was started, no provider authentication was attempted, and no model invocation was performed.

## Outstanding Issues and Blockers

Issue #38 remains open. Outstanding work includes:
- integrating lock-before-sync, lock-before-CRCE-restore and lock-before-launch into a local coordinator;
- creating separate immutable runtime, task and publisher worktrees;
- using the same pinned executor and publisher revision;
- supervising the OpenCode process tree and terminating it on lock ownership loss;
- integrating the existing execution-reporting and CRCE services without creating parallel schemas;
- independent fallback reporting and durable local recovery;
- real child-process credential-discoverability tests;
- deterministic process-termination, race and failure-injection tests across Windows, macOS and Linux;
- a controlled Actions workflow smoke test after explicit approval.

## Deviations from the Approved Task

This is a deliberately bounded implementation foundation. It does not port PR #3 wholesale, does not create another pull request, and does not activate local execution. All work remains in PR #40, based directly on feat/phases-2-8-mvp-integration.

## Handover and Recommended Next Steps

1. Implement the local coordinator so it acquires LocalProcessLock and GlobalLease before any fetch, pull, worktree mutation, CRCE restoration or OpenCode launch.
2. Create one immutable runtime checkout and separate task/publisher worktrees; execute both trusted scripts from the verified runtime bundle.
3. Integrate the isolated agent environment and test the real child process for credential discoverability and filesystem boundaries.
4. Add process supervision, lock-loss termination, independent fallback reporting and durable CRCE recovery.
5. Add cross-platform Windows/macOS/Linux lock and failure-injection tests.
6. Request a controlled workstation smoke test only when the remote implementation and CI are complete and the Project Director explicitly authorises it.

## Approval Required

PR #40 remains a draft proposal for independent review. It must not be approved or merged without explicit Project Director authorisation. Local OpenCode execution remains inactive. No release, deployment, PROD operation or DEV-to-PROD promotion occurred.
