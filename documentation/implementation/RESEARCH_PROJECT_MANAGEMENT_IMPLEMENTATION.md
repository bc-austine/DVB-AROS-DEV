# Research Project Management — Implemented Vertical Slices

This document describes the first DEV implementation of the Research Project Management specification `DVB-AROS-RPM-SPEC-001`.

## Product boundary

Research projects are first-class product records. Existing tasks remain managed by the existing task repository and orchestrator. A research project groups objectives, questions, methodology versions, milestones, task relationships, datasets and evidence; it does not replace the task engine.

## Implemented records

- `ResearchProject`: title, summary, domain, owner, scope and lifecycle.
- `ResearchObjective`: objective statement, success criteria and status.
- `ResearchQuestion`: question, rationale, priority, acceptance criteria, status, outcome summary and evidence references.
- `ResearchMethodologyVersion`: numbered immutable content with review lifecycle.
- `ResearchMilestone`: target date, acceptance criteria, completion evidence requirement and lifecycle.
- Task relationships: project-task, question-task and milestone-task.
- Dataset relationships: project-dataset-version and question-dataset-version.

## Lifecycle and approval boundaries

- Projects begin as drafts. Activation, completion/archive and scope changes require a matching recorded approval.
- Questions follow explicit transitions. Answer changes are auditable; the audit event retains the previous and new outcome/evidence references.
- Methodology content is versioned. Approved content cannot be edited; superseding changes lifecycle state only. A revision request produces a new draft version.
- Milestone dependencies must remain within one project and form an acyclic graph.
- A milestone cannot complete until all predecessor milestones are complete, all required linked tasks are complete, and required evidence is present and validated as passed against a required task. Optional tasks are ignored.
- An exception to milestone completion conditions requires a recorded approval, a reason, the actor and an audit record. Reopening is an explicit lifecycle transition.
- Dataset versions are immutable. Experiments bind to a dataset-version ID and matching dataset ID, version and manifest digest.
- Experiment execution requires approval before transition to running. Evidence cannot be attached before an execution has actually started. Terminal experiment records are archived, not deleted.

## Dataset manifest contract

Manifest JSON is canonicalised deterministically using RFC 8785 rules for supported JSON values, including UTF-16 key ordering and ECMAScript-style numeric notation. SHA-256 is calculated over canonical UTF-8 bytes with the root `manifest_digest` field excluded. File checksums remain SHA-256 over raw file bytes.

A digest demonstrates that a manifest matches the registered digest; it does not prove that the source is authentic. Local file verification is offline and records its result in audit history. No source is fetched automatically.

## Reporting contract

`ResearchProjectReportingService` returns persisted counts for objectives, questions, milestones and linked tasks, dataset-version IDs and methodology versions. It deliberately does not invent a weighted progress percentage. This is a service-level reporting foundation, not yet the Project Director dashboard or API.

## Schema

SQLite schema v4 is additive. The central database initializer owns the v1→v2→v3→v4 migration chain. Experiment and dataset repositories do not create side-channel tables.

## Not yet implemented

Live provider-backed research agents, external data acquisition, paid/restricted resource execution, Kaggle/Colab provisioning, specialist-agent coordination, public API, Project Director UI/dashboard, notifications, production deployment, rollback and operational runbooks remain out of scope for this increment.
