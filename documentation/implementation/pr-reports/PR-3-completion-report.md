# PR Completion Report — Distributed OpenCode Runtime Foundation

## Executive Summary

This PR delivers the first executable foundation for distributed OpenCode execution across GitHub Actions and authorised local Windows, macOS and Linux PCs. It adds shared execution coordination, local process supervision, isolated task worktrees, trusted local publication, free-provider failover and cross-platform provisioning. This is a reviewable implementation foundation, not an operational acceptance or production release.

## Objectives and Scope

Implement the Project Director-approved requirements from ADR-0007 and OPENCODE_DISTRIBUTED_EXECUTION.md while preserving the zero-budget rule, DEV/PROD separation, least privilege and approval gates. The work is limited to the DEV repository. It does not modify PROD, merge PRs, release software, deploy services or promote any changes.

## Requirements Addressed

- Coordinate GitHub Actions and participating local PCs through one atomic DEV lock.
- Wait for active local OpenCode processes and other managed runs before synchronising the repository or loading task context.
- Acquire the local OS lock and shared GitHub lock before fetch/fast-forward, context restoration or task worktree creation.
- Keep the primary local checkout clean by running agent tasks in disposable worktrees.
- Stop the managed process tree if local shared-lock ownership is lost or the runner is interrupted.
- Use a free-only provider registry with independent quota scopes, bounded retry and no cycling through exhausted provider quotas.
- Provide local provisioning and launch wrappers for Windows, macOS and Linux.
- Keep GitHub credentials out of the OpenCode process and run trusted publication separately.
- Preserve checkpoints and PR review; never merge or deploy automatically.

## Implementation Details

Added the shared GitHub ref lock and owner record, local OS advisory lock, native/Node OpenCode process scanner, waiting loop, lock heartbeat, ownership verification, process-tree termination and explicit stale-lock recovery helper. The local launcher validates the exact DEV origin, checks the main worktree is clean, fast-forwards main only after locking, creates an isolated task worktree and reads task instructions only after the lock is held.

The local trusted publisher runs after the OpenCode process has exited. It uses a separate clean Git worktree, retrieves the GitHub CLI token only for the publisher process, validates the patch and creates a review PR for successful work or a checkpoint branch for unsuccessful work. The task worktree is removed after successful publication and retained if publication or lock handling fails.

The provider registry includes the OpenCode free catalogue and an optional Groq GPT-OSS 120B route. Groq is registered as a separate organisation quota scope but remains disabled until a separate free account/key is configured and its terms are reviewed. Provider verification expires after 30 days. Quota exhaustion blocks the entire quota scope; the runner will not return to a previously exhausted scope. Transient provider outages receive one bounded backoff retry. Model switching is not allowed after tool execution has begun.

## Files Changed

- .github/workflows/opencode-task.yml
- .github/workflows/distributed-runtime-ci.yml
- AGENTS.md
- opencode.json
- scripts/runner/distributed_runtime.py
- scripts/runner/run_local.py
- scripts/runner/execute_opencode.py
- scripts/runner/free_model_failover.py
- scripts/runner/free_providers.json
- scripts/runner/provision-local.sh
- scripts/runner/provision-local.ps1
- scripts/runner/run-local.sh
- scripts/runner/run-local.ps1
- scripts/runner/recover_stale_lock.py
- scripts/runner/publish_execution.py
- tests/test_distributed_runtime.py
- documentation/architecture/LOCAL_OPENCODE_QUICKSTART.md
- documentation/architecture/OPENCODE_DISTRIBUTED_EXECUTION.md
- documentation/architecture/OPENCODE_GITHUB_ACTIONS_RUNNER.md
- documentation/implementation/pr-reports/PR-3-completion-report.md

## Architecture and Design Decisions

GitHub Actions concurrency is retained as an additional guard but is not treated as a cross-device lock. Shared acquisition uses atomic GitHub ref creation; local heartbeats advance the lock commit and verify the expected owner. Actions verifies lock ownership before agent checkout and before publisher checkout. Stale locks are never automatically stolen. The recovery helper requires the expected lock SHA, exact owner ID and affirmative human confirmation; it also refuses recovery while the owning Actions run is active.

The OpenCode process receives no GitHub lock/publisher token. Only the explicitly allowlisted optional inference credential can be passed to the model process. The local publisher obtains its GitHub credential only after the agent has stopped. DEV and PROD identities remain separate.

## Tests Executed

An earlier six-job runtime matrix passed on Ubuntu, Windows and macOS with Python 3.11 and 3.12 before the latest hardening changes. The existing Phase 1 CI also passed on Python 3.11, 3.12 and 3.13 on that earlier implementation snapshot.

A subsequent CI run identified a Python string-literal syntax error in the Windows process-scanner command. That error has been corrected. The PR completion report validator also identified missing required section headings; this report has been rewritten to meet the repository validator. A fresh expanded matrix is being run against the corrected code.

## Test Results

The earlier cross-platform matrix and Phase 1 suite passed on their recorded commits, but they do not validate every subsequent change. The latest commit's CI result must be checked before this PR is accepted. The expanded matrix now includes Python compilation, runtime tests, JSON configuration validation, shell syntax validation and PowerShell parser validation on the relevant operating systems.

No real local-PC end-to-end task or live Groq-key failover test has been performed in this environment. No claim of operational readiness is made.

## Static Analysis and Quality Checks

The workflow compiles all runner Python modules and tests. It validates opencode.json and free_providers.json as JSON, runs bash -n against the POSIX provisioners/launchers, and parses the PowerShell scripts with the Windows PowerShell language parser. The main project CI separately validates the OpenCode workflow YAML and runs the deterministic test suite.

## Security and Secrets Checks

No secrets, API keys or tokens were committed. The Groq route is disabled by default. The OpenCode child environment excludes GitHub tokens, publisher credentials and coordinator credentials; GROQ_API_KEY is the only optional provider key explicitly allowlisted. The publisher environment is minimised and is created only after the OpenCode process exits. The local runner and provisioners reject any repository other than bc-austine/DVB-AROS-DEV. No PROD repository or credential is accessed.

## CI/CD Evidence

The cross-platform runtime workflow is .github/workflows/distributed-runtime-ci.yml and runs a six-way OS/Python matrix. Earlier matrix run 50532534833 completed successfully for the six runtime jobs. Later runs exposed issues described in Tests Executed and are being superseded by the corrected latest run. The latest CI checks on this PR are authoritative for acceptance; earlier green runs must not be treated as proof that the final commit passed.

## Known Limitations

- A non-participating remote PC or an unmanaged OpenCode process on another device cannot be detected. The global guarantee applies to participating AROS-managed runners.
- The local process scan covers the current PC. It waits for existing OpenCode processes before proceeding.
- Stale shared locks require explicit operator recovery after verifying the owner is no longer active.
- Free-provider availability, quotas and terms change. Routes older than 30 days are automatically disabled until reverified.
- Groq remains disabled until the user configures a free API key and reviews the provider's data/privacy terms.
- Local execution requires Git, Python 3.11+, Node.js 22+, npm and GitHub CLI. Initial clone and GitHub authentication are user-controlled setup steps.

## Outstanding Issues and Blockers

- The latest expanded CI matrix must complete successfully after the syntax and report-validation fixes.
- A real local-PC smoke task is required to validate installation, process waiting, lock acquisition/release, worktree cleanup and trusted PR publication.
- Live Groq authentication and model failover remain untested because no provider key has been configured.
- Lock race/failure-injection and stale-recovery exercises need to be performed before operational activation.
- The user must configure a DEV-only GitHub CLI credential with the required DEV Contents and Pull requests permissions on any local PC that will publish PRs.

## Deviations from the Approved Task

No scope expansion into PROD, paid services or autonomous deployment occurred. The implementation keeps Groq disabled until credentials and terms are reviewed, because no user provider key was supplied. Local publication is performed by a separate trusted process after the agent exits, rather than by OpenCode.

## Handover and Recommended Next Steps

First review the latest PR checks and resolve any remaining failures. Then, on one authorised local PC, follow LOCAL_OPENCODE_QUICKSTART.md, provision the pinned toolchain, and run a low-risk DEV smoke task with narrow allowed paths. Verify that a second local process and a second managed runner wait, that no fetch/context read occurs before lock acquisition, and that the publisher creates only a review PR or checkpoint branch. Configure Groq only if its free plan and data terms are acceptable. Expand concurrency and stale-lock recovery tests before marking the runtime operational.

## Approval Required

This is a draft implementation PR for independent technical review. The Project Director must approve any merge into the runner implementation branch. PR #1 and PR #2 remain unmerged. No merge to main, release, deployment, production operation or DEV-to-PROD promotion is authorised by this report.
