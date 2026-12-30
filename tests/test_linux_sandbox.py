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
    assert "/var/tmp/dvbaros-workspace" in command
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


def test_real_bubblewrap_namespace_hides_host_home_and_limits_writable_mounts(
    tmp_path: Path,
) -> None:
    import shutil
    import sys

    if sys.platform != "linux":
        pytest.skip("bubblewrap integration is Linux-only")
    bwrap = shutil.which("bwrap")
    if not bwrap:
        pytest.skip("bubblewrap is not installed")

    # setup-python prepends its dynamically linked interpreter under /opt.
    # The sandbox intentionally hides /opt, so use Ubuntu's system interpreter
    # for this namespace probe; the test is about mount isolation, not Python.
    system_python = Path("/usr/bin/python3")
    if not system_python.is_file():
        pytest.skip("system Python is unavailable for the bubblewrap probe")

    host_sentinel = Path.home() / ".dvbaros-host-home-sentinel"
    workspace = tmp_path / "workspace"
    isolated_home = tmp_path / "isolated-home"
    workspace.mkdir()
    isolated_home.mkdir()
    host_sentinel.write_text("must-not-be-visible", encoding="utf-8")
    try:
        probe = (
            "from pathlib import Path; "
            "assert not Path('/home/runner/.dvbaros-host-home-sentinel').exists(); "
            "assert Path('/home/runner').is_dir(); "
            "assert Path('/var/tmp/dvbaros-workspace').is_dir(); "
            "Path('/var/tmp/dvbaros-workspace/sandbox-write-probe').write_text('ok'); "
            "assert Path('/var/tmp/dvbaros-workspace/sandbox-write-probe').read_text() == 'ok'; "
            "print('bubblewrap namespace checks passed')"
        )
        command = linux_sandbox.build_sandbox_command(
            ["opencode", "-c", probe],
            workspace=workspace,
            isolated_home=isolated_home,
            bwrap_path=bwrap,
            opencode_path=str(system_python),
        )
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert result.returncode == 0, result.stderr or result.stdout
        assert "bubblewrap namespace checks passed" in result.stdout
        assert (workspace / "sandbox-write-probe").read_text(encoding="utf-8") == "ok"
    finally:
        host_sentinel.unlink(missing_ok=True)
