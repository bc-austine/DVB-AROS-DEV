# DVB-AROS DEV — Commissioning Smoke Test

## Purpose

This smoke test verifies that the approved DVB-AROS DEV agent workflow can produce a
bounded, reviewable change inside the repository. It confirms that the execution path,
reporting and evidence capture function end to end for a minimal task.

## Execution environment

The execution is performed by OpenCode on a GitHub-hosted Actions runner. The runner is
ephemeral, and the agent job is read-only at GitHub level. Any patch publication is handled
separately by a least-privilege publisher job.

## Review and approval

The resulting changes are a proposal only. They require independent review and explicit
Project Director approval before any further action. CI success is not approval.

## Authorisation boundaries

No PROD deployment and no automatic merge are authorised. This smoke test does not
authorise merging, releasing, deploying, promoting to PROD, or bypassing the Project
Director's approval.

## Evidence

The run records its own agent result, including status, tests executed and limitations.
A missing report, timeout, cancellation or publisher error is never treated as success.
