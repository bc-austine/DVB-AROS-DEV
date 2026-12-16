# OpenCode Implementation Brief — Phase 1 Foundation

## Assignment

Act as the software implementation agent for DVB-AROS. Implement only the Phase 1 foundation described below. The Project Director retains approval authority; the Technical Lead will review your diff and evidence.

## First actions

1. Inspect the repository and report its current state.
2. Read `AGENTS.md`, `README.md` and `documentation/architecture/SYSTEM_ARCHITECTURE.md`.
3. If the repository is not empty, do not overwrite existing work. Report conflicts and propose a safe plan.
4. Work on a feature branch. Do not push to `main`.

## Required deliverables

Create a maintainable Python package with a structure similar to:

```text
src/dvbaros/
  __init__.py
  config.py
  logging_config.py
  domain/
    __init__.py
    enums.py
    models.py
  persistence/
    __init__.py
    database.py
    repositories.py
  services/
    __init__.py
    approval_service.py
    audit_service.py
tests/
  unit/
  integration/
config/
  .env.example
documentation/
  architecture/
  decisions/
  implementation/
.github/workflows/
  ci.yml
pyproject.toml
.gitignore
README.md
AGENTS.md
```

You may improve this layout if there is a clear reason. Explain deviations.

### A. Project and configuration
- Python 3.11+ package using `pyproject.toml`.
- Runtime dependencies kept minimal: Pydantic v2 and a suitable settings package only if justified.
- pytest as a development dependency.
- Typed settings with safe defaults and validation.
- SQLite database path configurable by environment variable.
- `.env.example` must contain placeholders only.
- `.env`, database files, caches, virtual environments and secrets must be ignored by Git.

### B. Domain models
Implement Pydantic models and enums for:
- Specialist agent
- Model provider/model assignment
- Task and dependency
- Approval request and decision
- Provider/quota health event
- Handover package
- Experiment specification and result
- Compute job/checkpoint
- Audit event

Include stable IDs, UTC timestamps, explicit status enums and validation. Avoid embedding credentials in model configuration. Keep schemas serialisable to JSON.

### C. Local persistence
- SQLite initialisation and schema creation.
- Parameterised SQL.
- Transaction-safe operations.
- Repository methods for at least tasks, approvals and audit events.
- Clear handling of duplicate IDs and missing records.
- Schema version or migration-ready approach.
- No network dependency.

### D. Approval and audit primitives
- Approval service creates requests and records decisions.
- A gated-action helper must deny execution unless an authorised approval is recorded.
- Default must be deny.
- Record approval decisions and gated-action attempts in audit events.
- Do not implement actual external side effects.

### E. Tests
Use pytest and deterministic fixtures. Test:
- Valid and invalid model construction
- Enum/status validation
- JSON serialisation round trips
- SQLite initialisation and repository CRUD
- Duplicate/missing record behaviour
- Transaction rollback
- Approval required / denied / approved paths
- Audit event persistence
- Configuration defaults and invalid configuration

Mock external interfaces. No API keys or internet access should be needed to run tests.

### F. CI and documentation
- GitHub Actions workflow installs the package and runs pytest on supported Python.
- Update README with setup, test and configuration instructions.
- Add at least one concise Architecture Decision Record explaining local-first SQLite and provider-independent interfaces.
- Add a Phase 1 implementation report template or report.

## Explicit exclusions

Do not implement:
- Live LLM/provider calls
- Automatic provider quota scraping
- Agent-to-agent autonomous execution
- LangGraph or other orchestration framework
- Kaggle/Colab browser automation or account switching
- GPU scheduling or claims of available free compute
- Dashboard or deployment
- Competition submissions
- Automated merges, releases or external publication

## Acceptance criteria

Phase 1 is complete only when:
1. Package installs cleanly in a fresh Python 3.11+ virtual environment.
2. `pytest` passes and the exact command/output summary is reported.
3. SQLite works locally without network access.
4. Approval gate defaults to deny and is covered by tests.
5. Secrets are absent from tracked files and logs.
6. CI workflow is syntactically valid and runs tests.
7. Documentation matches actual implementation.
8. No excluded feature has been silently introduced.

## Required completion report

Return:
- Summary of implementation
- Repository tree
- Files changed
- Design decisions/deviations
- Exact commands executed
- Test count and pass/fail/skip counts
- CI status, if actually run
- Known limitations and risks
- Screenshots are not required; logs or command output are preferred
- Git branch and commit hash, if available

Do not state that a test or CI run passed unless you ran it and can show the evidence. Stop and ask for direction if the repository state conflicts with this assignment or if a decision would materially expand scope.
