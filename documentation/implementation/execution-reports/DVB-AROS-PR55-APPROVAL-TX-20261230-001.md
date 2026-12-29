# Execution Report — Transaction-Bound Approval Enforcement

## Execution identity
- Execution ID: `DVB-AROS-PR55-APPROVAL-TX-20261230-001`
- CRCE checkpoint: `DVB-AROS-PR55-APPROVAL-TX-CRCE-001`
- Repository: `bc-austine/DVB-AROS-DEV`
- PR: #55 — [Integration] Consolidate research and persistence foundation
- Branch: `integration/research-persistence-stack-20261229`
- Budget: zero; GitHub repository and GitHub Actions only.

## Authority and boundaries
The Project Director authorised remediation of approval timing in PR #55. This authorisation covers code, tests, documentation and DEV CI only. It does not authorise PR approval, merge, source-PR closure, release, deployment, PostgreSQL provisioning, migration, external research execution or any PROD access/change. No local workstation action is required.

## Finding addressed
Before this change, several governed services called `ApprovalService.authorize_gated_action()` before opening their domain mutation transaction. This created a time-of-check/time-of-use gap: the approval could be checked on one connection, then the governed state change performed later on another connection. Approval expiry or request-state changes could therefore occur between check and mutation.

## Implementation
1. Added read-only `Database.current_connection`, exposing only the current thread's active transaction connection.
2. Updated `ApprovalService.is_authorized()` and `authorize_gated_action()` to use the active caller transaction connection by default, while retaining explicit connection support.
3. Approval request and decision reads now use that connection.
4. The `GATED_ACTION_ALLOWED` / `GATED_ACTION_DENIED` audit event is appended through the same connection.
5. Moved approval checks inside the same transaction as each governed state change:
   - research project activation, completion/archive transitions and scope changes;
   - experiment execution start and archival;
   - research methodology approval;
   - milestone completion exceptions.
6. Denied operations exit the transaction without applying the protected mutation, allowing the denial audit event to commit before the service raises its domain error. Successful approval checks and their protected mutation commit or roll back together.

The database write transaction is acquired before the approval lookup. For the current SQLite adapter, this serialises competing writers during the approval check and state mutation. This is a SQLite-specific guarantee and is not claimed as a completed PostgreSQL concurrency implementation.

## Regression coverage
Added tests verifying:
- approval request lookup, decision lookup and approval audit write receive the exact active transaction connection;
- experiment execution approval is checked inside the experiment mutation transaction;
- research project activation approval is checked inside the project mutation transaction;
- methodology approval is checked inside the methodology transaction;
- milestone exception approval is checked inside the milestone transaction.

Existing tests continue to cover approval expiry, exact action/reference matching, denied requests, approval authority verification, audit rollback and domain lifecycle rules.

## CI and diagnostics
- Initial run `52636901983` failed on all three Python versions due to a test-instrumentation mistake: the new connection-observation test patched harness repository instances rather than the repository instances actually configured inside the ApprovalService. The application tests otherwise reported 336 passing tests and one failing instrumentation test on each version.
- Corrected the test to instrument the ApprovalService's configured request, decision and audit dependencies.
- Final corrected-head PR workflow: [run 52636983729](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52636983729).
  - Python 3.11: **337 passed, 1 warning**
  - Python 3.12: **337 passed, 1 warning**
  - Python 3.13: **337 passed, 1 warning**
  - PR completion-report validator: passed
  - Source compilation, tracked-secret/local-database guard and OpenCode workflow YAML validation: passed.
- The one warning per Python version is the existing non-failing Starlette/httpx TestClient deprecation warning.

## Changed files
Application:
- `src/dvbaros/persistence/database.py`
- `src/dvbaros/services/approval_service.py`
- `src/dvbaros/services/research_project_service.py`
- `src/dvbaros/services/research_child_services.py`
- `src/dvbaros/services/experiment_registry.py`

Tests:
- `tests/unit/test_approval_service.py`
- `tests/unit/test_experiment_registry_governance.py`
- `tests/unit/test_research_project_service.py`
- `tests/unit/test_research_child_services.py`

## Remaining limitations and review notes
- This remediation closes the identified application-level check/mutate gap for the current SQLite adapter; it is not a formal concurrency certification or proof of equivalent locking semantics for a future PostgreSQL adapter.
- Approval authorisation still depends on the existing trusted Project Director verifier and configured identity boundary. The default verifier remains deny-all.
- API authentication, broader persistence portability, live research execution and production operations remain outside this change.
- The review is assistant-led; no external independent reviewer approval is claimed.

## Recovery protocol
- Resume from the current PR #55 branch head and inspect the latest commit before further changes.
- Re-run the complete PR CI matrix after any source or test modification.
- If a regression appears, inspect the exact failing job log, preserve the fail-closed approval behaviour, add a focused regression test, and rerun all Python versions.
- Original source PRs remain open and unmodified as recovery references.
- No PROD recovery is necessary because PROD was not accessed or changed.

## Outcome
Approval verification, its audit event and each covered governed mutation now share one SQLite transaction. The corrected head passed 337 tests on Python 3.11, 3.12 and 3.13, and the PR completion-report validator passed. PR #55 remains open, draft and unmerged. No release, deployment, source-PR closure, migration, PostgreSQL provisioning or PROD change occurred.
