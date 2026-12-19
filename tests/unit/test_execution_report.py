from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from dvbaros.domain import ExecutionReport, ExecutionStatus

STARTED = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
FINISHED = STARTED + timedelta(minutes=3)


def report(**overrides: object) -> ExecutionReport:
    values: dict[str, object] = {
        "execution_id": "exec-001",
        "task_id": "AROS-001",
        "status": ExecutionStatus.COMPLETED,
        "started_at": STARTED,
        "finished_at": FINISHED,
        "summary": "Implemented and verified the assigned change.",
        "agent_exit_code": 0,
        "base_commit": "a" * 40,
        "branch": "agent/AROS-001",
        "github_run_id": "123456",
        "github_run_attempt": 1,
        "changed_files": ["src/dvbaros/example.py"],
        "tests_executed": ["python -m pytest -q"],
    }
    values.update(overrides)
    return ExecutionReport.model_validate(values)


def test_completed_execution_requires_zero_exit_and_finish_time() -> None:
    result = report()
    assert result.status is ExecutionStatus.COMPLETED
    assert result.agent_exit_code == 0
    assert result.finished_at == FINISHED


def test_completed_execution_rejects_nonzero_exit() -> None:
    with pytest.raises(ValidationError, match="agent_exit_code 0"):
        report(agent_exit_code=1)


def test_completed_execution_rejects_missing_finish_time() -> None:
    with pytest.raises(ValidationError, match="requires finished_at"):
        report(finished_at=None)


def test_blocked_execution_requires_a_blocker() -> None:
    with pytest.raises(ValidationError, match="at least one blocker"):
        report(status=ExecutionStatus.BLOCKED, blockers=[])


def test_blocked_execution_accepts_recorded_blocker() -> None:
    result = report(
        status=ExecutionStatus.BLOCKED,
        agent_exit_code=1,
        blockers=["Free inference quota unavailable."],
    )
    assert result.blockers == ["Free inference quota unavailable."]


def test_finish_time_cannot_precede_start_time() -> None:
    with pytest.raises(ValidationError, match="must not precede"):
        report(finished_at=STARTED - timedelta(seconds=1))


def test_checkpoint_reference_requires_checkpoint_id() -> None:
    with pytest.raises(ValidationError, match="requires checkpoint_id"):
        report(checkpoint_reference="crce/checkpoints/AROS-001.json")


def test_execution_report_serialises_to_json() -> None:
    result = report()
    restored = ExecutionReport.model_validate_json(result.model_dump_json())
    assert restored == result
