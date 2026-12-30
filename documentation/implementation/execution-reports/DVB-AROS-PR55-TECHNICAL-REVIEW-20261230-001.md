# Execution Report — PR #55 Technical Review and Validation

## Execution Identity
- Execution ID: `DVB-AROS-PR55-TECHNICAL-REVIEW-20261230-001`
- CRCE checkpoint: `DVB-AROS-PR55-TECH-CRCE-001`
- Repository: `bc-austine/DVB-AROS-DEV`
- Pull request: #55 — Research and Persistence Integration
- Branch: `integration/research-persistence-stack-20261229`
- Review environment: GitHub repository and GitHub Actions only.
- Budget: zero; no paid dependency or service.

## Authority and Scope
The Project Director authorised the assistant to review and validate PR #55, remediate defects and document the evidence. This does not authorise approval or merge, closure of source PRs, release, deployment, PostgreSQL provisioning, data migration or any PROD access/change. The user is not required to perform local workstation checks.

## Objective
Conduct a fresh technical review of the consolidated research-management and persistence stack, validate the latest integration head, remediate material defects with regression tests, and determine outstanding conditions for a merge recommendation.

## Starting Evidence
- PR #55 was open, draft and unmerged.
- Initial latest-head checkpoint: `b877caef1ea418556eafbf625f25f051276cd108`.
- CI run `52633826877` passed on that checkpoint: Python 3.11, 3.12 and 3.13; PR completion-report validation; source compilation; secret/local-database guard; OpenCode workflow YAML validation.
- The initial green run did not include the subsequent review remediations below.

## Technical Review Findings and Remediations

### F-01 — Synchronous SQLite work in asynchronous API handlers
**Finding:** The read-only FastAPI endpoints were declared async while invoking synchronous SQLite repositories and reporting services. This could block the event loop during database work. The prior async conversion had avoided a thread-affinity failure but was not a suitable execution model for synchronous database calls.

**Remediation:** Converted database-backed read endpoints to synchronous FastAPI handlers, allowing FastAPI to execute them in its worker thread pool. Added a deferred `Database.read_transaction()` and wrapped each API read operation in it. This gives portfolio/report queries a consistent read snapshot and avoids reserving SQLite's writer slot for the outer API read transaction.

**Regression coverage:** Added a route contract test ensuring database-backed endpoints are synchronous and an integration test proving a writer can begin while a deferred read transaction is active.

### F-02 — Audit service injection bypassed
**Finding:** Research project, research child and dataset registry services accepted an `AuditService` but constructed separate `AuditEventRepository(database)` instances and manually generated audit IDs/timestamps. This bypassed configured repository, ID-factory and clock providers and could write audit records to a different configured adapter.

**Remediation:** Transaction composition now uses the injected `audit.repository`; events are created through `AuditService.create_event()`. The dataset registry creates a default `AuditService` when none is supplied. Experiment service already used this pattern following its earlier correction.

**Regression coverage:** Added deterministic provider-injection tests for project, research-child and dataset audit paths. Existing experiment audit provider regression coverage remains.

### F-03 — Dataset registration identity check was outside the transaction
**Finding:** `register_manifest` checked an existing dataset record before entering the transaction, then only checked existence inside the transaction. A concurrent registration could create a conflicting record after the first check and before the transaction, allowing a version to be registered against a mismatched dataset identity.

**Remediation:** Moved the authoritative existing-record identity check into the same transaction as dataset record/version registration and audit events.

**Regression coverage:** Added a controlled race simulation in which the pre-transaction lookup misses an existing record but the transaction-bound lookup finds a conflicting identity. Registration must reject and persist no version.

## Additional Review Observations

### Persistence portability is transitional
The code has transaction-scoped repository composition, but the current public contracts still expose optional connection/session parameters and `PersistenceSession.execute()`. The accepted transaction-scoped repository ADR describes a cleaner application-facing transaction object that hides raw sessions and connection parameters. The current implementation is therefore a useful SQLite-first boundary, not proof of a completed portable adapter architecture. No PostgreSQL adapter is implemented.

### Approval timing
Some services perform approval authorisation immediately before entering the domain mutation transaction. Approval expiry can theoretically occur between the authorisation check and the state change. This deserves a follow-up transaction-bound authorisation review before multi-user or externally consequential execution is enabled.

### API security boundary
The API remains read-only and unauthenticated. It must not be exposed beyond a trusted local boundary or deployed for shared/production access until authentication, authorisation, transport and operational controls are implemented and reviewed.

### Production and research execution
No live provider-backed research execution, external data acquisition, production compute provisioning, PostgreSQL service, production migration or deployment is included.

## Validation and Diagnostics
- CI run `52633826877` passed on the pre-remediation head listed above.
- Follow-up CI run `52635100058` exposed eight test failures after the audit-service refactor: eleven research-child helper call sites had not yet passed the injected audit service, and a dataset regression test reused one deterministic audit ID for two events.
- Both causes were corrected:
  - all eleven research-child event-writer call sites now pass the configured audit service;
  - the dataset regression test now uses distinct deterministic IDs for the record-created and version-registered events.
- Python source compilation, secret/local-database guard, workflow YAML validation and PR report validation passed in the failed run; the test matrix correctly failed on the eight regressions.
- Final corrected-head CI passed in GitHub Actions run `52635344837` on commit `d00bc32f13a9da6993a8a85f1ed19e5a36989cf8`. Python 3.11, 3.12 and 3.13 each passed **332 tests**; PR completion-report validation passed; compilation, secret/local-database guard and workflow YAML validation passed. Each Python job emitted one non-failing Starlette/httpx TestClient deprecation warning. This run includes the corrected code and regression tests; the subsequent report update is documentation-only.

## Git Change Summary
Review remediations touch:
- `src/dvbaros/api/app.py`
- `src/dvbaros/persistence/database.py`
- `src/dvbaros/services/research_project_service.py`
- `src/dvbaros/services/research_child_services.py`
- `src/dvbaros/services/dataset_manifest.py`
- `tests/api/test_project_director_api.py`
- `tests/integration/test_transaction_composition.py`
- `tests/unit/test_research_project_service.py`
- `tests/unit/test_research_child_services.py`
- `tests/unit/test_dataset_manifest_service.py`

No dependency, credential, secret, production configuration or database schema change was introduced by this review.

## Review Status
- This is a fresh assistant-led technical review, not an external independent reviewer approval.
- PR #55 had no submitted GitHub review submissions or inline review threads at the time of this review.
- PR #43's five earlier inline review threads were recorded as resolved in the consolidation audit; its submitted review was COMMENTED, not APPROVED.
- No external reviewer approval is claimed.
- CI success is not merge approval or full product acceptance.

## Recovery Protocol
- Resume from `integration/research-persistence-stack-20261229` and inspect the latest PR #55 head before making any change.
- Source PR branches #43 and #45–#54 remain open and unchanged as recovery references.
- If CI fails, inspect each failed job log, correct the smallest affected scope, add regression coverage and rerun the complete PR matrix.
- If the candidate is rejected, retain all source PRs; do not close or retarget them without Project Director instruction.
- PROD recovery is not applicable; PROD was not accessed or changed.

## Outcome
The technical review identified and remediated API execution, audit-provider composition and dataset registration race issues, with regression tests added. PR #55 remains open/draft/unmerged. Final latest-head CI and the Project Director's merge decision remain outstanding. The remaining portability, approval-timing and API-security observations must be resolved or explicitly accepted before any wider operational use. No merge, release, deployment, production access, PostgreSQL provisioning or data migration occurred.


## Final Examination Addendum — 30 December 2026
This addendum supersedes the earlier approval-timing observation above. A subsequent review identified that several missing-request paths could deny a protected operation without recording a denial audit event. The project, experiment, methodology and milestone exception paths were corrected to call the approval service with a non-matching empty request identifier, ensuring that the denial event is recorded in the same active SQLite transaction. Regression assertions were added for these paths.

Final examination details, including the transaction-bound approval review, API and persistence limitations, and final-head validation, are recorded in `documentation/implementation/execution-reports/DVB-AROS-PR55-FINAL-EXAM-20261230-001.md`.

Final-head PR CI run `52681876200` passed 338 tests on each of Python 3.11, 3.12 and 3.13. The PR completion-report validator, source compilation, tracked-secret/local-database guard and OpenCode workflow YAML validation passed. The earlier statement that approval expiry is checked outside some mutation transactions is no longer current for the covered governed paths. The SQLite concurrency limitation, unauthenticated read-only API restriction, transitional persistence boundary and absence of external independent review remain.
