# ADR-0006: OpenCode Execution on Ephemeral GitHub Actions Runners

- **Status:** Accepted as a Project Director-approved requirement; implementation in progress
- **Date:** 19 December 2026
- **Decision owner:** Project Director
- **Technical recommendation:** Technical Lead & Solution Architect

## Context

DVB-AROS requires a repeatable, auditable coding-agent execution environment that remains zero-budget and independent of the Operations Plane. The original Actions-only boundary is retained as the baseline; the Project Director subsequently approved an extension to authorised local Windows, macOS and Linux Development Plane workstations. ADR-0007 defines that extension and supersedes this ADR only on execution-target scope. The mandatory Execution Report and Recovery Protocol and PR-based independent review remain in force.

The existing DEV repository contains a local SQLite-backed CRCE checkpoint foundation, a provider-independent coding-agent contract with a dry-run adapter, a task orchestrator, audit/evidence repositories, PR completion-report requirements and initial CI. The DEV branch now contains the OpenCode runner wrapper, isolated publisher, structured reporting, portable CRCE checkpoint export/import/restore and PR completion-report generation. Live workflow activation, automatic AROS workflow-run reconciliation and AFNB notification integration remain pending.

## Decision

1. OpenCode runs on ephemeral GitHub-hosted `ubuntu-latest` runners as the baseline execution target. Authorised local Windows, macOS and Linux runners are additionally permitted only under the shared-coordination and security requirements in ADR-0007.
2. The runner installs OpenCode afresh for each run. The CLI is pinned to version 2.6.4; restricted file-write and test-command execution have been validated.
3. Only free model inference and existing free GitHub Actions allowances are permitted. No paid fallback, paid service, credit purchase or quota circumvention.
4. Every task receives an execution ID and produces structured progress, completion/failure reporting, Git change evidence, test evidence, diagnostics and a recoverable CRCE checkpoint.
5. The workflow handles success, partial completion, blocked execution, failure, interruption, cancellation, missing reports and evidence/publisher failures explicitly.
6. OpenCode executes with read-only repository credentials. It cannot push, create PRs, approve, merge, release, deploy or promote to PROD.
7. A separate least-privilege publisher job transfers a validated patch, creates an authorised DEV task branch and opens a PR for review. It must not execute agent-supplied code.
8. Independent CI validates the PR. A human reviewer performs technical review. The Project Director retains final approval authority.
9. An independent reporting job runs even when OpenCode fails and creates fallback diagnostics if the agent does not produce a valid report.
10. GitHub Actions artefacts are temporary evidence/transport, not the sole durable checkpoint store. Durable state is committed to a DEV checkpoint or PR branch as a portable CRCE bundle; the local CRCE import/restore service persists it into the Operations Plane database when the AROS integration consumes it.
11. AROS Event/Audit Manager reconciles workflow runs idempotently; AFNB notifications are queued only after report and checkpoint persistence.
12. No merge, release, deployment, external submission or PROD change is automated.

## Consequences

### Positive
- Reproducible execution on temporary cloud runners.
- Clear separation between agent execution and repository write privileges.
- Traceable task-to-execution-to-commit-to-PR evidence.
- Failure and interruption do not silently discard work.
- Existing CRCE, audit, evidence, CI and AFNB foundations are reused.

### Constraints and risks
- GitHub Actions free allowances and runner availability remain subject to GitHub account and repository terms.
- Free inference model availability and quotas can change. The workflow must stop safely when free inference is unavailable.
- The CRCE transfer bundle and commit-verified local import/restore service are implemented. Automatic discovery and retrieval by the live AROS Operations Plane is still required before recovery is fully hands-off.
- The publisher must validate patch paths and must never execute patch-supplied code.
- Provider credentials, if any are required by the chosen free route, must not be available to the publisher or written to logs/artifacts.
- A local AROS runtime cannot receive remote events or deliver push notifications while offline; GitHub run records remain the immediate source of truth.

## Implementation

See [OpenCode GitHub Actions Runner Architecture](../architecture/OPENCODE_GITHUB_ACTIONS_RUNNER.md). The implementation must proceed incrementally, with evidence for success and every specified failure mode. A PR for review is the normal successful delivery; merging remains a separate explicit approval.
