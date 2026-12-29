from __future__ import annotations

import json
from pathlib import Path

from scripts.runner import local_supervisor


def test_unexpected_coordinator_exit_writes_fallback_and_diagnostic(tmp_path: Path) -> None:
    handled = local_supervisor.handle_unexpected_exit(
        tmp_path,
        execution_id="execution-123",
        task_id="task-123",
        coordinator_pid=4321,
    )

    fallback = json.loads((tmp_path / "local-fallback.json").read_text(encoding="utf-8"))
    diagnostic = json.loads(
        (tmp_path / "coordinator-crash-diagnostic.json").read_text(encoding="utf-8")
    )
    assert handled is True
    assert fallback["status"] == "interrupted"
    assert fallback["checkpoint_durable"] is False
    assert diagnostic["durable_report_present"] is False
    assert diagnostic["coordinator_pid"] == 4321


def test_unexpected_exit_preserves_existing_durable_report(tmp_path: Path) -> None:
    (tmp_path / "execution-report.json").write_text(
        json.dumps({"status": "completed", "checkpoint_durable": True}),
        encoding="utf-8",
    )

    handled = local_supervisor.handle_unexpected_exit(
        tmp_path,
        execution_id="execution-123",
        task_id="task-123",
        coordinator_pid=4321,
    )

    diagnostic = json.loads(
        (tmp_path / "coordinator-crash-diagnostic.json").read_text(encoding="utf-8")
    )
    assert handled is True
    assert not (tmp_path / "local-fallback.json").exists()
    assert diagnostic["durable_report_present"] is True


def test_supervisor_does_not_report_clean_completion(tmp_path: Path) -> None:
    (tmp_path / "coordinator-complete.json").write_text("{}", encoding="utf-8")

    handled = local_supervisor.handle_unexpected_exit(
        tmp_path,
        execution_id="execution-123",
        task_id="task-123",
        coordinator_pid=4321,
    )

    assert handled is False
    assert not (tmp_path / "local-fallback.json").exists()
    assert not (tmp_path / "coordinator-crash-diagnostic.json").exists()


def test_supervisor_waits_until_coordinator_process_is_gone(
    tmp_path: Path,
    monkeypatch,
) -> None:
    states = iter([True, False])
    monkeypatch.setattr(local_supervisor, "process_is_alive", lambda pid: next(states))
    monkeypatch.setattr(local_supervisor.time, "sleep", lambda _: None)

    result = local_supervisor.supervise(
        tmp_path,
        execution_id="execution-123",
        task_id="task-123",
        coordinator_pid=4321,
        poll_seconds=0.01,
        settle_seconds=0,
    )

    assert result == 0
    assert (tmp_path / "local-fallback.json").is_file()


def test_supervisor_process_check_treats_permission_denial_as_alive(monkeypatch) -> None:
    def denied(pid: int, signal_number: int) -> None:
        raise PermissionError

    monkeypatch.setattr(local_supervisor.os, "kill", denied)
    assert local_supervisor.process_is_alive(4321) is True
