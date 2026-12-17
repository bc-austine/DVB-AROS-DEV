# ADR-0002: Agent Feedback and Notification Bridge

- **Status:** Accepted requirement; implementation deferred
- **Date:** 2026-12-16
- **Decision owner:** Project Director

## Context
The Project Director wants to remain in a review-and-approval position while coding agents execute bounded tasks. A completed task or phase must trigger a push notification to the Project Director's Android device so the completion evidence can be referred to Best-Chinoziem Austine Chukwuemeka for technical review. Email may be added as a secondary record or fallback, but push is the primary signal.

## Decision
Introduce the Agent Feedback and Notification Bridge (AFNB) as a provider-independent subsystem. The first mobile channel will use ntfy and the Android ntfy app, subject to a successful end-to-end test and secure configuration.

AFNB will receive verified task/phase and blocker/approval events; persist notification events in a durable outbox; deduplicate by stable event ID; publish minimal, non-sensitive messages; track provider responses and retry transient failures with bounded backoff; include links to private GitHub evidence and a ready-to-copy Best-Chinoziem Austine Chukwuemeka (Technical Lead & Solution Architect) review prompt; and retain failed/pending events for inspection and later retry.

Task completion evidence, reports and recovery checkpoints must be durably stored before a notification is attempted. A notification is not acceptance or approval. The Project Director remains the final approval authority.

## Constraints
- Zero-budget first. No paid APIs, paid hosting or paid notification tier without explicit approval.
- Keep notification delivery behind a provider interface; ntfy is an adapter, not a domain dependency.
- Keep topic identifiers and tokens out of Git and logs.
- Do not include code, secrets, full prompts or sensitive data in notification payloads.
- Local runtime downtime can delay notifications. The outbox must retry when the runtime resumes.
- Do not claim handset delivery from a successful publish request alone.
- This work is outside Phase 1 foundation scope and is scheduled after task lifecycle and durable report/checkpoint support.

## Consequences
- The Project Director receives a mobile signal without needing to monitor the agent's terminal.
- The review handoff remains human-controlled; there is no unsupported claim that a webhook can inject content into the current AI assistant conversation.
- Notification delivery failures do not erase completion reports or task state.
- An always-on runtime may be considered later, but it is a separate deployment and budget decision.
