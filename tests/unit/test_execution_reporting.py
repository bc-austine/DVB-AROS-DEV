from __future__ import annotations

from datetime import datetime, timezone

import pytest

from dvbaros.domain.enums import ExecutionStatus
from dvbaros.services.execution_reporting import (
    ExecutionReportingError,
    build_execution_report,
    classify_execution,
    validate_agent_result,
    validate_changed_paths,
)


def test_validate_agent_result_accepts_completed_report() -> None:
    result = validate_agent_result(
        {
            "status": "completed",
            "summary": "Implemented the requested change.",
            "blockers": [],
            "tests_executed": ["python -m pytest -q"],
            "limitations": [],
        }
    )
    assert result["status"] == "completed"
    assert result["tests_executed"] == ["python -m pytest -q"]


def test_validate_agent_result_rejects_unknown_fields() -> None:
    with pytest.raises(ExecutionReportingError, match="unsupported fields"):
        validate_agent_result(
            {"status": "completed", "summary": "Done", "api_key": "must-not-appear"}
        )


def test_validate_agent_result_requires_blocker_for_blocked_status() -> None:
    with pytest.raises(ExecutionReportingError, match="identify a blocker"):
        validate_agent_result({"status": "blocked", "summary": "Waiting"})


@pytest.mark.parametrize(
    ("agent_result", "exit_code", "timed_out", "expected"),
    [
        ({"status": "completed"}, 0, False, ExecutionStatus.COMPLETED),
        ({"status": "completed"}, 1, False, ExecutionStatus.FAILED),
        ({"status": "partial"}, 1, False, ExecutionStatus.PARTIAL),
        ({"status": "blocked"}, 1, False, ExecutionStatus.BLOCKED),
        (None, 0, False, ExecutionStatus.FAILED),
        ({"status": "completed"}, 143, True, ExecutionStatus.INTERRUPTED),
    ],
)
def test_classify_execution(
    agent_result: dict[str, str] | None,
    exit_code: int,
    timed_out: bool,
    expected: ExecutionStatus,
) -> None:
    assert (
        classify_execution(agent_result, exit_code=exit_code, timed_out=timed_out)
        is expected
    )


def test_validate_changed_paths_accepts_in_scope_files() -> None:
    assert validate_changed_paths(
        ["src/dvbaros/service.py", "tests/unit/test_service.py"],
        allowed_paths=("src/**", "tests/**"),
        max_files=2,
    ) == ("src/dvbaros/service.py", "tests/unit/test_service.py")


@pytest.mark.parametrize(
    "path",
    [
        "../outside.py",
        "/tmp/outside.py",
        "config/.env",
        "config/.env.production",
        "data/local.sqlite",
        "secrets/private.pem",
    ],
)
def test_validate_changed_paths_rejects_unsafe_paths(path: str) -> None:
    with pytest.raises(ExecutionReportingError):
        validate_changed_paths(
            [path], allowed_paths=("**",), max_files=10
        )


def test_validate_changed_paths_enforces_scope_and_file_limit() -> None:
    with pytest.raises(ExecutionReportingError, match="outside the task scope"):
        validate_changed_paths(
            ["src/module.py"], allowed_paths=("tests/**",), max_files=5
        )
    with pytest.raises(ExecutionReportingError, match="exceeds the task limit"):
        validate_changed_paths(
            ["src/a.py", "src/b.py"],
            allowed_paths=("src/**",),
            max_files=1,
        )


def test_build_execution_report_creates_a_valid_domain_record() -> None:
    started = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
    report = build_execution_report(
        execution_id="exec-001",
        task_id="AROS-001",
        status=ExecutionStatus.COMPLETED,
        started_at=started,
        summary="Implementation completed.",
        agent_exit_code=0,
        base_commit="a" * 40,
        branch="agent/AROS-001",
        changed_files=("src/dvbaros/service.py",),
        tests_executed=("python -m pytest -q",),
    )
    assert report.status is ExecutionStatus.COMPLETED
    assert report.changed_files == ["src/dvbaros/service.py"]
