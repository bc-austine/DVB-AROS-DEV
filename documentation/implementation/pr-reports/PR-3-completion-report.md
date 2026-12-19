# PR Completion Report — Distributed OpenCode Runtime Foundation

## Executive Summary

Implemented the first executable foundation for the Project Director-approved local OpenCode runtime and shared execution coordination. The branch adds a GitHub-backed lock implementation, local process/advisory locking, a local launcher and provisioners, free-provider quota classification and a GitHub Actions lock/cleanup path.

## Scope Delivered

- Cross-platform local preflight/provisioning scripts for Windows PowerShell and macOS/Linux shell.
- Local launcher wrappers and managed runner entry point.
- Atomic shared DEV lock creation through the GitHub Git database/ref API.
- Local native/Node OpenCode process detection, OS advisory lock and process-tree termination on lock loss or interruption.
- Lock-before-fetch, fast-forward sync and task-instruction read order in the local launcher; agent work runs in a disposable task worktree.
- Provider registry, quota-scope classification and bounded pre-work failover.
- Actions lock acquisition before checkout, lock verification before agent/publisher checkout and owner-SHA-checked cleanup.
- Cross-platform CI matrix for Windows, macOS and Linux.

## Security and Budget

- No paid provider or compute service added.
- The built-in OpenCode model entries share one quota scope; provider-wide exhaustion does not trigger same-provider model rotation.
- Optional Groq GPT-OSS 120B route is registered as verified-free but disabled until a separate free account/key is configured and its terms are reviewed; the generic provider template remains disabled and unverified.
- OpenCode child environment excludes GitHub and coordinator credentials; only the explicitly allowlisted optional inference key can be passed to the model process.
- No PROD access, merge, release, deployment or promotion is added.

## Validation

An earlier six-job runtime matrix passed on Ubuntu, Windows and macOS with Python 3.11 and 3.12. The existing Phase 1 CI passed on Python 3.11, 3.12 and 3.13. A fresh expanded matrix (including shell, PowerShell and JSON validation) is queued for the latest code. No claim of final latest-commit CI success or end-to-end operation is made in this report.

## Known Limitations / Outstanding Work

- The shared lock uses a fixed ref and conservative manual stale-lock recovery; hard workflow termination may require an operator to inspect and remove a stale lock using the explicit recovery helper. The helper refuses to clear an active Actions run and requires exact owner/SHA confirmation.
- Local process detection covers the local PC only; remote unmanaged OpenCode processes cannot be detected.
- The Actions lock is held through the agent/publisher chain and released in an always-run cleanup job; hard runner loss can leave a stale lock. Local locks are heartbeated during agent execution and released after trusted publication.
- External provider credentials and provider-specific authentication have not been enabled or tested.
- Local publication uses the existing trusted publisher from a clean temporary worktree; a real GitHub push/PR smoke test is still outstanding.
- Full live lock-race/failure-injection, heartbeat-loss, stale-recovery, Windows process-tree behaviour and actual local-PC smoke tests remain to be demonstrated.
- End-to-end OpenCode execution was not performed in this implementation task.

## Recommended Next Steps

Review the CI matrix, run a local dry-run on a supported PC, then conduct an explicitly authorised low-risk DEV smoke task. Inspect lock acquisition/release and evidence before considering activation. No merge or production promotion is authorised by this report.
