# PR #43 Completion Report — Research Project Management, Dataset and Experiment Foundations

## Executive Summary

This PR implements the first Project Director-approved Research Project Management vertical slices on DEV. It establishes first-class research project records and lifecycle services, durable dataset/version management, a governed experiment registry, milestone completion controls and a read-only reporting contract. The implementation is additive to the existing local MVP and retains the existing task orchestration system as the authority for task execution.

The PR is intentionally draft. It is not a production-ready research platform and is not approved for merge, release or deployment.

## Objectives and Scope

The objective is to turn the approved research-project design and D1–D5 decisions into working, testable DEV foundations.

In scope:
- ResearchProject, ResearchObjective, ResearchQuestion, ResearchMethodologyVersion and ResearchMilestone records.
- Project/task, question/task, milestone/task and project/question dataset-version relationships.
- Versioned SQLite schema v4 and repositories.
- Project, question, methodology, milestone and dataset services.
- Typed dataset manifests, deterministic canonicalisation, SHA-256 digest and local file-integrity verification.
- Experiment persistence, dataset binding, execution approval, evidence validation and archival.
- Read-only research project reporting.
- Automated unit/integration and migration tests.

Out of scope: live provider-backed specialist agents, external data acquisition, paid/restricted compute, Kaggle/Colab provisioning, external APIs, Project Director UI/dashboard, notifications, production deployment and operational runbooks.

## Requirements Addressed

- Research projects are first-class records rather than task labels.
- Objectives, questions, methodology versions and milestones have explicit typed contracts and persistence.
- Project and question tasks are explicitly linked without replacing the existing task orchestrator.
- Methodology versions are monotonic; approved content is immutable; revision creates a new version.
- Project activation, completion/archive and scope changes require matching approval records.
- Dataset versions are immutable and associated with projects/questions through stable IDs, purpose, actor, timestamp and provenance.
- Manifest digests are deterministic and include an explicit canonicalisation identifier.
- Experiment execution requires approval before transition to running; each experiment binds to an immutable registered dataset version.
- Pre-run evidence cannot be recorded as if an execution had started.
- Milestone completion enforces predecessor, required-task and required-evidence conditions. Exceptions require approval, a reason and audit.
- Experiment records are archived rather than physically deleted.
- Reporting uses persisted counts and avoids invented weighted progress.

## Implementation Details

### Domain and services
- Added research project, objective, question, methodology and milestone models and lifecycle maps.
- Added repositories for research entities, task links, dataset records, dataset versions and dataset associations.
- Added services for project creation/lifecycle/scope, objectives, questions and answer history, methodology review/versioning, milestone dependencies/task links/completion, task associations, dataset registration and project reporting.
- Milestone dependency creation and completion validation use transactional reads/writes to avoid race windows in dependency cycles and completion gates.
- Repository boundaries revalidate domain models and restrict lifecycle changes to governed service paths.

### Persistence
- Schema v4 is central and additive. Existing v1→v2→v3 migration steps remain intact; v3→v4 creates the research, dataset and experiment tables.
- Experiment and dataset repositories do not create independent side-channel tables.
- Project/task, question/task, milestone/task, project/dataset-version and question/dataset-version links use restrictive foreign keys.

### Dataset manifests
- Adopted the typed dataset manifest contract and offline local file verification utility.
- Persistent dataset records and immutable versions are stored in SQLite.
- RFC 8785-style canonical JSON ordering and numeric formatting are used for the manifest digest; the root self-referential `manifest_digest` field is excluded.
- SHA-256 digests are stored with the `RFC8785` canonicalisation identifier.
- Local verification records an audit event. It does not download a source or prove source authenticity.

### Experiments
- Experiment records reference a registered dataset-version ID and require the dataset ID, version and digest to match.
- A matching recorded approval is required before starting an experiment.
- Evidence cannot be added before an actual start; planned cancellation does not create a synthetic run result.
- Evidence metadata is validated; lifecycle and evidence changes are audited.
- Terminal records are archived with actor, timestamp and reason; archived experiment records/results are retained and immutable.

## Files Changed

The implementation changes the domain models and enums, central database migration, persistence repositories, research/dataset/experiment services and unit/integration tests. Key additions include:
- `src/dvbaros/domain/research_project.py`
- `src/dvbaros/domain/dataset_manifest.py`
- `src/dvbaros/domain/experiment.py`
- `src/dvbaros/persistence/research_schema_v4.py`
- `src/dvbaros/persistence/research_project_repository.py`
- `src/dvbaros/persistence/research_asset_repositories.py`
- `src/dvbaros/persistence/experiment_repository.py`
- `src/dvbaros/services/research_project_service.py`
- `src/dvbaros/services/research_child_services.py`
- `src/dvbaros/services/research_project_reporting_service.py`
- `src/dvbaros/services/dataset_manifest.py`
- `src/dvbaros/services/dataset_registry.py`
- `src/dvbaros/services/experiment_registry.py`
- `tests/unit/test_research_project_service.py`
- `tests/unit/test_research_child_services.py`
- `tests/unit/test_research_project_reporting.py`
- `tests/unit/test_dataset_manifest_service.py`
- `tests/unit/test_experiment_registry_governance.py`
- `tests/unit/test_schema_v4.py`
- `documentation/implementation/RESEARCH_PROJECT_MANAGEMENT_IMPLEMENTATION.md`
- `documentation/implementation/execution-reports/DVB-AROS-RPM-EXEC-20261229-001.md`

## Architecture and Design Decisions

- Existing task and task-orchestration services remain authoritative; research services link to tasks rather than duplicating task execution.
- SQLite remains the initial persistence engine behind repositories.
- The central schema initializer owns all migrations.
- Dataset version identity is immutable and uses a stable dataset-version ID, version string and manifest digest.
- The manifest canonicalisation identifier is persisted to avoid ambiguous digest interpretation.
- Project/question dataset associations are explicit; a free-text mission field is not treated as a substitute for a durable relationship.
- Project completion is an explicit approved lifecycle action, not inferred from task completion.
- Milestone completion has no weighted score; required predecessors, tasks and evidence are evaluated explicitly.
- Research methodology supports common fields and extensible discipline-specific data; full discipline-specific validation is future work.
- Actor type remains `UNKNOWN` where no authenticated identity integration exists. A supplied actor ID is not proof of identity.

## Tests Executed

GitHub Actions PR run [52557412942](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52557412942) completed successfully on PR head `b494c7507be28d4d8a6c73f1c24ea527abf3aeb1`. Python compilation, OpenCode workflow YAML validation, tracked-secret/local-database scanning and PR completion-report validation passed. No local test execution is claimed.

## Test Results

| Python | Result |
|---|---:|
| 3.11 | 298 passed |
| 3.12 | 298 passed |
| 3.13 | 298 passed |

Coverage includes:
- v1/v2/v3 to v4 migration, rollback and foreign-key behaviour.
- Project creation, filtering, lifecycle approvals and scope-change approvals.
- Question lifecycle and answer-history audit.
- Methodology versioning, review approval, immutable approved content and new-version revision.
- Milestone dependency cycle rejection, required/optional task behaviour, evidence gates, exception approval and audit.
- Durable dataset records/versions, canonical digest, typed manifest registration, local integrity checks and project/question associations.
- Experiment dataset-version binding, approval before execution, pre-run evidence rejection, cancellation without synthetic result, archive retention and immutable archive.
- Read-only project report counts without weighted progress.

## Static Analysis and Quality Checks

GitHub Actions compiled Python sources, validated the OpenCode workflow YAML and ran the deterministic pytest suite on Python 3.11, 3.12 and 3.13. All three jobs passed. The repository does not currently configure a separate linter or static type checker for this increment, so no such result is claimed.

## Security and Secrets Checks

The tracked-secret/local-database scan passed in all three CI jobs. Manifest secret-like keys and values are rejected before canonicalisation. Experiment evidence metadata is validated at the repository boundary. Execution is approval-gated, and archived experiments cannot be changed through the registry service or repository write paths. No credentials, provider tokens, paid services or external compute access were added.

Test-only approval principals are test fixtures, not production authentication. The current `actor_id` values are recorded for traceability but do not establish authenticated identity or Project Director identity.

## CI/CD Evidence

- Successful push validation: [52545333252](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52545333252), implementation checkpoint `a6fc678c28d0677fd27e092b313af09f9ae2bf4b`, 298 passed on each Python version.
- Successful PR validation: [52557412942](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52557412942), PR head `b494c7507be28d4d8a6c73f1c24ea527abf3aeb1`, 298 passed on each Python version.
- The PR completion-report validation job passed on the same run.

## Known Limitations

- There is no Project Director UI/dashboard or public API; reporting is currently a read-only service contract.
- No live provider-backed specialist workforce is integrated.
- No external compute provisioning/execution (Kaggle, Colab or other platforms) is implemented.
- No external data acquisition, paid resource usage or restricted-resource workflow is active.
- Local file verification is offline. A matching SHA-256 digest proves consistency with the registered manifest, not source authenticity, ownership or licence validity.
- RFC 8785 canonicalisation has deterministic tests for UTF-16 ordering, Unicode and numeric boundaries; independent verification against the full official conformance vector set remains necessary.
- Dataset integrity verification returns a report and audit event; a durable history of every per-file verification observation is a future enhancement.
- Pre-run evidence is rejected; a separate pre-run evidence entity is not yet implemented.
- Discipline-specific methodology validation, source citation/retrieval, richer evidence provenance, notifications, responsive UI, backup/restore runbooks, production monitoring and deployment/rollback are outstanding.
- This PR implements foundations, not the full research orchestration product.

## Outstanding Issues and Blockers

1. Independent technical review of the full diff, especially schema v4, canonicalisation, repository boundaries and lifecycle/approval gates.
2. Independent RFC 8785 conformance-vector verification.
3. Design and implement the Project Director API and responsive interface.
4. Integrate live specialist-agent execution only after provider independence, approval, audit, zero-budget and execution-reporting controls are satisfied.
5. Integrate approved external compute only after capability, budget and security controls are implemented.
6. Complete end-to-end research mission acceptance and operational recovery/deployment design.

No blocker prevents technical review of this draft PR. The outstanding items prevent claiming full product acceptance or production readiness.

## Deviations from the Approved Task

No change was made to the approved D1–D5 decisions. Scope was deliberately kept to the first implementation vertical slices. The UI/API, live agents, external compute, external data acquisition and production deployment were not added because their contracts and operational controls are not yet implemented. RFC 8785 independent conformance testing remains an explicit limitation rather than being claimed complete.

## Handover and Recommended Next Steps

Review PR #43 as a draft. Start with the schema v4 migration and its legacy rollback tests, then review dataset manifest canonicalisation and dataset-version binding, experiment approval/archive enforcement, methodology immutability and milestone completion exception paths. Verify the full RFC 8785 vector set independently. Only after the technical review should the next vertical slice be planned: Project Director API and dashboard contracts. Keep PR #43 unmerged until the Project Director separately authorises a merge.

## Approval Required

This PR is **draft, open and unmerged**. Technical review and product acceptance are not complete. No PR approval, merge, release, deployment, production promotion or PROD modification is authorised by this report. PR #35 and PR #36 remain separate and unmerged. PR #7 and PR #40 remain untouched.

## Independent Review Remediation — 2026-12-29

Five findings were remediated on this PR branch: (1) direct project content/scope/ownership writes are blocked at the repository boundary, with governed scope updates recording redacted before/after values; (2) dataset registration requires a complete typed DatasetManifest with matching ID, version and schema; (3) question answer/evidence changes require the audited service path; (4) milestone reopening records the prior completion timestamp and evidence reference; and (5) experiment archival requires a matching recorded EXPERIMENT_ARCHIVAL approval.

Regression tests were added. An initial milestone-history assertion selected the initial IN_PROGRESS event rather than the reopening event; the test was corrected to select the event containing the previous completion timestamp.

Final CI on b494c7507be28d4d8a6c73f1c24ea527abf3aeb1: PR run [52557412942](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52557412942) passed with 268 tests on Python 3.11, 3.12 and 3.13. The PR completion-report job passed. Push run [52557404279](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52557404279) also passed all three Python versions.

Full independent RFC 8785 conformance-vector verification remains outstanding.


## RFC 8785 and fresh review checkpoint — 2026-12-29

Added six upstream JCS input/output fixture pairs and all 24 finite numeric samples from RFC 8785 Appendix B. The exact-output comparisons pass on all supported CI Python versions. Existing unit tests cover rejection of NaN and Infinity. See `documentation/implementation/RFC8785_CONFORMANCE.md` and `tests/fixtures/rfc8785/README.md` for test scope and third-party attribution.

The fresh review also identified and corrected two additional issues:
- Re-answering an already answered question after reopening it now requires a new outcome summary, preventing silent reuse of an old conclusion.
- Direct repository updates can no longer alter milestone completion timestamp or completion-evidence reference outside the audited transition service.

Final validated code head: `b494c7507be28d4d8a6c73f1c24ea527abf3aeb1`. PR workflow [52557412942](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52557412942) and push workflow [52557404279](https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52557404279) passed with 298 tests on Python 3.11, 3.12 and 3.13; PR completion-report validation passed.

The separate 100-million-value ES6 floating-point stress corpus has not been executed. These results are strong interoperability evidence, not a claim of exhaustive formal RFC 8785 certification.
