# PR Completion Report — Local OpenCode Runtime Policy Primitives

## Executive Summary

This PR adds fail-closed runner foundations for Issue #38. It defines an MVP-only DEV base policy, builds an isolated agent environment, verifies that executor and publisher come from one clean immutable commit, and implements a shared GitHub-ref lock plus a local OS process lock. The Actions workflow now uses the same shared lock and pins its executor/publisher checkouts to the workflow commit. It does not launch OpenCode locally or activate local execution.

## Objectives and Scope

- Establish one reusable DEV base-ref policy for future local runner components.\n- Prevent executor and publisher source drift by requiring both scripts to come from the same full, reviewed commit in a clean runtime checkout.\n- Coordinate local and GitHub Actions execution through one shared DEV lock, with atomic first acquisition, compare-and-swap reacquisition, ownership verification, non-force heartbeats, compare-and-swap release and explicit stale recovery.\n- Prevent two local coordinators on the same workstation from running concurrently with a cross-platform OS file lock.\n- Restrict the runner to the current MVP integration branch because the main branch does not yet contain the required runner scripts.
- Prevent the agent process from inheriting the operator's home-directory configuration or ambient credentials.
- Keep provider API keys, GitHub credentials, cloud credentials, proxy credentials and publisher credentials out of the agent environment by default.
- Add deterministic tests for accepted/rejected refs, directory isolation and environment filtering.
- Keep all work on a feature branch based on the current MVP integration branch.

## Requirements Addressed

- Explicit allowlist for `main` and `feat/phases-2-8-mvp-integration`; arbitrary refs and production-like refs are rejected.
- Isolated OpenCode home and XDG/Windows config, data, cache and state locations.
- Minimal inherited environment containing only selected process/OS essentials.
- No provider secret is allowlisted in this initial policy.
- Fail-closed validation for missing PATH, incomplete isolated-home configuration, relative paths, directories outside the isolated home, and symlink escapes.

## Implementation Details

Added `scripts/runner/local_runtime_policy.py` with:
- `validate_dev_base_ref`
- `prepare_isolated_home`
- `build_agent_environment`
- `LocalRuntimePolicyError`

Added `tests/test_local_runtime_policy.py` covering the branch allowlist, directory creation, credential and user-home filtering, and invalid/missing environment inputs.

The policy and runtime-source helpers are not yet wired into a local coordinator. The shared lock is wired into the GitHub Actions workflow, but the workflow has not been manually dispatched and no live lock was acquired during this work. This is deliberate: local execution remains inactive until the coordinator, runtime pinning and child-process isolation are fully integrated and reviewed.

## Files Changed

- `scripts/runner/local_runtime_policy.py`
- `tests/test_local_runtime_policy.py`
- `documentation/implementation/pr-reports/PR-40-completion-report.md`

## Architecture and Design Decisions

The agent receives a fresh home/config/data/cache/state root, not the user's normal home directory. Only a small set of OS/process variables is inherited. No GitHub, provider, OpenCode-auth, cloud, proxy-auth or publisher credentials are passed through. The DEV base ref is validated against an exact allowlist before any future sync or worktree operation.

The existing MVP execution-reporting and CRCE services remain the intended reporting/continuity contracts. This PR does not create parallel report or checkpoint schemas.

## Tests Executed

- Inspected the target branch's existing execution-reporting, domain model, checkpoint snapshot, CI and OpenCode architecture interfaces.
- Added seven deterministic pytest cases in `tests/test_local_runtime_policy.py`, including rejection of paths outside the isolated home and symlink escapes. Added seven tests in `tests/test_runtime_bundle.py` for immutable commit identity, dirty checkout rejection, missing scripts, path traversal and symlink rejection. Added twenty-one tests in `tests/test_shared_lock.py` for shared-lock acquisition, released-lock reacquisition, local/Actions contention, heartbeat ownership rechecks, compare-and-swap failures, local OS-lock exclusion, exact-owner release and stale recovery. Added twelve tests in `tests/test_shared_lock.py` for atomic acquisition, contention, branch/repository restrictions, ownership loss, heartbeat CAS failure, exact-owner release and stale recovery guards.
- No local Python test command was run. The initial five-test implementation passed the PR CI suite on Python 3.11, 3.12 and 3.13. The two additional regression tests covering out-of-root paths and symlink escapes also passed on Python 3.11, 3.12 and 3.13 in follow-up run 52504169088.

## Test Results

The initial implementation passed GitHub Actions on Python 3.11, 3.12 and 3.13, including report validation, secret/database checks, compilation, workflow YAML validation and the deterministic test suite. The 200-test suite, including local OS-lock and local/Actions contention tests, passed on Python 3.11, 3.12 and 3.13 in run 52506330471. The two isolation regression tests passed in follow-up run 52504169088 on Python 3.11, 3.12 and 3.13. The first runtime-bundle test run exposed a fixture-escaping defect in five tests (174 passed, 5 failed); the fixture was corrected and the complete repository suite then passed in run 52504713339 on Python 3.11, 3.12 and 3.13 (179 passed on each version). This latest run was push-triggered, so the PR-only completion-report validation job was skipped; the earlier PR-triggered run passed that job for the preceding report revision. No local workstation test is claimed. No local workstation or OpenCode process test was performed.

## Static Analysis and Quality Checks

The new modules use standard-library Python only and introduce no dependency. The new tests use the repository's existing pytest dependency. GitHub CI will run the full test suite and compile the repository sources.

## Security and Secrets Checks

The environment builder allowlists OS/process variables and deliberately excludes:
- GitHub/GH CLI tokens and Actions variables;
- provider API keys, including Groq/OpenAI keys;
- OpenCode auth/config override variables;
- cloud credentials;
- proxy variables that may contain credentials;
- inherited HOME/USERPROFILE values.

The isolated home is created separately. The environment builder verifies that each config/data/cache/state directory resolves to its exact dedicated child path and rejects symlink escapes. This is a policy primitive, not yet proof of complete runtime isolation: the eventual launcher must use it, pin the executable/runtime source, and test the actual child process environment and filesystem visibility.

## CI/CD Evidence

PR #40: https://github.com/bc-austine/DVB-AROS-DEV/pull/40

Initial CI run 52503593371 passed all four jobs. Isolation hardening passed all three Python matrix jobs in run 52504169088. After fixing the runtime-bundle test fixture, all 179 repository tests passed on Python 3.11, 3.12 and 3.13 in run 52504713339. These matrix runs were push-triggered, so their PR-only completion-report validation job was skipped; the initial PR-triggered run passed that validation job for the earlier report revision. The latest run also compiled all Python modules and parsed the updated workflow YAML successfully. The report-validation job was skipped because this was a push-triggered run; the earlier PR-triggered run passed that check for the previous report revision.\n\n- Initial CI: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52503593371\n- Isolation regression CI: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52504169088\n- Runtime-bundle CI: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52504713339\n- Shared-lock and workflow CI: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52505378969\n- Compare-and-swap, local OS lock and final 200-test matrix: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52506330471

## Known Limitations

- The local policy, runtime-source verifier, OS lock and shared lease are primitives; they are not yet integrated into a complete local coordinator. No sync, CRCE restore, OpenCode launch or local publication has been enabled.\n- The GitHub Actions shared-lock workflow has not yet been manually dispatched. Live GitHub API permissions, real lock acquisition/release and fallback behaviour remain unverified.\n- The local OS lock has been tested in the Linux CI environment; Windows and macOS execution remain unverified.\n- The immutable source check is a gate, not yet a launcher guarantee; the coordinator must create and use the verified checkout for both executor and publisher, and must keep it separate from the agent task worktree.
- No shared lock, heartbeat, process supervision, trusted publisher, source-version pinning or durable local failure recovery is implemented by this PR.
- No local runner was started.
- No provider authentication or model invocation was attempted.
- An isolated environment does not, by itself, sandbox filesystem access; OpenCode permission policy and a dedicated workspace remain necessary.
- The current base-ref allowlist is deliberately narrow and requires reviewed changes to expand.

## Outstanding Issues and Blockers

Issue #38 remains open. Outstanding work includes immutable executor/publisher source identity, secure task-worktree design, shared Actions/local locking, atomic acquisition and ownership-loss handling, stale-lock recovery, independent fallback reporting, durable CRCE publication, deterministic race/failure-injection tests and cross-platform CI.

## Deviations from the Approved Task

This is a deliberately limited first implementation slice. It does not port PR #3 wholesale and does not activate local execution. The work is based directly on `feat/phases-2-8-mvp-integration`.

## Handover and Recommended Next Steps

1. Review the new policy helpers and confirm the exact DEV base-ref allowlist.
2. Wait for and inspect PR CI results; correct any failures.
3. Implement a pinned immutable runtime bundle used by both executor and trusted publisher.
4. Integrate the isolated environment into the coordinator and add tests that inspect the real child process environment and credential discoverability.
5. Implement and test shared lock, heartbeat, ownership loss, stale recovery and independent reporting before any local smoke test.

## Approval Required

PR #40 is a draft proposal for independent review. It must not be approved or merged without explicit Project Director authorisation. Local OpenCode execution remains inactive. No release, deployment, PROD operation or DEV-to-PROD promotion occurred.
