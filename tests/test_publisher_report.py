from __future__ import annotations

from datetime import datetime, timezone

from dvbaros.domain.enums import ExecutionStatus
from dvbaros.services.execution_reporting import build_execution_report
from scripts.runner.publish_execution import (
    execution_environment_label,
    execution_run_reference,
)


REPOSITORY = "bc-austine/DVB-AROS-DEV"


def make_report(github_run_id: str | None = None):
    return build_execution_report(
        execution_id="11111111-1111-4111-8111-111111111111",
        task_id="publisher-report-test",
        status=ExecutionStatus.COMPLETED,
        started_at=datetime(2026, 12, 29, tzinfo=timezone.utc),
        summary="Test execution report context.",
        agent_exit_code=0,
        base_commit="a" * 40,
        branch="agent/publisher-report-test",
        github_run_id=github_run_id,
    )


def test_local_execution_report_does_not_claim_github_actions() -> None:
    report = make_report()

    assert execution_environment_label(report) == "authorised local workstation"
    assert execution_run_reference(report, REPOSITORY) == (
        "Authorised local workstation execution; no GitHub Actions run URL."
    )


def test_actions_execution_report_links_to_its_real_run() -> None:
    report = make_report("52506330471")

    assert execution_environment_label(report) == "ephemeral GitHub Actions runner"
    assert execution_run_reference(report, REPOSITORY) == (
        "https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52506330471"
    )
