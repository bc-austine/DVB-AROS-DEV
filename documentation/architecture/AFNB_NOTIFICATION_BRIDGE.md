# Agent Feedback and Notification Bridge (AFNB)

**Status:** Approved requirement; implementation not started  
**Date:** 16 December 2026  
**Parent project:** DVB-AROS

## 1. Purpose

AFNB delivers reliable, privacy-conscious notifications to the Project Director when an AROS-managed task or phase reaches a reviewable state. It connects execution evidence to the human review and approval workflow. It does not make the notification itself an approval or acceptance decision.

## 2. Agreed operating workflow

1. An authorised executor completes a task or phase, or reports a blocker/failure.
2. AROS independently checks the task's required completion conditions. A claim from the executor alone is insufficient.
3. AROS writes the completion report, test evidence, Git commit/PR reference and recovery checkpoint to durable storage.
4. Only after those records are durable does AFNB enqueue and attempt the notification.
5. The Project Director receives a push notification on an authorised device, opens the linked private GitHub report/PR and refers the task to Best-Chinoziem Austine Chukwuemeka for technical review.
6. Best-Chinoziem Austine Chukwuemeka returns an assessment: accept, request corrections, or escalate for a decision.
7. The Project Director retains approval authority. AROS may dispatch the next bounded task only when the applicable approval policy permits it.

The push notification is a review signal, not a declaration that the work has passed independent review.

## 3. Initial delivery channel

Use **ntfy** as the first replaceable push-provider adapter, with the Android ntfy app as the first client. AROS publishes a message over HTTPS to a configured topic. The phone subscribes to the same topic.

Provider documentation:
- Publishing and authentication: https://docs.ntfy.sh/publish/
- Server access control: https://docs.ntfy.sh/config/

Security requirements:
- Generate a high-entropy topic identifier; never use a predictable project or username as the topic.
- Treat the topic identifier as a secret if using a server configuration where possession of the topic name grants access.
- Use authenticated publishing/subscribing and access controls where supported by the selected server.
- Keep topic identifiers and access tokens in local environment configuration or a secure credential store. Never commit them.
- Do not include source code, full prompts, credentials, personal data or sensitive report contents in notification bodies.
- Notification body should contain only a task/phase identifier, concise status, non-sensitive summary and a link to the private GitHub record.
- The GitHub link still requires the user's normal GitHub authentication.

The provider must remain replaceable. Do not hard-wire ntfy into task lifecycle or orchestration domain logic.

## 4. Notification events

The initial event catalogue is:

| Event | Trigger | Priority |
|---|---|---|
| task.completed | Task has met its machine-checkable completion conditions and evidence is stored | Default |
| phase.completed | All required phase acceptance checks are recorded; human review may still be pending | High |
| task.blocked | Executor cannot continue without a decision or missing dependency | High |
| task.failed | Task reaches a terminal failure state after bounded retries | High |
| approval.required | A gated action is waiting for the Project Director | High |
| quota.warning | An authorised provider reports or estimates that a configured usage threshold has been reached | Default/High by policy |
| executor.interrupted | Executor stops unexpectedly and a recovery checkpoint is available | High |

Do not generate completion notifications for a task that has no durable report or recoverable state. Quota telemetry must be labelled as provider-reported, estimated or unavailable; never invent exact remaining quota.

## 5. Message contract

Each notification event should include:
- event_id (stable unique ID)
- event_type
- project_id
- task_id and optional phase_id
- status
- created_at_utc
- concise non-sensitive summary
- report_url and optional pull_request_url
- checkpoint_id, if one exists
- review_prompt
- correlation_id for tracing

Suggested review prompt:

> Review DVB-AROS task [TASK-ID]. Inspect its completion report, GitHub changes, test evidence and recovery checkpoint. Compare the implementation with the approved task specification and acceptance criteria. Return ACCEPT, REVISION REQUIRED or ESCALATE, with evidence.

Do not put an approval token or executable action in a notification. A tap must not approve, merge, deploy, submit or otherwise perform a consequential action.

## 6. Delivery reliability

- Persist an outbox record before attempting delivery.
- Use event_id as the idempotency/deduplication key.
- Track pending, sending, accepted_by_provider, retry_scheduled, delivered_if_confirmed, and permanently_failed states; distinguish provider acceptance from confirmed handset display.
- Retry transient failures with bounded exponential backoff and a maximum attempt count.
- Do not retry permanent authentication/configuration errors indefinitely.
- Preserve undelivered events for later retry when the runtime reconnects.
- Record provider response metadata and errors without logging secrets.
- If push delivery fails, retain the report in GitHub and expose the failure in the local dashboard/log. Email may be added as an optional backup channel later.
- Never claim that a notification reached the handset merely because an HTTP request was attempted.

## 7. Runtime and device behaviour

- The execution device and notification recipient are independent. An agent may run on the HP while the notification arrives on the Redmi.
- The AROS runtime/notification service must be running and have network access at the time of delivery, or it must retain the event and send it when it resumes.
- In the initial local-first deployment, powering off or disconnecting the HP stops local event processing. Remote push delivery cannot be promised while the only AROS runtime is offline.
- A later always-on or hosted runtime is a separate deployment decision and must not introduce paid hosting without explicit approval.
- Android notification permissions, battery optimisation and network availability can affect handset delivery; setup and end-to-end testing must verify these conditions.

## 8. Interfaces and components

Define provider-neutral contracts:
- NotificationEvent: validated event envelope.
- NotificationProvider: publish(event) -> provider result.
- NotificationOutboxRepository: persist, claim, retry, mark result and deduplicate.
- NotificationService: map domain events to notification events and enqueue them.
- NotificationWorker: deliver queued events with bounded retries.
- NtfyProvider: first implementation of NotificationProvider.
- NotificationPreferences: enabled event types, priorities and configured destination reference.

The task/phase services publish domain events; they must not call ntfy directly. The outbox separates task completion from network delivery.

## 9. Acceptance criteria for the AFNB MVP

1. A completed task produces one durable notification event only after report and checkpoint persistence.
2. Duplicate completion events do not create duplicate notifications.
3. The ntfy adapter can publish a test message using configuration supplied outside the repository.
4. The Android client can receive a test notification on the configured topic.
5. Notification payload contains the required identifiers and review link but no secret or sensitive content.
6. Transient delivery failures are retried within configured limits; permanent failures are visible and retained.
7. Provider acceptance is not misreported as confirmed handset delivery.
8. A notification tap or review prompt cannot bypass the approval manager.
9. Unit/integration tests use a mocked provider and do not require internet access or credentials.
10. An end-to-end test documents the actual Android delivery result when the handset and provider are configured.

## 10. Implementation sequence

AFNB is not part of the current Phase 1 foundation scope. Implement it after task lifecycle, audit/event persistence and checkpoint/report storage are available.

1. Add notification domain models and event catalogue.
2. Add SQLite outbox repository, deduplication and delivery-state transitions.
3. Add provider interface and mock implementation; test offline.
4. Add ntfy adapter with environment-based configuration and secret redaction.
5. Add worker, bounded retry policy and structured delivery audit events.
6. Configure the Android client and conduct an end-to-end test with the Project Director.
7. Add dashboard visibility and optional email fallback only in a later approved increment.

No paid provider, paid API, hosted runtime, automated API-based reviewer or automatic account rotation is required for the MVP.


## 11. OpenCode runner event handoff (20 December 2026)

The DEV runner publisher now creates a versioned, provider-neutral AFNB event envelope at:

`.aros/checkpoints/<task>/<execution>/notification-event.json`

The envelope is written only after the execution report and CRCE checkpoint bundle have been committed to the same execution branch. It includes a stable event ID derived from the execution ID, the task and execution status, a private GitHub report URL, the PR URL when one exists, the CRCE checkpoint ID and the execution correlation ID. Completed, partial, blocked, failed and interrupted/cancelled outcomes have distinct event classifications. A partial execution is not mislabelled as completed.

`NotificationEventSnapshotService.import_event` validates the versioned envelope and imports it into the SQLite AFNB outbox using the stable event ID. Repeated imports are idempotent; reusing an event ID with a different substantive payload is rejected. The explicit `run_notification_cycle(event_snapshots=...)` entry point can import a batch of these envelopes before audit synchronisation and optional delivery. It reports new versus duplicate imports. This is the handoff from the ephemeral GitHub runner to a later Operations Plane runtime. It does not itself deliver a push notification.

**Activation boundary:** no ntfy topic, credential, provider call or unattended schedule is configured by this change. The event is durably preserved in the DEV checkpoint branch. A runtime must explicitly import and deliver it when an authorised provider is configured. Provider acceptance must not be represented as confirmed handset delivery.


### Central DEV event index

To avoid consuming GitHub API quota by walking every checkpoint branch, the publisher also appends the validated event envelope to `.aros/notifications/index.json` on the dedicated `aros/notification-events` branch. The source branch, exact source commit and event-file path are retained with each envelope. The OpenCode workflow's repository-wide concurrency group serialises publisher runs so the append-only index has one writer at a time.

The index is bounded to 500 events for the current MVP and fails closed at capacity; it never silently discards older events. A later archival/partitioning change must be implemented before the limit is reached. The read-only `GitHubCheckpointEventReader` first verifies repository metadata (so an inaccessible private repository is not mistaken for an empty queue), then fetches this single index file, validates all entries and returns snapshots to `run_notification_cycle_from_source`. The runtime validates every snapshot before writing and imports the full batch in one SQLite transaction; an invalid snapshot or conflicting event ID rolls back the entire batch. A missing index means no events are available. GitHub API rate limits and permission errors are surfaced without automatic retries or credential rotation. The reader is hard-restricted to `bc-austine/DVB-AROS-DEV`; it cannot be pointed at PROD.
