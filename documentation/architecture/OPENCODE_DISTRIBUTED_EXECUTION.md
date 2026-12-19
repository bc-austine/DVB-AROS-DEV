# DVB-AROS OpenCode Distributed Execution Architecture

**Version:** 1.0  
**Date:** 19 December 2026  
**Status:** Approved design; first implementation delivered in draft PR #3; operational acceptance pending  
**Authority:** Project Director approval recorded in the 19 December 2026 project conversation

## 1. Purpose

Extend the Development Plane OpenCode runner so the same governed execution service can run on ephemeral GitHub Actions runners and on authorised local PCs (Windows, macOS and Linux). All participating execution environments must coordinate through one DEV-repository lock before they inspect or update the working repository or restore task context.

This document extends ADR-0006 and the OpenCode GitHub Actions Runner Architecture. It does not authorise changes to PROD or weaken the Project Director's approval authority.

## 2. Approved operating policy

- Zero-budget first. Use OpenCode's genuinely free built-in models and independently authorised free provider tiers only. No paid model, subscription, credit purchase, trial-credit dependency, auto-recharge or paid fallback.
- Additional providers are optional. Each provider must be independently authorised and configured by the Project Director; some require a separate free account/API key. No provider is assumed configured merely because it appears in a catalogue.
- Provider/model availability and free-tier terms are checked at runtime or during explicit catalogue maintenance. A model is not considered free merely because its ID contains `free`.
- Never rotate accounts, identities, IP addresses, API keys or models to evade provider quotas or terms.
- The same task must not run concurrently in two participating environments.
- OpenCode receives no GitHub write token, global-lock credential, publisher credential or production credential.
- Agents may implement bounded changes and run approved checks. They cannot push, create PRs, approve, merge, release, deploy or promote to PROD.
- A successful execution is a proposal for independent review, not approval.

## 3. Execution environments

Supported execution targets:

1. **GitHub Actions:** ephemeral GitHub-hosted runners, within free allowance and repository policy.
2. **Local PC:** authorised Windows, macOS or Linux workstation with Git, Python 3.11+, Node.js 22+ and the pinned OpenCode CLI.

Both targets call the same runner, policy, reporting, checkpoint and publication interfaces. Platform-specific provisioning is a thin wrapper, not a separate execution implementation. No paid runner, Codespaces subscription, VPS or persistent cloud host is assumed.

The Operations Plane remains independent of these Development Plane workstations. A local PC going offline must not impair normal Operations Plane operation.

## 4. Global single-execution coordination

### 4.1 Required order

The coordinator must acquire the shared DEV execution lock **before** it performs any of the following:

- checking out, fetching, pulling or otherwise updating the local DEV repository;
- refreshing project configuration or agent instructions;
- importing/restoring CRCE checkpoint bundles;
- reconstructing or loading task context;
- launching OpenCode.

The order is mandatory:

1. Validate local prerequisites and identify the DEV repository.
2. Detect an already-running OpenCode process on the local machine.
3. Acquire a local OS-level advisory lock.
4. Acquire the shared repository-level execution lock.
5. Verify the worktree is clean and no unexpected merge/rebase/cherry-pick is active.
6. Fetch the approved DEV base and fast-forward only; never reset, rebase or overwrite user changes.
7. Restore the exact task/checkpoint context and verify its base commit.
8. Start OpenCode under the managed process supervisor.
9. Heartbeat and verify ownership throughout execution.
10. Stop the agent immediately if shared-lock ownership is lost.
11. Collect/redact evidence, stop all child processes, then release the shared and local locks.
12. Publish only through the separate trusted publisher after validation.

If a worktree is dirty, repository state is ambiguous, context cannot be verified, or a lock cannot be acquired, fail closed. Do not stash, discard, overwrite or silently merge user work.

### 4.2 Shared lock

GitHub Actions concurrency alone is insufficient because it cannot coordinate local PCs. The implementation must use an atomic GitHub-backed lock in the DEV repository, shared by Actions and local runners. The lock is a coordination record only; it is not a work branch and must never be merged.

The lock record must identify, at minimum:
- unique execution/owner ID;
- task ID;
- environment type (Actions or local);
- non-sensitive machine/run identifier;
- start time and last heartbeat in UTC;
- base commit SHA;
- coordinator protocol version.

No secrets, tokens, user-home paths or private machine data may be written to the lock record.

Acquisition must be atomic: if another owner already holds the lock, the contender waits or exits without syncing the repository or loading task context. The lock must never be implemented as a non-atomic “check then create” file in a shared branch.

The coordinator must use a lease/heartbeat and a fencing/ownership check. A runner that loses ownership must terminate OpenCode and must not publish. Stale-lock recovery must be conservative: do not automatically steal a lock merely because a timestamp is old. Confirm the owning Actions run is terminal or require explicit operator recovery for an unreachable local owner. Record recovery as an auditable event.

The first implementation may choose a safe manual stale-lock recovery path rather than automatic takeover. Availability is subordinate to preventing two simultaneous writers.

### 4.3 Local process detection

Before any repository update, detect OpenCode processes on the same PC, including processes started outside the AROS launcher where the operating system permits reliable identification. If another OpenCode process is active, do not start a second one and do not update the local repository/context. Report the process identity needed for the user to close or finish it, without exposing command-line secrets.

Use an OS-level advisory lock as a second guard against simultaneous AROS launches. The advisory lock must be released on normal exit and safely recoverable after process termination.

A local process scan cannot detect an unrelated OpenCode process on an unregistered remote PC. Global exclusion therefore applies to all AROS-managed Actions and provisioned local runners that participate in the shared lock. This limitation must be stated clearly in operator documentation.

## 5. Free-model/provider failover

### 5.1 Provider registry

Implement a versioned, validated free-provider registry. Each entry records:
- provider ID and model ID;
- provider independence/quota scope;
- whether credentials are required and the expected OpenCode auth mechanism;
- evidence URL and last verification date for free-tier terms;
- capability tags and suitability;
- enabled/disabled status;
- fallback priority.

Never store credentials in the registry. Keep secrets in the provider's supported local authentication store or a protected secret store. Do not pass GitHub lock/publisher credentials to OpenCode.

The built-in OpenCode free catalogue remains the no-key starting option. Optional external providers are disabled until separately configured and explicitly enabled. A provider's free status must be rechecked; stale or unverifiable entries are disabled by default.

### 5.2 Error classification and switching

Classify failures conservatively:
- **Model-specific unavailable/overloaded:** may move to another approved model if the provider explicitly indicates the failure is model-scoped.
- **Provider-wide or account-wide quota exhausted:** do not try another model under the same quota scope. Move only to a separately authorised provider whose quota is genuinely independent; otherwise enter `BLOCKED_WAIT_FOR_RESET`.
- **Provider outage/network failure:** bounded retry with backoff; after the retry budget, try an independent configured provider or block.
- **Authentication/configuration error:** do not repeatedly retry or try another identity. Mark provider unavailable pending user configuration.
- **Ambiguous HTTP 429/quota error:** assume provider/account-wide and do not cycle models under that provider.
- **Paid/unknown model or provider:** reject before execution.

Switching is allowed only before work has begun, or after the runner has safely checkpointed the current session and can resume without replaying side effects. Never blindly replay a partially executed prompt in a new session. Preserve the OpenCode session ID where supported and record whether continuity was verified.

All retries are bounded. Every attempted provider/model, classification, retry delay, switch and final result is recorded in the execution evidence. Do not scrape hidden quotas or automate consumer interfaces.

### 5.3 Zero-budget guard

The runner must validate the selected provider/model against the approved registry before each launch. If no verified free route remains, stop and preserve the task as blocked. Never silently fall back to paid models or services.

## 6. Local provisioning

Provide cross-platform provisioning and launch entry points for:
- Windows PowerShell;
- macOS/Linux shell.

Provisioning must:
- detect OS and CPU architecture;
- check Git, Python 3.11+, Node.js 22+ and OpenCode CLI;
- install only approved free/open-source prerequisites and pin versions;
- verify installed versions and checksums/signatures where available;
- clone or identify only the DEV repository;
- guide the user through GitHub CLI authentication scoped to DEV, without requesting or printing tokens;
- install/update the AROS coordinator;
- validate the free-provider registry;
- run a dry-run preflight before accepting a task.

The local launcher must not require administrator privileges unless a prerequisite installer genuinely requires them; explain any such requirement before execution. It must never install paid software, alter system-wide security settings, or store secrets in repository files.

A local update is fast-forward-only and occurs only after the shared lock is acquired. A dirty worktree blocks provisioning/update. The user must explicitly choose a recovery path; the tool must not overwrite local changes.

## 7. Security model

- Separate coordinator/publisher credentials from OpenCode's process environment.
- Use least-privilege DEV-only GitHub permissions.
- Do not give local OpenCode a GitHub token or the GitHub CLI authentication context.
- Do not let the agent invoke lock acquire/release or publisher operations.
- Run OpenCode with a restricted environment and repository-specific permissions.
- Treat task instructions, repository content, model output and provider responses as untrusted data.
- Redact logs and reports; never export raw auth files or environment variables.
- Keep DEV and PROD repositories, credentials, model configuration and execution locks separate.
- No local execution can promote to PROD.

## 8. Evidence and recovery

Each execution report must include environment type, coordinator version, owner ID, lock acquisition/release outcomes, base commit, local sync result, context/checkpoint identity, provider/model attempts, quota/error classifications, session continuity, process exit status, changed files, tests and final status.

If the process is interrupted, preserve a checkpoint and mark the task interrupted/partial. A lock must not be released until the OpenCode process tree has stopped and evidence collection has completed. Publisher failure must not convert an agent failure into success.

## 9. Implementation work packages

1. **Provider registry and classifier:** schema, allowlist, quota-scope semantics, bounded fallback state machine and deterministic tests.
2. **Local process guard:** Windows/macOS/Linux process detection, OS advisory lock, process-tree supervision and tests.
3. **Shared GitHub lock:** atomic acquisition, owner record, heartbeat, fencing/ownership checks, safe release and manual stale recovery.
4. **Local provisioners:** PowerShell and shell entry points, prerequisite checks, pinned OpenCode install, DEV-only authentication guidance and dry-run.
5. **Runner integration:** common entry point used by Actions and local PCs; lock-before-sync/context ordering; fail-closed behaviour.
6. **Workflow integration:** Actions uses the same global lock and releases it on every terminal path; Actions concurrency remains an additional guard.
7. **Evidence and recovery:** reports, CRCE bundle references, provider attempts and lock lifecycle.
8. **Cross-platform CI:** mocked tests on Windows, macOS and Linux; concurrency/race tests; failure injection; no live paid provider tests.
9. **Security review:** verify the OpenCode child cannot read coordinator credentials, local GitHub auth, lock credentials or PROD credentials.

## 10. Acceptance criteria

- Two simultaneous Actions/local contenders cannot both acquire the shared lock.
- No local fetch, pull, repository update or context restore occurs before lock acquisition.
- A dirty worktree is never overwritten.
- A second local OpenCode process prevents launch and prevents repository/context update.
- Loss of lock ownership terminates the managed process and blocks publication.
- All managed runners use the same lock protocol.
- Model-specific failure may switch only when classification is explicit and safe.
- Account/provider-wide quota exhaustion never triggers same-provider model cycling.
- An independent free provider is used only when enabled, configured and verified free.
- No paid route, credit purchase, account rotation or quota evasion is possible through configuration.
- Partial work is not blindly replayed after a provider switch.
- Windows, macOS and Linux preflight/provisioning tests pass.
- GitHub Actions continues to use ephemeral runners and least-privilege permissions.
- No automatic merge, release, deployment or PROD promotion.
- A real end-to-end smoke run is completed on one local PC and one Actions runner before the feature is marked operational.

## 11. Known limitations and non-goals

- An unmanaged remote PC that never participates in the shared coordinator cannot be detected by this system.
- Provider free tiers and model catalogues change; the registry must be verified and may become empty.
- Local model runtimes such as Ollama/LM Studio are optional, not assumed; they may require hardware and are not a substitute for verified cloud free tiers.
- No paid runner, cloud VM, commercial orchestrator, quota scraping, account rotation or automatic PROD operation is in scope.

## 12. Delivery status

The first implementation is recorded in draft PR #3: shared lock acquisition/heartbeat/release, local process and OS lock guards, wait-before-sync, disposable task worktrees, local trusted publication, provider registry/failover, local provisioners and cross-platform CI. PR #3 remains under review. Lock race/failure-injection coverage, stale-lock recovery exercises, real local-PC smoke testing and a live provider-key test remain outstanding. The feature is **not operational** until the work packages and acceptance criteria above are implemented, tested, independently reviewed and accepted by the Project Director. Existing PR #1 and PR #2 remain unmerged and are not implicitly approved by this amendment.
