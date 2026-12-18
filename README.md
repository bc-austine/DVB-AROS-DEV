# DVB-AROS

**DVB Autonomous Research Operations System** is a zero-budget, approval-governed platform for coordinating AI-assisted research and engineering work.

## Foundational architecture: two independent planes

DVB-AROS separates **building the system** from **running the system**.

### Development Plane — building DVB-AROS
Used to write, test, maintain and release the software. Development workspaces and coding agents are replaceable. Examples include a local workstation, GitHub Codespaces, OpenCode and Aider. None is a required operational runtime dependency.

### Operations Plane — running DVB-AROS
The deployed application coordinates specialist agents, LLM providers, authorised coding-agent integrations, compute environments, task dependencies, workload dependencies, experiments, checkpoints, approvals and reporting.

Kaggle and Colab are operational execution targets, not development workspaces by definition. 

The two planes have separate lifecycles, dependency manifests, credentials, permissions and health/recovery procedures. They interact through versioned artefacts, explicit interfaces and approved release/deployment steps.

## Initial project
DVB-AROS is designed to support managed research programmes through research planning, task coordination, experiment traceability, verification, compute scheduling and continuity across model/provider changes.

## Operating model
- **Project Director:** human strategic authority and approval owner.
- **Best-Chinoziem Austine Chukwuemeka (Technical Lead & Solution Architect):** responsible for architecture, specifications and technical review.
- **Coding agents:** replaceable implementation tools; OpenCode is a current candidate, not a permanent dependency.
- **Source of truth:** GitHub.
- **Budget:** zero. No paid APIs, hosting or automatic upgrades.

## Phase 1 status

Phase 1 implements a local, offline-testable Operations Plane foundation:

- validated Pydantic domain models and constrained enums;
- environment-driven settings with safe defaults;
- local SQLite persistence behind repository classes;
- audit event persistence and fail-closed approval primitives;
- deterministic pytest coverage and GitHub Actions CI;
- structured logging with secret-value redaction.

It does **not** run autonomous agents, call live model providers, scrape quotas, automate Kaggle/Colab, provision development workspaces, deploy dashboards or submit competitions. It does not require a Development Plane workspace at runtime.

## Phases 2–8 local MVP

A deterministic, locally runnable vertical slice is implemented on the feature branch `feat/phases-2-8-mvp-integration`. It covers the orchestrator, workforce, provider-independent adapters, quality gate, compute dry run, checkpoint/resume and a read-only CLI dashboard. No live provider, GitHub write, compute provisioning, credential or deployment path is included.

Run the integrated demonstration from the repository root:

```bash
.venv/bin/python scripts/run_mvp_demo.py
```

Show status for an existing local database:

```bash
.venv/bin/python -m dvbaros.dashboard status --database ./data/dvbaros.db --task-id T-MAIN
```

The verifier used by the demonstration is an explicitly labelled **test-only fixture**. It is not authentication and not a Project Director decision. Production/default verification is fail-closed and requires a genuinely recorded approval decision through `ApprovalService`.

## Requirements

- Python 3.11+
- No API keys or network access are needed to install from an already available package index and run the tests.

## Quick start

```bash
python -m venv .venv
# Windows PowerShell:
.venv\\Scripts\\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m pytest
```

Copy `config/.env.example` to `.env` only if local configuration is needed, or export the variables directly. Never commit `.env`.

## Configuration

Settings are read from `DVB_AROS_*` environment variables (or an optional local `.env` file):

| Variable | Default | Purpose |
|---|---|---|
| `DVB_AROS_ENVIRONMENT` | `development` | `development`, `test` or `production` |
| `DVB_AROS_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL` |
| `DVB_AROS_DATABASE_PATH` | `./data/dvbaros.db` | Local SQLite path with `.db`, `.sqlite` or `.sqlite3` suffix |

Example:

```bash
export DVB_AROS_DATABASE_PATH="./data/local.sqlite3"
```

Use:

```python
from dvbaros.config import get_settings
from dvbaros.persistence.database import Database

settings = get_settings()
database = Database(settings.database_path)
database.initialize()
```

## Package layout

```text
src/dvbaros/
  config.py
  logging_config.py
  domain/
    enums.py
    models.py
  persistence/
    database.py
    repositories.py
  services/
    audit_service.py
    approval_service.py
    task_dependencies.py
    task_queue.py
    orchestrator.py
    workforce.py
    workers.py
    coding_agent.py
    quality_gate.py
    compute_manager.py
    checkpoint.py
  dashboard/
    __init__.py
    __main__.py
    status.py
tests/
  unit/
  integration/
scripts/run_mvp_demo.py
config/.env.example
.github/workflows/ci.yml
```

## Repository principles
1. Keep Development and Operations Plane lifecycles, credentials, configurations and dependency manifests separate.
2. Approval before consequential external actions.
3. Full traceability for tasks, decisions, experiments and handovers.
4. Provider and coding-agent independence.
5. Independent verification; code authors are not sole approvers of correctness.
6. Honest reporting: no invented metrics or success claims.
7. Platform terms and quotas must be respected.

## Documentation
- [System architecture](documentation/architecture/SYSTEM_ARCHITECTURE.md)
- [AFNB notification bridge specification](documentation/architecture/AFNB_NOTIFICATION_BRIDGE.md)
- [CI/CD architecture and implementation specification](documentation/architecture/CI_CD_ARCHITECTURE.md)
- [ADR-0001: Local-first Phase 1 foundation](documentation/decisions/ADR-0001-local-first-foundation.md)
- [ADR-0002: Separate Development and Operations Planes](documentation/decisions/ADR-0002-separate-development-and-operations-planes.md)
- [ADR-0002: Agent Feedback and Notification Bridge](documentation/decisions/ADR-0002-agent-feedback-notification-bridge.md)
- [ADR-0003: GitHub Actions CI/CD decision](documentation/decisions/ADR-0003-github-actions-ci-cd.md)
- [ADR-0004: Phase 1 implementation boundary](documentation/decisions/ADR-0004-phase-1-implementation-boundary.md)
- [ADR-0005: Phases 2–8 local MVP boundary](documentation/decisions/ADR-0005-phases-2-8-mvp-boundary.md)
- [Phase 1 implementation brief](documentation/implementation/PHASE_1_OPENCODE_BRIEF.md)
- [Phase 1 implementation report](documentation/implementation/PHASE_1_IMPLEMENTATION_REPORT.md)
- [Decision records](documentation/decisions/)

## Current limitations

The Phases 2–8 increment implements a deterministic local orchestrator, workforce, dry-run adapters, quality gate, continuity services and a local read-only CLI. It does **not** implement live provider APIs, quota telemetry, operational Kaggle/Colab provisioning, live GitHub writes, real authentication, AFNB push delivery, hosted dashboard/deployment, competition submission or Development Plane workspace/coding-agent control. Those remain future increments; availability and free-tier terms must be revalidated before implementation. Mocks, interfaces and dry-run adapters are not live integrations.
