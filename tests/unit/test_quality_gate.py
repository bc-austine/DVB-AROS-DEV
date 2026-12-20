"""Security regression tests for the bounded local quality gate."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from dvbaros.domain.enums import EvidenceStatus
from dvbaros.domain.models import Task
from dvbaros.persistence.repositories import TaskRepository
from dvbaros.services.quality_gate import (
    LocalCommandQualityGate,
    QualityCommandProfile,
)


def _task(harness, task_id: str = "T-QG") -> None:
    TaskRepository(harness.database).add(
        Task(id=task_id, title="Quality gate test", description="test task")
    )


def _gate(harness, **kwargs) -> LocalCommandQualityGate:
    return LocalCommandQualityGate(
        harness.evidence, harness.audit, harness.tasks, **kwargs
    )


def test_allowed_profile_records_passing_evidence_and_audit(mvp_harness) -> None:
    _task(mvp_harness)
    record = _gate(mvp_harness).run(
        "T-QG", profile=QualityCommandProfile.PIP_CHECK
    )

    assert record.status is EvidenceStatus.PASSED
    assert record.exit_code == 0
    assert record.evidence_type == "quality_gate"
    assert record.metadata["profile"] == "pip_check"
    assert "pip" in record.command
    assert mvp_harness.evidence.latest_for_task(
        "T-QG", evidence_type="quality_gate", status=EvidenceStatus.PASSED
    )
    events = mvp_harness.audit_events.list(entity_type="task", entity_id="T-QG")
    assert any(event.event_type.value == "evidence.recorded" for event in events)


def test_unknown_profile_is_rejected_before_execution(mvp_harness) -> None:
    _task(mvp_harness)
    with pytest.raises(ValueError, match="QualityCommandProfile"):
        _gate(mvp_harness).run("T-QG", profile="python -c arbitrary")


def test_callers_cannot_supply_executable_or_arguments(mvp_harness) -> None:
    _task(mvp_harness)
    with pytest.raises(TypeError):
        _gate(mvp_harness).run(
            "T-QG",
            profile=QualityCommandProfile.PIP_CHECK,
            command=("python", "-c", "print('unsafe')"),
        )


def test_nonexistent_task_is_rejected(mvp_harness) -> None:
    with pytest.raises(ValueError, match="task does not exist"):
        _gate(mvp_harness).run(
            "T-MISSING", profile=QualityCommandProfile.PIP_CHECK
        )


def test_working_directory_outside_trusted_root_is_rejected(
    mvp_harness, tmp_path: Path
) -> None:
    _task(mvp_harness)
    outside = tmp_path / "outside"
    outside.mkdir()
    gate = _gate(mvp_harness, trusted_roots=(Path(__file__).resolve().parents[2],))
    with pytest.raises(ValueError, match="approved trusted root"):
        gate.run("T-QG", profile=QualityCommandProfile.PIP_CHECK, cwd=outside)


def test_symlink_escape_is_rejected(mvp_harness, tmp_path: Path) -> None:
    _task(mvp_harness)
    trusted = tmp_path / "trusted"
    outside = tmp_path / "outside"
    trusted.mkdir()
    outside.mkdir()
    link = trusted / "escape"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks are unavailable on this platform")
    gate = _gate(mvp_harness, trusted_roots=(trusted,))
    with pytest.raises(ValueError, match="approved trusted root"):
        gate.run("T-QG", profile=QualityCommandProfile.PIP_CHECK, cwd=link)


def test_timeout_is_recorded_as_error(mvp_harness, monkeypatch) -> None:
    _task(mvp_harness)
    gate = _gate(mvp_harness, timeout_seconds=1)

    def timed_out(command, cwd):
        raise subprocess.TimeoutExpired(command, 1, output=b"partial output")

    monkeypatch.setattr(gate, "_execute", timed_out)
    record = gate.run("T-QG", profile=QualityCommandProfile.PIP_CHECK)

    assert record.status is EvidenceStatus.ERROR
    assert record.exit_code == -2
    assert record.output_digest
    assert "partial output" not in record.model_dump_json()


def test_invalid_timeout_is_rejected(mvp_harness) -> None:
    with pytest.raises(ValueError, match="positive"):
        _gate(mvp_harness, timeout_seconds=0)


def test_timeout_kills_posix_process_group(mvp_harness, monkeypatch) -> None:
    import os

    if os.name != "posix":
        pytest.skip("process-group termination assertion is POSIX-specific")
    _task(mvp_harness)
    gate = _gate(mvp_harness, timeout_seconds=1)
    calls = []

    class FakeProcess:
        pid = 43210
        returncode = -9

        def __init__(self, *args, **kwargs):
            self.args = args

        def communicate(self, timeout=None):
            if timeout is not None:
                raise subprocess.TimeoutExpired(self.args[0], timeout, output=b"partial")
            return b"partial", None

    monkeypatch.setattr(subprocess, "Popen", FakeProcess)
    monkeypatch.setattr(os, "killpg", lambda pid, sig: calls.append((pid, sig)))
    with pytest.raises(subprocess.TimeoutExpired):
        gate._execute(("fixed-profile-command",), Path(__file__).resolve().parents[2])

    assert calls == [(43210, __import__("signal").SIGKILL)]


def test_missing_discovered_root_requires_explicit_trusted_roots(
    mvp_harness, monkeypatch
) -> None:
    monkeypatch.setattr(LocalCommandQualityGate, "_REPOSITORY_ROOT", None)
    with pytest.raises(ValueError, match="trusted_roots must be configured"):
        LocalCommandQualityGate(
            mvp_harness.evidence, mvp_harness.audit, mvp_harness.tasks
        )
