# DVB-AROS — Coding Agent Instructions

## Authority and roles
- The Project Director is the human owner and final authority for strategy, priorities, budget, external submissions and material baseline changes.
- Best-Chinoziem Austine Chukwuemeka (Technical Lead & Solution Architect) is responsible for architecture, specifications and technical review.
- Coding agents (currently OpenCode may be used; Aider or other authorised tools may also be selected) implement bounded tasks but do not acquire approval authority.
- GitHub is the engineering source of truth.

## Foundational architecture
DVB-AROS has two separate planes:
1. **Development Plane:** environments, coding agents, build tools and CI used to build, test, maintain and release DVB-AROS.
2. **Operations Plane:** the deployed DVB-AROS application and the workloads, specialist agents, providers and compute environments it coordinates.

Never conflate a development workspace (for example, Codespaces or a local coding workspace) with an operational execution environment (for example, Kaggle or Colab). Development and operational dependencies, credentials, configurations, permissions and lifecycles must be managed separately. Normal Operations Plane operation must not depend on a Development Plane workspace remaining online.

## Non-negotiable constraints
1. Zero-budget operation. Do not add paid services, paid APIs, paid hosting, paid model routes or automatic upgrades.
2. Never expose, commit, print or log secrets, tokens, passwords or private keys.
3. Read configuration from environment variables. Commit only .env.example, never .env.
4. Do not bypass provider, Kaggle, Colab, GitHub or other platform quotas, account limits or terms.
5. Do not automate consumer web interfaces or account rotation to evade limits.
6. Do not submit to Kaggle, deploy, publish releases, merge protected branches or make external changes without explicit Project Director approval.
7. Do not claim tests, benchmarks, provider access or integrations succeeded unless they were actually executed and evidence is supplied.
8. Keep provider and coding-agent integrations behind replaceable interfaces. No provider-specific model or coding tool is a permanent dependency.
9. Specialist identities and task histories must remain independent of the LLM or coding tool used to execute a task.
10. Prefer a small, understandable implementation over premature frameworks or distributed infrastructure.

## Engineering rules
- Use Python 3.11+ unless the Project Director approves otherwise.
- Use type hints and Pydantic for validated domain models.
- Use SQLite for initial local persistence; keep persistence behind a repository/service boundary.
- Use pytest. Add tests for each meaningful behaviour and regression.
- Use deterministic tests with mocked providers. Phase 1 must not require API keys or network access.
- Use structured logging. Never log secret values or full sensitive prompts by default.
- Keep retries bounded, with backoff and explicit terminal states.
- Make approval-required actions fail closed when approval is absent.
- Use UTC timestamps internally and ISO 8601 strings at interfaces.
- Keep configuration explicit and validate it at startup.
- Document important architectural decisions in documentation/decisions/.
- Avoid unnecessary dependencies. Explain each new dependency in the implementation report.
- Do not silently change public interfaces or persisted schema semantics.

## Git workflow
- Work on a feature branch; do not push directly to protected main.
- Keep changes focused and reviewable.
- Do not merge pull requests unless explicitly authorised.
- Report changed files, commands run, test results, limitations and remaining risks.

## PR completion reports (mandatory)
For every pull request, implementation agents must produce a standardised, evidence-based completion report committed in the repository.

- **Location/name:** `documentation/implementation/pr-reports/PR-<number>-completion-report.md` (one report per PR, named by PR number).
- **Template:** follow the required structure used by repository PR reports (Executive Summary through Approval Required). Do not omit required sections.
- **Evidence integrity:** distinguish verified results, agent-reported results not independently verified, tests not run, failed checks, and deferred work. Never invent test results, CI status, links, approvals, or evidence.
- **Security:** never include secrets, tokens, passwords, private keys, or sensitive personal data.
- **Process requirements:**
  1. Create the correctly named report for the PR.
  2. Update it as implementation progresses.
  3. Record actual test commands and results.
  4. Include failures and unresolved issues honestly.
  5. Commit the report with the implementation.
  6. Verify that the report is included in the PR.
  7. Never declare completion merely because code changes have been committed.
- **Reviewability:** the report must be understandable independently of the local machine or agent session and must preserve enough context for another authorised reviewer/LLM to continue the work.
- **GitHub PRs:** the PR description must identify the exact report path and summarise tests/CI, limitations/deviations, and outstanding approvals. Do not merge, release, deploy, or take other approval-required external actions without explicit Project Director approval.

## Phase 1 scope boundary
Implement the Operations Plane's local foundation only: package skeleton, configuration, domain schemas, local SQLite persistence, audit events, approval gate primitives, tests, documentation and lightweight CI.
Do not implement autonomous multi-agent execution, live model-provider calls, quota scraping, browser automation, Kaggle/Colab automation, Development Plane workspace provisioning, live coding-agent control, dashboard deployment or competition submission workflows in Phase 1.


## Development Plane OpenCode runner rules

The approved OpenCode runner architecture and its gated local-workstation extension are defined in `documentation/architecture/OPENCODE_GITHUB_ACTIONS_RUNNER.md`, ADR-0006 and ADR-0007.

- OpenCode may run in either ephemeral GitHub Actions `ubuntu-latest` runners or an explicitly authorised Development Plane local workstation using the governed local coordinator. A local workstation is not an Operations Plane host. Local execution remains disabled until its implementation, shared-lock safeguards, security isolation and acceptance tests have passed and the Project Director explicitly authorises activation. Never use Codespaces or a persistent Operations Plane host for this workflow.
- Use free inference only. Do not select paid models, paid fallbacks, credits, auto-recharge or quota workarounds. Stop safely when free inference is unavailable.
- The OpenCode process is read-only at GitHub level in every environment. Never request, expose or inherit GitHub write credentials, the user's GitHub CLI authentication context, shared-lock credentials or publisher credentials into the OpenCode process. Local coordinator and trusted publisher processes must be isolated from the agent process.
- Do not push branches, create PRs, approve reviews, merge, publish releases, deploy or promote to PROD from the agent process. A separate least-privilege trusted publisher handles successful patch publication and opens a PR for independent review. For local execution, publication must remain a separate, explicit coordinator action after the agent process has stopped and its patch has been validated.
- Every run must have a unique execution ID and preserve structured progress, outcome, logs, change summary, test evidence and a verified CRCE checkpoint.
- Never treat a missing report, timeout, cancellation, failed artifact upload or publisher error as success.
- Never claim a checkpoint was saved unless durable storage and integrity checks confirm it.
- Keep evidence secret-safe. Do not export raw sessions or environment variables by default.
- The reporting job must run after failures and produce fallback diagnostics when the agent cannot write its own report.
- A PR is a proposal for independent review. CI success is not approval. Never merge or bypass the Project Director's approval.
