# PR Completion Report

## Executive Summary

Hardened AFNB worker recovery and provider diagnostic storage. The delivery worker now recovers abandoned sending claims before claiming due notifications, and provider response/error text is redacted before it is written to SQLite rather than only when records are read back.

## Objectives and Scope

- Recover notifications left in the sending state after a worker interruption.
- Respect configured attempt limits during recovery.
- Preserve bounded retry behaviour and provider isolation.
- Prevent environment-backed secrets from being persisted in provider diagnostics.

## Requirements Addressed

- Worker automatically reclaims stale sending records before processing due events.
- Stale claims below their attempt limit return to retry scheduling and can be processed in the same cycle.
- Stale claims at their attempt limit become permanently failed rather than looping forever.
- A positive stale timeout is required.
- Provider response and error strings are redacted before database persistence.
- Existing delivery outcome distinctions remain unchanged.

## Implementation Details

Added a configurable `stale_after_seconds` threshold to `NotificationDeliveryWorker`. Each processing cycle calls the outbox stale-claim recovery operation before claiming due work and reports the number of recovered claims. The outbox repository now applies the shared sensitive-environment-value redactor to `provider_response` and `last_error` before SQL updates.

## Files Changed

- `src/dvbaros/services/notification_worker.py`
- `src/dvbaros/persistence/notification_repository.py`
- `tests/unit/test_notification_worker.py`
- `tests/unit/test_notification_outbox.py`
- `.github/workflows/ci.yml`
- `documentation/implementation/pr-reports/PR-26-completion-report.md`

## Architecture and Design Decisions

Recovery remains inside the existing SQLite outbox state machine. The worker does not assume handset delivery and does not change provider configuration. Redaction occurs at the persistence boundary so sensitive values are not left at rest in SQLite.

## Tests Executed

Added tests for stale-claim recovery and immediate retry, exhausted stale claims, invalid stale timeout, and redaction of provider errors and responses before persistence.

## Test Results

GitHub Actions validation passed on Python 3.11, 3.12 and 3.13. Python compilation, OpenCode workflow YAML validation, tracked-secret/local-database checks and PR completion-report validation all passed on PR run 50653537591.

## Static Analysis and Quality Checks

The repository CI workflow validates the supported Python matrix, compilation and completion report. No separate linter or type checker is claimed.

## Security and Secrets Checks

The shared redaction helper is applied before provider diagnostic strings are written to SQLite. No provider topic URL, credential or live network test is introduced. The worker remains inactive unless explicitly invoked with a provider.

## CI/CD Evidence

Pull request: https://github.com/bc-austine/DVB-AROS-DEV/pull/26

PR validation run: https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/50653537591

All four jobs passed. The CI workflow branch filters were extended to include `fix/**` targets, ensuring stacked fix branches receive the same report validation and Python test matrix.

## Known Limitations

The worker is not yet scheduled by a runtime or GitHub Actions workflow. The ntfy provider remains opt-in and has not been configured or used for live delivery. A stale claim may be retried after an ambiguous provider outcome, so notification delivery remains at-least-once rather than exactly-once at the handset.

## Outstanding Issues and Blockers

A controlled runtime invocation path and operator-owned provider configuration are still required before notifications can be delivered automatically. No local or handset validation is claimed.

## Deviations from the Approved Task

No deviation. This increment improves recovery and secret handling without enabling automatic delivery.

## Handover and Recommended Next Steps

The provider-explicit runtime orchestration and durable runner-event handoff are implemented in the subsequent PRs #28 and #29. The next step is controlled checkpoint-branch discovery and event import into the Operations Plane, with no provider invocation when configuration is absent.

## Approval Required

This is a draft implementation proposal. No merge, release, deployment, PROD change, paid service, credential configuration or live notification delivery is requested or authorised. Project Director approval remains required for consequential actions.
