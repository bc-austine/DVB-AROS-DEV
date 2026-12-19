from __future__ import annotations

from datetime import datetime, timedelta, timezone

from dvbaros.domain.enums import ExecutionStatus
from dvbaros.domain.models import ExecutionReport
from scripts.runner.publish_execution import build_pr_completion_report
from scripts.validate_pr_completion_report import validate_report


def test_generated_pr_completion_report_satisfies_ci_validator(tmp_path) -> None:
    started = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
    report = ExecutionReport(
        execution_id="00000000-0000-4000-8000-000000000001",
        task_id="AROS-TEST-001",
        status=ExecutionStatus.COMPLETED,
        started_at=started,
        finished_at=started + timedelta(minutes=2),
        summary="Implemented the bounded runner reporting change.",
        agent_exit_code=0,
        base_commit="a" * 40,
        branch="agent/AROS-TEST-001-00000000",
        changed_files=["src/dvbaros/services/example.py"],
        tests_executed=["python -m pytest -q"],
        checkpoint_id="00000000-0000-4000-8000-000000000001",
        checkpoint_reference="agent/AROS-TEST-001-00000000:.aros/checkpoints/AROS-TEST-001/checkpoint.json",
        checkpoint_durable=True,
        pull_request_url="https://github.com/bc-austine/DVB-AROS-DEV/pull/1",
    )
    markdown = build_pr_completion_report(
        report=report,
        task_id=report.task_id,
        base_ref="main",
        allowed_paths=["src/**", "tests/**"],
        branch=report.branch,
        run_url="https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/123",
        checkpoint_path=".aros/checkpoints/AROS-TEST-001/checkpoint.json",
        crce_bundle_path=".aros/checkpoints/AROS-TEST-001/crce-bundle.json",
    )
    path = tmp_path / "PR-1-completion-report.md"
    path.write_text(markdown, encoding="utf-8")
    assert validate_report(path) == []
