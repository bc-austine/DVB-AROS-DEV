from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from scripts.runner import execute_opencode, linux_sandbox


def test_build_sandbox_command_binds_only_task_workspace_and_isolated_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    home = tmp_path / "isolated-home"
    workspace.mkdir()
    home.mkdir()
    monkeypatch.setattr(
        linux_sandbox,
        "validate_linux_sandbox",
        lambda **_: (Path("/usr/bin/bwrap"), Path("/usr/bin/opencode")),
    )

    command = linux_sandbox.build_sandbox_command(
        ["opencode", "run", "--model", "free-model"],
        workspace=workspace,
        isolated_home=home,
    )

    assert command[0] == "/usr/bin/bwrap"
    assert "--ro-bind" in command
    assert str(workspace.resolve()) in command
    assert str(home.resolve()) in command
    assert "/workspace" in command
    assert "/home/runner" in command
    assert "--clearenv" in command
    assert "AROS_SANDBOXED" in command
    assert command[-4:] == ["/opt/opencode/opencode", "run", "--model", "free-model"]


def test_build_sandbox_command_rejects_missing_workspace(
    tmp_path: Path,
) -> None:
    with pytest.raises(linux_sandbox.LinuxSandboxError, match="must exist"):
        linux_sandbox.build_sandbox_command(
            ["opencode", "run"],
            workspace=tmp_path / "missing",
            isolated_home=tmp_path,
        )


def test_executor_uses_sandbox_when_local_linux_policy_requires_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AROS_LINUX_SANDBOX_REQUIRED", "1")
    monkeypatch.setenv("HOME", str(tmp_path / "isolated-home"))
    (tmp_path / "isolated-home").mkdir()
    observed: dict[str, object] = {}

    def build(command, **kwargs):
        observed["original_command"] = command
        observed["workspace"] = kwargs["workspace"]
        observed["home"] = kwargs["isolated_home"]
        return ["/usr/bin/bwrap", "--", "/opt/opencode/opencode", "run"]

    def run(command, **kwargs):
        observed["launched_command"] = command
        return subprocess.CompletedProcess(command, 0, "{}", "")

    monkeypatch.setattr(execute_opencode, "build_sandbox_command", build)
    monkeypatch.setattr(execute_opencode.subprocess, "run", run)

    result = execute_opencode.run_agent(
        prompt="test task",
        model="opencode/deepseek-v4.1-flash-free",
        timeout_seconds=60,
        workspace=tmp_path,
        output_dir=tmp_path / "logs",
    )

    assert result[0] == 0
    assert observed["launched_command"][0] == "/usr/bin/bwrap"


def test_executor_refuses_unsandboxed_fallback_when_sandbox_validation_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AROS_LINUX_SANDBOX_REQUIRED", "1")
    monkeypatch.setenv("HOME", str(tmp_path / "isolated-home"))
    monkeypatch.setattr(
        execute_opencode,
        "build_sandbox_command",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            linux_sandbox.LinuxSandboxError("bwrap unavailable")
        ),
    )
    monkeypatch.setattr(
        execute_opencode.subprocess,
        "run",
        lambda *args, **kwargs: pytest.fail("unsandboxed subprocess must never launch"),
    )

    with pytest.raises(RuntimeError, match="refusing unsandboxed"):
        execute_opencode.run_agent(
            prompt="test task",
            model="opencode/deepseek-v4.1-flash-free",
            timeout_seconds=60,
            workspace=tmp_path,
            output_dir=tmp_path / "logs",
        )
