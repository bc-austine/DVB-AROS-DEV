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
- **Technical Lead:** Best-Chinoziem Austine Chukwuemeka, responsible for architecture, specifications and technical review.
- **Coding agents:** replaceable implementation tools; OpenCode is a current candidate, not a permanent dependency.
- **Source of truth:** GitHub.
- **Budget:** zero. No paid APIs, hosting or automatic upgrades.

## Phase 1 status
Phase 1 establishes a local software foundation for future Operations Plane capabilities. It does not yet run autonomous agents or connect to live model providers. It must not depend on Codespaces or any other Development Plane workspace at runtime.

## Planned technology
- Python 3.11+
- Pydantic for validated domain models
- SQLite for initial local persistence
- pytest for automated tests
- GitHub Actions for lightweight CI
- Environment-based configuration

## Quick start

```bash
python -m venv .venv
# Windows PowerShell:
.venv\\Scripts\\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
pytest
```

Copy .env.example to .env only if local configuration is needed. Do not commit .env.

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
- [ADR-0002: Separate Development and Operations Planes](documentation/decisions/ADR-0002-separate-development-and-operations-planes.md)
- [ADR-0003: GitHub Actions CI/CD decision](documentation/decisions/ADR-0003-github-actions-ci-cd.md)
- [Phase 1 implementation brief](documentation/implementation/PHASE_1_OPENCODE_BRIEF.md)
- [Decision records](documentation/decisions/)

## Current limitations
Provider APIs, quota telemetry, operational Kaggle/Colab adapters, the workforce orchestrator, AFNB push delivery, dashboard and Development Plane workspace/coding-agent adapters are future increments. AFNB's initial ntfy/Android design is specified but not implemented. Availability and free-tier terms must be revalidated before implementation.
