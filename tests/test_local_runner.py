from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from scripts.runner import run_local
from scripts.runner.local_runtime_policy import build_agent_environment, prepare_isolated_home


def test_activation_requires_both_explicit_flag_and_approval_reference() -> None:
    assert run_local.activation_is_authorised(False, "PR-40") is False
    assert run_local.activation_is_authorised(True, "") is False
    assert run_local.activation_is_authorised(True, "Project Director approval: PR-40") is True


def test_task_scope_accepts_repository_relative_paths() -> None:
    assert run_local.validate_task_scope(
        "task-123",
        ["src/dvbaros/**", "tests/**"],
        5,
    ) == ("src/dvbaros/**", "tests/**")


@pytest.mark.parametrize("path", ["../outside", "/etc/passwd", ".", "src/../../outside", r"src\outside"])
def test_task_scope_rejects_paths_outside_repository(path: str) -> None:
    with pytest.raises(run_local.LocalRunnerError):
        run_local.validate_task_scope("task-123", [path], 5)


def test_publisher_environment_isolated_and_contains_only_its_own_token(
    tmp_path: Path,
) -> None:
    source = {
        "PATH": "/usr/bin",
        "HOME": "/home/operator",
        "USERPROFILE": "C:\\Users\\operator",
        "GH_TOKEN": "ambient-token-must-not-be-reused",
        "GITHUB_TOKEN": "ambient-actions-token",
        "OPENAI_API_KEY": "provider-secret",
        "GROQ_API_KEY": "provider-secret",
        "HTTP_PROXY": "http://user:secret@example.invalid",
        "SYSTEMROOT": "C:\\Windows",
        "TEMP": "/tmp",
    }
    publisher = run_local.build_publisher_environment(
        source,
        token="trusted-publisher-token",
        publisher_home=tmp_path / "publisher-home",
        runtime_src=tmp_path / "runtime" / "src",
    )

    assert publisher["GH_TOKEN"] == "trusted-publisher-token"
    assert publisher["GITHUB_REPOSITORY"] == "bc-austine/DVB-AROS-DEV"
    assert publisher["HOME"] != source["HOME"]
    assert publisher["USERPROFILE"] != source["USERPROFILE"]
    assert Path(publisher["GIT_CONFIG_GLOBAL"]).read_text(encoding="utf-8") == ""
    assert publisher["GIT_CONFIG_COUNT"] == "2"
    assert publisher["GIT_CONFIG_KEY_0"] == "credential.helper"
    assert publisher["GIT_CONFIG_VALUE_0"] == ""
    assert publisher["GIT_CONFIG_KEY_1"] == "credential.helper"
    assert publisher["GIT_CONFIG_VALUE_1"] == "!gh auth git-credential"
    assert publisher["GIT_CONFIG_NOSYSTEM"] == "1"
    assert publisher["GIT_ALLOW_PROTOCOL"] == "https"
    assert publisher["PYTHONPATH"] == str(tmp_path / "runtime" / "src")
    assert "GITHUB_TOKEN" not in publisher
    assert "OPENAI_API_KEY" not in publisher
    assert "GROQ_API_KEY" not in publisher
    assert "HTTP_PROXY" not in publisher
    assert "ambient-token-must-not-be-reused" not in publisher.values()


def test_agent_environment_never_receives_publisher_token(tmp_path: Path) -> None:
    source = {
        "PATH": "/usr/bin",
        "GH_TOKEN": "publisher-secret",
        "GITHUB_TOKEN": "actions-secret",
        "OPENAI_API_KEY": "provider-secret",
    }
    isolated = prepare_isolated_home(tmp_path / "agent-home")
    agent = build_agent_environment(source, isolated)

    assert "GH_TOKEN" not in agent
    assert "GITHUB_TOKEN" not in agent
    assert "OPENAI_API_KEY" not in agent
    assert agent["GIT_ALLOW_PROTOCOL"] == "file"


def test_verify_dev_origin_accepts_only_official_https_dev_remote(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(
        run_local,
        "git_text",
        lambda command, cwd, env=None: "https://github.com/bc-austine/DVB-AROS-DEV.git",
    )
    run_local.verify_dev_origin(tmp_path)


def test_verify_dev_origin_rejects_ssh_remote(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(
        run_local,
        "git_text",
        lambda command, cwd, env=None: "git@github.com:bc-austine/DVB-AROS-DEV.git",
    )
    with pytest.raises(run_local.LocalRunnerError, match="HTTPS"):
        run_local.verify_dev_origin(tmp_path)


def test_process_scan_finds_unmanaged_opencode_cli(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        run_local.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args[0],
            0,
            "100 /usr/bin/python scripts/runner/run_local.py\n"
            "201 node /usr/local/bin/opencode run --model free\n"
            "202 python other-task.py\n",
            "",
        ),
    )
    monkeypatch.setattr(run_local.os, "name", "posix")
    monkeypatch.setattr(run_local.os, "getpid", lambda: 100)

    assert run_local.detect_opencode_processes() == ["201"]


def test_output_and_worktree_paths_must_be_outside_checkout(tmp_path: Path) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    assert run_local.ensure_outside_workspace(tmp_path / "state", workspace) == (
        tmp_path / "state"
    )
    with pytest.raises(run_local.LocalRunnerError, match="outside"):
        run_local.ensure_outside_workspace(workspace / ".state", workspace)

def test_state_roots_must_not_overlap(tmp_path: Path) -> None:
    assert len(
        run_local.validate_state_roots(
            tmp_path / "runs",
            tmp_path / "worktrees",
            tmp_path / "homes",
        )
    ) == 3
    with pytest.raises(run_local.LocalRunnerError, match="separate"):
        run_local.validate_state_roots(
            tmp_path / "state",
            tmp_path / "state" / "worktrees",
            tmp_path / "homes",
        )

def test_monitor_terminates_process_tree_when_shared_lock_is_lost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Child:
        pid = 4321

        def poll(self):
            return None

    class Lease:
        def heartbeat(self):
            raise run_local.SharedLockError("owner changed")

    ticks = iter([0.0, 0.0, 30.0, 30.0])
    terminated = []
    monkeypatch.setattr(run_local.time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(run_local.time, "sleep", lambda _: None)
    monkeypatch.setattr(run_local, "terminate_process_tree", lambda child: terminated.append(child.pid))

    with pytest.raises(run_local.LocalRunnerError, match="ownership was lost"):
        run_local.monitor_process(Child(), Lease(), timeout_seconds=120)

    assert terminated == [4321]


def test_monitor_terminates_process_tree_on_keyboard_interrupt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Child:
        pid = 9876

        def poll(self):
            return None

    class Lease:
        def heartbeat(self):
            return None

    terminated = []
    monkeypatch.setattr(run_local.time, "monotonic", lambda: 0.0)
    monkeypatch.setattr(
        run_local.time,
        "sleep",
        lambda _: (_ for _ in ()).throw(KeyboardInterrupt()),
    )
    monkeypatch.setattr(run_local, "terminate_process_tree", lambda child: terminated.append(child.pid))

    with pytest.raises(KeyboardInterrupt):
        run_local.monitor_process(Child(), Lease(), timeout_seconds=120)

    assert terminated == [9876]

def test_lock_ownership_boundary_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    class Lease:
        def verify(self):
            raise run_local.SharedLockError("owner changed")

    with pytest.raises(run_local.LocalRunnerError, match="before publisher"):
        run_local.ensure_lock_owned(Lease(), "publisher")

@pytest.mark.parametrize("task_id", [".", "..", "..."])
def test_task_scope_rejects_task_ids_without_safe_branch_slug(task_id: str) -> None:
    with pytest.raises(run_local.LocalRunnerError, match="safe checkpoint"):
        run_local.validate_task_scope(task_id, ["src/**"], 5)



def _write_stale_run(output_root: Path, *, durable: bool = False) -> Path:
    run_id = "11111111-1111-4111-8111-111111111111"
    run_dir = output_root / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "local-supervisor-start.json").write_text(
        json.dumps({
            "execution_id": run_id,
            "task_id": "recovery-task",
            "coordinator_pid": 4321,
            "base_commit": "a" * 40,
        }),
        encoding="utf-8",
    )
    if durable:
        (run_dir / "execution-report.json").write_text(
            json.dumps({"status": "completed", "checkpoint_durable": True}),
            encoding="utf-8",
        )
    return run_dir


def test_startup_reconciliation_records_fallback_for_stale_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_root = tmp_path / "runs"
    run_dir = _write_stale_run(output_root)
    monkeypatch.setattr(run_local.local_supervisor_module, "process_is_alive", lambda pid: False)

    recovered = run_local.reconcile_stale_runs(
        output_root,
        current_execution_id="22222222-2222-4222-8222-222222222222",
    )

    fallback = json.loads((run_dir / "local-fallback.json").read_text(encoding="utf-8"))
    record = json.loads((run_dir / "startup-recovery.json").read_text(encoding="utf-8"))
    assert recovered == ("11111111-1111-4111-8111-111111111111",)
    assert fallback["status"] == "interrupted"
    assert fallback["checkpoint_durable"] is False
    assert record["recovery_source"] == "next_coordinator_startup"


def test_startup_reconciliation_preserves_durable_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_root = tmp_path / "runs"
    run_dir = _write_stale_run(output_root, durable=True)
    monkeypatch.setattr(run_local.local_supervisor_module, "process_is_alive", lambda pid: False)

    run_local.reconcile_stale_runs(
        output_root,
        current_execution_id="22222222-2222-4222-8222-222222222222",
    )

    diagnostic = json.loads(
        (run_dir / "coordinator-crash-diagnostic.json").read_text(encoding="utf-8")
    )
    assert not (run_dir / "local-fallback.json").exists()
    assert diagnostic["durable_report_present"] is True


def test_startup_reconciliation_skips_live_and_completed_runs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_root = tmp_path / "runs"
    live_dir = _write_stale_run(output_root)
    completed_dir = output_root / "33333333-3333-4333-8333-333333333333"
    completed_dir.mkdir()
    (completed_dir / "local-supervisor-start.json").write_text(
        json.dumps({
            "execution_id": completed_dir.name,
            "task_id": "completed-task",
            "coordinator_pid": 4322,
        }),
        encoding="utf-8",
    )
    (completed_dir / "coordinator-complete.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(
        run_local.local_supervisor_module,
        "process_is_alive",
        lambda pid: pid == 4321,
    )

    recovered = run_local.reconcile_stale_runs(
        output_root,
        current_execution_id="44444444-4444-4444-8444-444444444444",
    )

    assert recovered == ()
    assert not (live_dir / "local-fallback.json").exists()
    assert not (completed_dir / "local-fallback.json").exists()


def test_startup_reconciliation_ignores_malformed_run_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_root = tmp_path / "runs"
    run_dir = output_root / "55555555-5555-4555-8555-555555555555"
    run_dir.mkdir(parents=True)
    (run_dir / "local-supervisor-start.json").write_text("{", encoding="utf-8")
    monkeypatch.setattr(run_local.local_supervisor_module, "process_is_alive", lambda pid: False)

    recovered = run_local.reconcile_stale_runs(
        output_root,
        current_execution_id="66666666-6666-4666-8666-666666666666",
    )

    assert recovered == ()
    assert not (run_dir / "local-fallback.json").exists()
