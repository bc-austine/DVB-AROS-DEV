# Local OpenCode Runtime Quick Start

This guide provisions the DEV-only local runner. It does not grant PROD access or merge/release/deploy authority.

## Prerequisites

- Windows 10/11, macOS or a supported Linux distribution.
- Git, Python 3.11+, Node.js 22+, npm and GitHub CLI.
- An existing clean clone of bc-austine/DVB-AROS-DEV.
- GitHub CLI authenticated with a DEV-only account/token that can create and delete the shared coordination ref, push DEV task/checkpoint branches and create DEV pull requests. The publisher needs Contents write and Pull requests write on DEV only. Actions read is also needed if you use the stale-lock recovery helper to inspect an Actions run.
- OpenCode authentication to the built-in free catalogue. Optional external free providers remain disabled until their independent free terms and credentials have been reviewed and configured.

The local OpenCode process is never given the GitHub CLI token. The coordinator invokes gh separately.

## Initial checkout

If this PC does not yet have the DEV repository, authenticate GitHub CLI first, then make the initial clone and select the approved base branch:

    gh repo clone bc-austine/DVB-AROS-DEV
    cd DVB-AROS-DEV
    git switch main

Initial clone is a one-time workspace setup. All subsequent fetches, fast-forward updates, context refreshes and task worktree creation are performed by the managed launcher only after it acquires the shared lock.

## Provisioning

Linux/macOS:

    bash scripts/runner/provision-local.sh

Windows PowerShell:

    .\scripts\runner\provision-local.ps1

Provisioning installs project Python dependencies into ~/.dvbaros/venv (Windows: %USERPROFILE%\.dvbaros\venv) and the pinned OpenCode CLI 2.6.4 under the user npm prefix if a matching CLI is not already available. It does not fetch/pull the repository or load task context. Add the user npm bin directory to PATH if necessary.

## Running a task

From the root of a clean DEV checkout, create a task instruction file outside tracked source or in an approved task-input location. Then run:

Linux/macOS:

    bash scripts/runner/run-local.sh --task-id AROS-LOCAL-001 --instruction-file /absolute/path/to/task.md --allowed-path "src/**" --allowed-path "tests/**"

Windows:

    .\scripts\runner\run-local.ps1 --task-id AROS-LOCAL-001 --instruction-file C:\path\to\task.md --allowed-path "src/**" --allowed-path "tests/**"

Use only task IDs and path scopes authorised by the Project Director. The runner waits (15-second polling by default) for another local OpenCode process and for the shared DEV lock to become available. It obtains a local OS advisory lock, then acquires the shared GitHub lock. Only after both locks are held does it check worktree cleanliness, verify that the checkout is on the approved base branch, fast-forward that base, create a disposable isolated Git worktree and task branch, and load task instructions. Your primary local checkout stays on the clean base branch; the disposable task worktree is removed after successful checkpoint/PR publication. If publication fails or lock ownership is lost, the task worktree is retained for recovery. Use Ctrl+C to stop waiting. A dirty worktree blocks execution; no stash/reset/overwrite is attempted. A dirty worktree blocks execution; no stash/reset/overwrite is attempted.

## Lock behaviour and recovery

The shared lock is a fixed DEV ref, refs/heads/aros-coordination/opencode-active, whose commit contains a non-secret owner record. Acquisition is atomic because GitHub rejects creation when the ref already exists. Local heartbeat updates are fast-forward commits and verify the expected owner SHA. Lock loss stops the managed OpenCode process and prevents normal completion.

The lock is deliberately not auto-stolen on timeout. If a machine crashes or a workflow is forcibly terminated before release, an operator must first verify the owner is no longer running, inspect the owner record, and then remove the stale ref. The explicit recovery helper requires the exact lock SHA, exact owner ID and an affirmative dead-owner confirmation: scripts/runner/recover_stale_lock.py --expected-lock-sha SHA --confirm-owner-id OWNER_ID --confirm-owner-dead. It also checks the GitHub Actions run state for Actions-owned locks. For a local owner, you must independently confirm that PC's runner is no longer active. Never delete an active owner's lock. The Actions workflow releases its lock in an always-run cleanup job; hard cancellation or infrastructure failure can still require manual recovery.

The local process scan can detect processes on that PC only. Unmanaged remote PCs are outside the coordination guarantee. All AROS-managed runs must use this coordinator.

## Free model policy

The registry is scripts/runner/free_providers.json. Only enabled, verified-free entries are eligible. Registry verification expires after 30 days; stale routes are automatically disabled until their free-tier terms are rechecked and the verification date is refreshed. All current built-in OpenCode routes share the same opencode-account quota scope, so an account-wide quota error will not rotate among them. A model-scoped unavailability can move to another model in the same provider only before any tool has run. An independent provider may be added only after its free tier is verified and the user separately configures its free credentials. Ambiguous 429/rate-limit errors are treated as provider-wide. There is no paid fallback, credit purchase, trial-credit route or account rotation.

## Outputs and limits

Execution evidence is written under .aros-runner/local-output/. The agent does not receive GitHub CLI credentials and does not push or create PRs. After the agent exits, the separate trusted publisher runs in a clean temporary Git worktree, validates the patch, pushes a review branch and creates a PR for successful tasks; unsuccessful tasks are preserved as checkpoint branches. The publisher token is retrieved only after the agent process has stopped. No merge, release, deployment or PROD promotion occurs.

The runtime foundation and cross-platform tests must pass before local execution is considered production-ready. A successful local smoke run and independent review are still required.


## Optional independent provider: Groq

An optional Groq route is defined in opencode.json and the free-provider registry. It is disabled by default until a separate Groq free account and API key are configured. Groq's official rate-limit documentation exposes a Free Plan limits table and states that limits apply at organisation level; at the 19 December 2026 verification, GPT-OSS 120B is listed at 10 requests/minute, 100 requests/day, 8,000 tokens/minute and 200,000 tokens/day. These values can change and are not a service guarantee. Do not upgrade to the paid Developer tier or add a payment method. Review Groq's current data/privacy terms before sending repository source to it.

To activate after reviewing the provider terms:

1. Create a Groq API key on the free plan. Never send the key to ChatGPT or commit it.
2. Set GROQ_API_KEY in the local user's protected environment. For GitHub Actions, add a repository Actions secret named GROQ_API_KEY. The key is passed only to the OpenCode child process; GitHub write/lock credentials are excluded.
3. Change only the Groq route's enabled flag to true in scripts/runner/free_providers.json after confirming the free tier is still available.
4. Keep quota_scope as groq-organisation. Groq documents organisation-level rate limits; models under that account must share the same quota scope.
5. Test with a non-sensitive DEV task and verify model-failover.json records the provider switch.

If the free tier is unavailable, the account asks for payment details to activate the selected tier, or the terms are unsuitable, leave Groq disabled. No automatic paid upgrade or billing fallback is permitted.
