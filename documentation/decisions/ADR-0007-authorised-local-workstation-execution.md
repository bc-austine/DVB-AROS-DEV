# ADR-0007: Authorised local workstation execution for the Development Plane

- **Status:** Accepted direction for DEV implementation; operational activation pending
- **Date:** 29 December 2026
- **Decision owner:** Project Director
- **Related:** ADR-0006; OpenCode GitHub Actions Runner Architecture; Issue #38

## Context

The current MVP branch's OpenCode instructions describe an Actions-only execution model. The Project Director has directed that the HP ProBook 450 G6 running Ubuntu under WSL be supported as an authorised local Development Plane workstation. The existing draft local-runtime PRs are materially divergent from the MVP integration branch and are not safe to merge wholesale.

## Decision

1. Retain ephemeral GitHub Actions as a supported execution environment.
2. Extend the target architecture to support explicitly authorised local Windows, macOS and Linux Development Plane workstations through the same governed coordinator and evidence protocol.
3. Require a shared atomic DEV execution lease across Actions and local runners, plus a local OS process lock. Acquire ownership before repository synchronisation, project-context refresh, CRCE restoration or OpenCode launch.
4. Keep OpenCode isolated from GitHub write credentials, GitHub CLI authentication, lock credentials, publisher credentials and all PROD credentials. A separate trusted publisher may publish only validated DEV patches and open PRs.
5. Preserve the mandatory execution report, CRCE checkpoints, logs, change summaries, test evidence, recovery diagnostics and all terminal execution states.
6. Enforce verified free inference only. Optional providers require explicit enablement and current evidence of genuinely independent free quota. No paid fallback, credits, auto-recharge, account rotation or quota evasion.
7. Preserve Project Director authority. No agent or publisher may approve, merge, release, deploy or promote to PROD.
8. Treat the local workstation capability as **not operational** until automated lock/security/failure tests, executor/publisher version alignment, cross-platform CI, controlled local and Actions smoke tests, independent review and explicit Project Director activation approval are complete.

## Consequences

- The HP workstation can become an additional governed Development Plane execution target without making Operations Plane availability depend on it.
- Actions and local runners must share one coordination protocol; Actions concurrency alone is insufficient.
- The implementation must prove lock safety, credential isolation, process supervision and recovery before activation.
- Existing PR #2 and PR #3 remain draft source material. Their branch history must not be merged wholesale into the current MVP integration branch.
- The zero-budget policy and DEV/PROD separation remain unchanged.
- This decision authorises implementation and validation work only; it does not authorise running OpenCode tasks locally, merging PRs or changing PROD.
