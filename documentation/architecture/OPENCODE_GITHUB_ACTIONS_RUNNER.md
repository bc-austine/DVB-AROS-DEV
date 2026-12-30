# OpenCode GitHub Actions Runner Architecture

**Version:** 1.0  
**Date:** 19 December 2026  
**Status:** Implementation specification — Project Director-approved operating requirements

## 1. Purpose and scope

Run OpenCode in either ephemeral GitHub-hosted `ubuntu-latest` runners or, after explicit activation, an authorised Development Plane workstation using the same governed coordinator and evidence protocol. Each run executes one bounded, authorised engineering assignment, preserves evidence and recovery state, and submits successful changes through a pull request. OpenCode must not run in Codespaces or on the Operations Plane.

This is a zero-budget design. Use only free model inference and GitHub Actions allowances already available to the repository. No paid fallback, credit purchase, paid runner, automatic top-up or quota circumvention is permitted. If free inference or Actions capacity is unavailable, stop safely and report the condition.

## 2. Authority and workflow

1. The Project Director authorises the task, scope, target base branch and acceptance criteria.
2. GitHub Actions allocates an ephemeral runner and assigns a unique execution ID.
3. OpenCode restores the latest verified task checkpoint, inspects the repository and implements only the assigned scope.
4. OpenCode records progress, changes, tests, blockers and a final machine-readable outcome.
5. A successful implementation is transferred to a separate publisher job. The publisher creates a task branch and PR; it does not merge.
6. GitHub CI independently validates the PR.
7. The Technical Lead/reviewer examines the PR and evidence and recommends acceptance or revision.
8. The Project Director retains final approval authority. Merge, release, deployment and DEV-to-PROD promotion remain separately approval-gated.

OpenCode must never approve or merge its own PR. CI success is evidence, not human approval.

## 3. Workflow isolation and permissions

Use separate jobs with separate permissions:

- **Agent job:** `contents: read` only. It receives no repository write token and cannot push, create PRs, merge or change repository settings. It runs OpenCode and produces a patch plus evidence.
- **Publisher job:** runs only after a successful agent outcome. It receives narrowly scoped `contents: write` and `pull-requests: write` permissions. It applies the patch to a clean checkout, creates a task branch, commits the changes and opens a PR for review. It must not execute scripts, tests, build steps or other code supplied by the patch.
- **Validation job:** existing CI runs on the resulting PR with read-only permissions and no model-provider secrets.
- **Reporting job:** runs with `if: always()`. It collects the agent result, job conclusion, exit code, logs, diff summary and checkpoint status. It must create a fallback failure/interruption report if OpenCode did not produce one.

Never expose the publisher token to OpenCode. Do not use `pull_request_target` to execute PR code. Fork PRs receive no secrets.

## 4. Task input and identity

Every execution has:
- `execution_id`: unique UUID generated at workflow start;
- `task_id`: stable AROS task identifier;
- `task_instruction`: bounded implementation specification;
- `base_ref`: explicitly authorised DEV base branch;
- `allowed_paths` and `max_files`: task scope controls;
- `acceptance_criteria`: machine-checkable requirements;
- GitHub repository, workflow run ID, run attempt and commit SHA.

The first delivery uses manually dispatched tasks. A later AROS integration may use a verified dispatch event. Reject missing, malformed or unauthorised task inputs. Never accept a user-supplied arbitrary base branch without an allowlist.

## 5. Execution states

The execution protocol distinguishes:
- `queued`
- `running`
- `completed`
- `partial`
- `blocked`
- `failed`
- `interrupted`
- `cancelled`

A task is not complete merely because the OpenCode process exits with code zero. Completion requires a valid structured report, a non-empty and scope-compliant change set (unless the task is explicitly documentation/research-only), successful required agent-side checks, and a publisher-created PR. Independent CI and human review remain subsequent gates.

Missing or invalid reports, process timeouts, cancelled runs, runner loss and failed publisher operations must never be treated as success.

## 6. Evidence contract

Each run produces an evidence bundle containing:
- `execution-report.json`: execution ID, task ID, status, timestamps, summary, blockers, files changed, commands/tests, exit codes, checkpoint reference, branch and PR URL when available;
- `opencode-events.jsonl`: structured `opencode run --format json` events, with secret-safe handling;
- `opencode.log`: captured standard output/error, redacted before publication;
- `changes.patch`: binary-safe Git diff for publisher handoff;
- `change-summary.txt`: changed paths, diff statistics and commit/base identifiers;
- `test-results`: exact commands and results;
- `checkpoint`: latest recoverable state and resume metadata;
- `failure-diagnostics.json`: fallback job outcome, failing step, exit code and recovery recommendation.

Evidence must distinguish agent-reported claims from independently verified facts. Do not fabricate test results, PR URLs, approvals or checkpoint success. Do not include prompts or raw session exports by default; sanitised session exports may be retained only when they are needed and have passed secret scanning.

## 7. CRCE continuity and durable persistence

The existing CRCE foundation uses local SQLite checkpoint and handover repositories. A GitHub-hosted runner is ephemeral, so its local database cannot be the sole durable store.

Before implementation, inspect and reuse the existing checkpoint service and repository contracts. Define a runner adapter that:
1. restores only a verified checkpoint matching task ID, base commit and execution lineage;
2. records progress at bounded milestones;
3. writes a portable, versioned checkpoint payload and integrity digest;
4. uploads the payload and evidence even when the agent job fails;
5. transfers successful task state to durable DEV/CRCE storage;
6. records interrupted runs as recoverable, not completed.

GitHub Actions artefacts are short-term transport/evidence, not the only durable record. Durable checkpoint state must be stored in the approved DEV/CRCE persistence mechanism and linked to the execution ID, task ID, workflow run and commit. Do not commit SQLite runtime databases, credentials or unredacted logs to Git.

## 8. OpenCode execution and permissions

Install OpenCode afresh on each runner. Pin the CLI version after compatibility testing; do not rely on an unpinned moving installer in the final workflow. Use non-interactive `opencode run --standalone --format json` and an explicit model selected from the currently available free-model catalogue.

Do not use `--auto` until the project permission policy is explicitly configured and tested. Configure least-privilege OpenCode V2 permissions:
- allow repository reads and bounded file edits;
- allow only the specific inspection and test commands needed by the task;
- deny Git push, GitHub write operations, merge, release, deployment, destructive operations, credential reads and access outside the workspace;
- do not allow arbitrary network tools or MCP integrations by default.

Model selection is provider-neutral configuration. The workflow must reject paid model IDs and must not silently fall back to a paid provider/model. If the free model cannot be selected or its quota is exhausted, record `blocked` or `failed` and stop.

## 9. Pull request lifecycle

The agent job cannot push. The isolated publisher job validates the patch paths and file limits, creates a branch named with the task/execution identifier, commits the patch and opens a **PR for review** against the authorised base branch. It adds the required PR completion report and execution evidence references. The PR description includes task ID, execution ID, report path, tests, CI expectations, limitations and outstanding approvals.

The publisher must not merge or mark the PR approved. Existing branch protection and required CI checks remain in force. A revision request creates a new bounded execution linked to the original task/PR; it must preserve prior evidence and history.

## 10. Failure and recovery behaviour

- OpenCode non-zero exit: retain diff and evidence; no PR unless a separate explicit partial-work policy authorises one.
- Blocked: record the exact missing decision/dependency and checkpoint; do not spin/retry.
- Tests fail: preserve changes and logs; do not claim success; create a remediation-ready record.
- Timeout/cancellation: reporting job runs regardless; recover only from the latest verified checkpoint.
- Missing report: reporting job creates a fallback report from runner/job metadata and marks the execution abnormal.
- Artifact upload failure: mark evidence persistence failure; do not report the task complete.
- Publisher failure: preserve the patch and report; no PR claim.
- Free inference unavailable/quota exhausted: stop; no paid fallback and no quota evasion.
- Retry only transient failures, with bounded attempts and distinct execution IDs.

## 11. Notifications and AROS integration

The reporting job publishes a concise GitHub Actions summary and preserves links to the run and evidence artefacts. AROS Event/Audit Manager later reconciles workflow completion using repository, workflow ID, run ID, attempt, task ID, branch and head SHA. Processing must be idempotent.

AFNB notification is queued only after the report and checkpoint are durably stored. Notifications distinguish completed-for-review, blocked, failed and interrupted. A notification is never an approval or executable merge action. If the AROS runtime is offline, the event remains queued for later delivery; GitHub remains the immediate source of run status.

## 12. Implementation and acceptance sequence

1. Inspect CRCE, task, evidence and audit interfaces; document the exact integration boundary.
2. Define and test execution-report and portable-checkpoint schemas.
3. Implement progress/event capture and fallback reporting.
4. Implement a provider-neutral OpenCode runner with free-only model enforcement.
5. Implement isolated patch handoff and publisher job.
6. Connect PR CI and mandatory completion-report validation.
7. Connect durable CRCE persistence and AROS workflow-run reconciliation.
8. Connect AFNB notifications after durable persistence.
9. Test success, partial, blocked, failure, timeout, cancellation, missing report, artifact failure, publisher failure and quota exhaustion.
10. Open a PR for independent review. Do not merge without explicit Project Director approval.

Acceptance requires evidence for each failure mode, proof that the agent job has no repository write permission, proof that OpenCode cannot access publisher credentials, no paid model route or fallback, and successful PR CI. No PROD changes are in scope.


## 13. Initial runner experiments (19 December 2026)

The following checks were performed on the actual DEV GitHub-hosted `ubuntu-latest` runner:

| Check | Result | Evidence |
|---|---|---|
| Install OpenCode CLI v2.6.4 | Passed | [Model availability probe](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50515926206) |
| Discover model catalogue without API credentials | Passed; ten `opencode/` free model entries listed | [Model availability probe](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50515926206) |
| Run one inference request with `opencode/deepseek-v4.1-flash-free` and no credentials | Passed; expected response returned and OpenCode JSON event reported cost 0 | [Free inference probe](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50515999876) |
| Use OpenCode file-write and shell tools | File creation and shell invocation succeeded; the test command failed because that diagnostic workspace had not installed the project dependencies | [Workspace tool probe](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50516091427) |
| Run the restricted permission configuration after project dependencies were installed | Not verified: the free-inference service returned HTTP 429 before any tool call | [Restricted tool probe](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50516241026) |

The HTTP 429 response identified the provider's free-usage limit and a retry delay of approximately 3,691 seconds. No paid route was attempted. This is an observed quota limitation, not evidence that the repository permission configuration or GitHub runner failed. Do not retry before the reported wait expires; subsequent work must still stop safely if the free quota remains exhausted.

The current project permission policy is recorded in the root `opencode.json`. Its restricted mode must be re-tested when free inference becomes available. Until that test passes, the live task runner is not accepted for production engineering assignments.


### Follow-up restricted-tool validation

A later run completed successfully with the repository's `opencode.json` deny-by-default policy, the project and development dependencies installed, and no provider credentials. OpenCode used the permitted file-write tool to create one test file under `tests/_runner_probe/`, then used the explicitly allowed `python -m pytest` shell command. The test passed (1 passed); the runner independently repeated the test and verified the file. The run's OpenCode event stream reported cost 0.

Evidence: [Restricted workspace tool probe — success](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50516442998).

This validates the selected free model's basic file-edit and test-command tool use under the current permission configuration. The earlier HTTP 429 remains a real quota condition and must be handled as a blocker; no automatic paid fallback or unbounded retry is permitted.


## 14. CRCE checkpoint persistence and restoration bridge

The runner publisher now uses the existing CRCE `CheckpointService.save` to create genuine `Checkpoint`, `HandoverPackage` and audit-event records in an ephemeral SQLite database. It exports those records as `.aros/checkpoints/<task>/<execution>/crce-bundle.json` on the durable DEV checkpoint or PR branch. No SQLite database file is committed.

The additive database schema v3 migration persists `HandoverPackage.checkpoint_ids`, which links a handover to its checkpoint without changing existing records. Version 1 and version 2 databases migrate additively to version 3; the migration is transactional and preserves existing handover rows.

`CheckpointSnapshotService.import_bundle` validates the exported records and imports them atomically and idempotently into a local CRCE database. `restore_bundle` additionally requires an exact match between the checkpoint commit and the checked-out recovery commit before it invokes `CheckpointService.resume_checkpoint` for that exact record and records the restored status. The importer rejects unsupported bundle versions, mismatched task IDs, missing checkpoint links and conflicting record IDs.

**Current boundary:** GitHub Actions creates and stores the portable CRCE bundle, and local import and commit-verified restoration are implemented and tested. Automatic discovery and retrieval of checkpoint branches by the live AROS Operations Plane, followed by invocation of these services, remains a subsequent integration task. Until that bridge is active, a checkpoint is durable in GitHub but is not automatically restored into the live Operations Plane database.


## 16. Implementation status and activation gate

The implementation branch is `infra/opencode-github-actions-runner`. The workflow is manually dispatched and must be merged into the repository's default branch before GitHub exposes it for `workflow_dispatch`. It is not yet an active production workflow and has not yet completed a full task-to-PR end-to-end run.

Validated components:
- Free OpenCode model catalogue and a successful restricted file-write/test-command probe; the observed inference cost was zero.
- A separate probe encountered a free-provider HTTP 429. The runner treats quota exhaustion as `BLOCKED`; no paid fallback or automatic retry is configured.
- Python compilation, workflow YAML parsing, unit tests and the Python 3.11/3.12/3.13 CI matrix.
- CRCE schema v3 migration, checkpoint/handover linkage, portable bundle export/import, idempotency and exact-commit restore tests.

Not yet activated or end-to-end verified:
- Dispatching the new `opencode-task.yml` from the default branch.
- A real successful task flowing through the publisher into a PR and then through PR CI.
- A real failed/interrupted task flowing through durable fallback checkpoint publication.
- Automatic GitHub run reconciliation by the AROS Operations Plane and AFNB notification delivery.

The first activation must be a small, explicitly authorised DEV smoke task with a narrow allowed-path list and no production or external side effects. The Project Director must review the infrastructure PR before it is merged to the default branch.


## 17. Authorised local workstation execution (activation gated)

The Development Plane may support a local Windows, macOS or Linux workstation as an additional execution target. This is an extension of the Actions runner, not a replacement for it. GitHub Actions remains supported and continues to use ephemeral runners.

**Current status:** design and governance work only. Local execution is not operational or authorised to start merely because this document permits future implementation. Activation requires a reviewed implementation, passing automated acceptance tests, a controlled workstation smoke test, and explicit Project Director approval.

### Mandatory coordination order

Every participating Actions and local runner must use one shared DEV execution lease. The local coordinator must acquire the local OS process lock and shared repository lease before fetching, pulling, changing the worktree, refreshing project instructions, restoring CRCE state or starting OpenCode. If either lock is unavailable, ownership is ambiguous, or the worktree is dirty, fail closed without modifying repository state.

The shared lease must be atomic and include an execution/owner ID, task ID, environment type, base commit, protocol version and UTC heartbeat. Heartbeats must verify ownership. A runner that loses ownership must terminate its managed OpenCode process tree and must not publish. Stale local leases require explicit, auditable recovery; timestamp age alone is not authority to steal a lease.

### Agent and coordinator isolation

OpenCode must not receive GitHub write credentials, the user's GitHub CLI authentication context, shared-lock credentials, publisher credentials or any PROD credentials. The coordinator and trusted publisher must run as separate processes with a deliberately constructed, minimal environment. The agent must not be able to invoke lock acquisition/release or publication operations.

The local trusted publisher may publish only a validated patch to a DEV feature branch and open a PR for review. It must not approve, merge, release, deploy or promote to PROD. A local agent's successful exit is not approval.

### Free-only model policy

Use only currently verified free inference. Optional external providers remain disabled until separately configured and explicitly enabled by the Project Director, with evidence of genuinely independent quota scope and current free-tier terms. No paid model, paid fallback, trial-credit dependency, auto-recharge, account rotation, identity rotation or quota evasion is permitted. Ambiguous quota/rate-limit failures are treated conservatively as provider/account-wide. If no verified free route remains, block and preserve the task.

### Required acceptance evidence before activation

- Deterministic tests prove Actions and local contenders cannot both own the shared lease.
- Lock acquisition is atomic; heartbeat, fencing, ownership loss, release and stale-lock recovery are tested, including failure injection.
- No repository synchronisation or CRCE restoration occurs before lock acquisition.
- Dirty worktrees and unmanaged local OpenCode processes block launch without altering user data.
- The OpenCode child process cannot read GitHub CLI authentication, coordinator/publisher credentials or production credentials.
- Executor and publisher code versions are pinned to the reviewed implementation; task worktrees cannot accidentally execute an older base-branch runner.
- Provider failover tests prove quota-scope isolation and the absence of paid fallback or quota circumvention.
- Required execution reports, CRCE checkpoints, logs, change summaries, test evidence and always-run fallback diagnostics are preserved.
- CI passes on supported platforms, followed by a controlled smoke test on one authorised local workstation and one Actions runner.

Until every gate is evidenced and the Project Director explicitly authorises activation, the local runner must remain unavailable for task execution. The existing Actions workflow remains governed by its current permissions and activation gates.
