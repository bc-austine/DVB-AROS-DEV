# DVB-AROS

**DVB Autonomous Research Operations System** is a zero-budget, approval-governed platform for coordinating AI-assisted research and engineering work.

## Foundational architecture: two independent planes

DVB-AROS separates **building the system** from **running the system**.

### Development Plane — building DVB-AROS
Used to write, test, maintain and release the software. Development environments and coding agents are replaceable. Examples include GitHub Codespaces, local workspaces, OpenCode and Aider. None is a required operational runtime dependency.

### Operations Plane — running DVB-AROS
The deployed application coordinates specialist agents, LLM providers, coding-agent integrations where authorised, compute environments, task dependencies, workload dependencies, experiments, checkpoints, approvals and reporting.

Kaggle, Colab and other authorised compute platforms are operational execution targets, not development workspaces by definition.

An authorised mobile device may be used as a primary control interface. It provides mobile access; heavy development and research workloads execute in their respective environments.

## Initial project

DVB-AROS is designed to support managed research programmes through research planning, task coordination, experiment traceability, verification, compute scheduling and continuity across model/provider changes.

## Operating model

- **Project Director:** human strategic authority and approval owner.
- **Technical Lead:** Best-Chinoziem Austine Chukwuemeka, responsible for architecture, specifications and technical review.
- **Coding agents:** replaceable implementation tools; OpenCode is the current candidate, not a permanent dependency.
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

~~~bash
python -m venv .venv
# Windows PowerShell:
.venv\\Scripts\\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
pytest
~~~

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

- System architecture: documentation/architecture/SYSTEM_ARCHITECTURE.md
- Phase 1 implementation brief: documentation/implementation/PHASE_1_OPENCODE_BRIEF.md
- ADR-0001: documentation/decisions/ADR-0001-local-first-foundation.md
- ADR-0002: documentation/decisions/ADR-0002-separate-development-and-operations-planes.md

## Current limitations

Provider APIs, quota telemetry, operational Kaggle/Colab adapters, the workforce orchestrator, mobile dashboard and development-workspace/coding-agent adapters are future phases. Their availability and free-tier terms must be revalidated before implementation.
