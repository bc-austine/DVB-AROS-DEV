# PR #11 Completion Report — Approval and Audit Hardening

## Executive Summary

This increment hardens the local MVP approval boundary and its audit trail.

The approval service previously copied an unverified string principal directly into audit actor and metadata fields after a failed authority-verification attempt. That could persist a credential or other sensitive value supplied in place of a principal. Rejected-principal audit records now contain only the principal's runtime type label, never the unverified input value.

The service also previously allowed a verified decision to be recorded against a request whose expiry time had already passed. It now marks such a request `EXPIRED`, writes a rejection audit event, and refuses to record an approval or denial decision.

Regression tests cover these issues, exact action/request matching, and atomicity of approval request/decision changes with their audit records.

## Objectives and Scope

Objective: ensure approval decisions remain fail-closed, unexpired, precisely scoped, and auditable without persisting unverified principal values.

In scope:
- Remove unverified principal values from rejection audit records.
- Reject decisions on expired requests and persist the `EXPIRED` state with a rejection audit event.
- Test exact request/action/reference matching.
- Test atomic rollback of request creation and audit event.
- Test atomic rollback of decision insertion, request status and audit event.

Out of scope: real identity-provider integration, production authentication, external services, paid services, provider/compute operations, PROD, release, deployment and merge.

## Requirements Addressed

- An arbitrary string or object cannot establish Project Director authority.
- Failed authority attempts must not persist the unverified principal value.
- An approval request at or beyond its expiry time cannot receive a decision.
- An expired request must not authorise an action.
- An approval applies only to its exact request ID, action type and action reference.
- Request/decision state and corresponding audit records must commit or roll back together.

## Implementation Details

- `_principal_subject_for_audit()` now records only `unverified:<type-name>`; it no longer reads or stores a caller-supplied subject or string value.
- `record_decision()` checks request expiry inside the database transaction.
- An expired pending request is updated to `ApprovalStatus.EXPIRED`, and an `APPROVAL_DECISION_REJECTED` event records the expiry reason and attempted decision.
- The method raises `ApprovalStateError` after the expiry state and rejection audit event commit.
- No decision record is inserted for an expired request.

## Files Changed

- `src/dvbaros/services/approval_service.py`
- `tests/unit/test_approval_service.py`
- `documentation/implementation/pr-reports/PR-11-completion-report.md`

## Architecture and Design Decisions

The injected authority verifier remains the trust boundary. The default verifier still denies all attempts. The local test verifier remains a test-only fixture and does not represent real authentication or Project Director approval.

Audit records for failed verification preserve the event type and principal type label while omitting unverified principal content. Expiry is evaluated against the service's injected clock inside the same transaction that updates request status and writes the rejection event.

The existing SQLite schema remains version 3; no schema migration is introduced.

## Tests Executed

The repository CI workflow runs the deterministic test suite and Python compilation on Python 3.11, 3.12 and 3.13. GitHub Actions results for this PR are pending. No local test execution is claimed.

## Test Results

New regression cases:
- Unverified string principal values are absent from audit actor ID and metadata.
- Expired approval requests are marked expired, receive a rejection event, and cannot receive a decision record.
- A failure while writing the approval decision audit event rolls back both the decision row and request status change.
- Exact request ID, action type and action reference are required for authorisation.
- A raw string such as `approved` is rejected instead of being interpreted inconsistently with the enum-based status transition.
- A failure while writing the request-created audit event rolls back the request insert.

Initial PR CI completed successfully on implementation head `07c2dcf19e82d7f8ba75500390aa42f26091afac`: Python 3.11, 3.12 and 3.13 each reported **147 passed**, with no pytest collection warnings. A further strict enum-type guard and regression test were then added; final CI results for that follow-up are pending.

## Static Analysis and Quality Checks

The repository CI workflow ran Python compilation, OpenCode workflow YAML validation and pytest on Python 3.11, 3.12 and 3.13. All passed on the implementation head. No separate linter or type checker is configured for this increment.

## Security and Secrets Checks

No credentials, tokens, passwords, private keys or secret values were added. The unverified principal value is no longer persisted on rejected authority attempts. The change does not add an authentication provider or change the trusted-verifier contract. Expired requests cannot create approval decisions.

## CI/CD Evidence

Initial PR-triggered GitHub Actions run [50556027204](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50556027204) completed successfully on head `07c2dcf19e82d7f8ba75500390aa42f26091afac`:
- Python 3.11: **147 passed**.
- Python 3.12: **147 passed**.
- Python 3.13: **147 passed**.
- PR completion report validation: passed.
- Python compilation and OpenCode workflow YAML validation: passed in all three interpreter jobs.
- No pytest collection warnings were reported.

## Known Limitations

- The test-only verifier is not real authentication and must never be used in production wiring.
- The trusted verifier remains responsible for validating the external identity proof and returning a stable verified subject and verification source.
- Actor IDs and other caller-supplied identity labels are expected to be non-secret identifiers; this increment specifically prevents raw unverified principal values from being copied into rejection audit records.
- This is a local MVP boundary and does not provide rate limiting or protection against audit-log flooding by a caller with service access.

## Outstanding Issues and Blockers

1. Obtain a green PR CI run on all three supported Python versions and completion-report validation.
2. Independently review authority-verifier trust, expiry handling and audit rollback behaviour.
3. Complete the broader MVP approval/audit acceptance review.
4. Obtain explicit Project Director approval before any merge.

## Deviations from the Approved Task

No material scope deviation. The change is limited to approval service handling and focused regression tests. No schema, external integration, authentication provider, compute or production boundary was changed.

## Handover and Recommended Next Steps

Confirm the final CI run. Inspect any failing test logs and correct only evidenced issues. Then independently review the approval/audit design and continue with full MVP integration and dashboard acceptance.

## Approval Required

This PR is draft and unmerged. Technical review is not yet complete. Project Director merge approval has not been granted. No release or deployment is requested or authorised. PR #7 remains untouched, and PROD remains untouched.
