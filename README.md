# DVB-AROS

**DVB Autonomous Research Operations System** is a zero-budget, approval-governed platform for coordinating AI-assisted research and engineering work.

## Initial project
DVB-AROS is designed to support managed research programmes through research planning, task coordination, experiment traceability, verification, compute scheduling and continuity across model/provider changes.

## Operating model
- **Project Director:** human strategic authority and approval owner.
- **Technical Lead:** Best-Chinoziem Austine Chukwuemeka, responsible for architecture, specifications and technical review.
- **Implementation environment:** OpenCode, used to inspect, implement and test bounded engineering tasks.
- **Source of truth:** GitHub.
- **Budget:** zero. No paid APIs, hosting or automatic upgrades.

## Phase 1 status
Phase 1 establishes the local software foundation. It does not yet run autonomous agents or connect to live model providers.

## Planned technology
- Python 3.11+
- Pydantic for validated domain models
- SQLite for local persistence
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

Copy `.env.example` to `.env` only if local configuration is needed. Do not commit `.env`.

## Repository principles
1. Approval before consequential external actions.
2. Full traceability for tasks, decisions, experiments and handovers.
3. Provider independence and replaceable model adapters.
4. Independent verification; code authors are not sole approvers of correctness.
5. Honest reporting: no invented metrics or success claims.
6. Platform terms and quotas must be respected.

## Documentation
- [System architecture](documentation/architecture/SYSTEM_ARCHITECTURE.md)
- [AFNB notification bridge specification](documentation/architecture/AFNB_NOTIFICATION_BRIDGE.md)
- [CI/CD architecture and implementation specification](documentation/architecture/CI_CD_ARCHITECTURE.md)
- [ADR-0003: GitHub Actions CI/CD decision](documentation/decisions/ADR-0003-github-actions-ci-cd.md)
- [Phase 1 implementation brief](documentation/implementation/PHASE_1_OPENCODE_BRIEF.md)
- [Decision records](documentation/decisions/)

## Current limitations
Provider APIs, quota telemetry, Kaggle/Colab execution adapters, the workforce orchestrator, AFNB push delivery and dashboard are future increments. AFNB's initial ntfy/Android design is specified but not implemented. Availability and free-tier terms must be revalidated before implementation.
