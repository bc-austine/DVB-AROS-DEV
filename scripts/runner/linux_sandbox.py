"""Fail-closed Linux mount-namespace sandbox for the OpenCode agent process."""

from __future__ import annotations

import platform
import shutil
import subprocess
from pathlib import Path
from typing import Sequence


class LinuxSandboxError(RuntimeError):
    """Raised when the OpenCode agent cannot be confined to the task workspace."""


def _elf_executable(path: Path) -> bool:
    try:
        with path.open("rb") as stream:
            return stream.read(4) == b"\x7fELF"
    except OSError:
        return False


def validate_linux_sandbox(
    *,
    opencode_path: str | Path | None = None,
    bwrap_path: str | Path | None = None,
) -> tuple[Path, Path]:
    """Verify bubblewrap and a self-contained Linux OpenCode executable."""
    if platform.system() != "Linux":
        raise LinuxSandboxError("OpenCode execution requires the Linux bubblewrap sandbox.")
    resolved_bwrap = Path(bwrap_path or shutil.which("bwrap") or "").resolve()
    resolved_opencode = Path(opencode_path or shutil.which("opencode") or "").resolve()
    if not resolved_bwrap.is_file():
        raise LinuxSandboxError("bubblewrap (bwrap) is required; refusing unsandboxed OpenCode execution.")
    if not resolved_opencode.is_file() or not _elf_executable(resolved_opencode):
        raise LinuxSandboxError("OpenCode must resolve to a self-contained Linux ELF executable.")
    smoke_command = [
        str(resolved_bwrap),
        "--die-with-parent",
        "--new-session",
        "--unshare-pid",
        "--ro-bind",
        "/",
        "/",
        "--tmpfs",
        "/home",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--",
        "/usr/bin/true",
    ]
    try:
        result = subprocess.run(
            smoke_command,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LinuxSandboxError("bubblewrap isolation self-test could not run.") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()[:300]
        raise LinuxSandboxError(
            "bubblewrap isolation self-test failed; refusing unsandboxed execution."
            + (f" Detail: {detail}" if detail else "")
        )
    return resolved_bwrap, resolved_opencode


def build_sandbox_command(
    command: Sequence[str],
    *,
    workspace: Path,
    isolated_home: Path,
    python_env_root: Path | None = None,
    bwrap_path: str | Path | None = None,
    opencode_path: str | Path | None = None,
) -> list[str]:
    """Run OpenCode with the host home, Windows mounts and runtime sockets hidden."""
    if not command or command[0] not in {"opencode", str(opencode_path or "")}:
        raise LinuxSandboxError("Sandbox command must start with the OpenCode executable.")
    if not workspace.is_dir() or not isolated_home.is_dir():
        raise LinuxSandboxError("Sandbox workspace and isolated home must exist.")
    resolved_bwrap, resolved_opencode = validate_linux_sandbox(
        opencode_path=opencode_path,
        bwrap_path=bwrap_path,
    )

    # Bind host sources before hiding /home: both the workspace and isolated
    # home may live below the operator's host home directory.
    args = [
        str(resolved_bwrap),
        "--die-with-parent",
        "--new-session",
        "--unshare-pid",
        "--ro-bind",
        "/",
        "/",
        "--dir",
        "/workspace",
        "--bind",
        str(workspace.resolve()),
        "/workspace",
        "--dir",
        "/opt/opencode",
        "--ro-bind",
        str(resolved_opencode),
        "/opt/opencode/opencode",
    ]

    python_path = "/usr/local/bin:/usr/bin:/bin:/opt/opencode"
    if python_env_root is not None:
        resolved_python_env = python_env_root.expanduser().resolve()
        if not resolved_python_env.is_dir():
            raise LinuxSandboxError("Python environment root is not an existing directory.")
        args.extend([
            "--dir",
            "/opt/python-env",
            "--ro-bind",
            str(resolved_python_env),
            "/opt/python-env",
        ])
        python_path = "/opt/python-env/bin:" + python_path

    # Stage the isolated home outside /home before replacing /home with tmpfs.
    # This prevents the host source path from disappearing before bubblewrap
    # can bind it into the sandbox.
    args.extend([
        "--dir",
        "/.aros-isolated-home-source",
        "--bind",
        str(isolated_home.resolve()),
        "/.aros-isolated-home-source",
        "--tmpfs",
        "/home",
        "--dir",
        "/home/runner",
        "--bind",
        "/.aros-isolated-home-source",
        "/home/runner",
        "--tmpfs",
        "/.aros-isolated-home-source",
        "--tmpfs",
        "/root",
        "--tmpfs",
        "/mnt",
        "--tmpfs",
        "/media",
        "--tmpfs",
        "/tmp",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
    ])

    for host_path in (Path("/run/user"), Path("/run/dbus"), Path("/run/credentials")):
        if host_path.exists():
            args.extend(["--tmpfs", host_path.as_posix()])

    python_path = "/usr/local/bin:/usr/bin:/bin:/opt/opencode"
    if python_env_root is not None:
        resolved_python_env = python_env_root.expanduser().resolve()
        if not resolved_python_env.is_dir():
            raise LinuxSandboxError("Python environment root is not an existing directory.")
        args.extend([
            "--dir",
            "/opt/python-env",
            "--ro-bind",
            str(resolved_python_env),
            "/opt/python-env",
        ])
        python_path = "/opt/python-env/bin:" + python_path

    args.extend(
        [
            "--chdir",
            "/workspace",
            "--clearenv",
            "--setenv",
            "HOME",
            "/home/runner",
            "--setenv",
            "USERPROFILE",
            "/home/runner",
            "--setenv",
            "XDG_CONFIG_HOME",
            "/home/runner/config",
            "--setenv",
            "XDG_DATA_HOME",
            "/home/runner/data",
            "--setenv",
            "XDG_CACHE_HOME",
            "/home/runner/cache",
            "--setenv",
            "XDG_STATE_HOME",
            "/home/runner/state",
            "--setenv",
            "XDG_RUNTIME_DIR",
            "/home/runner/runtime",
            "--setenv",
            "APPDATA",
            "/home/runner/config",
            "--setenv",
            "LOCALAPPDATA",
            "/home/runner/data",
            "--setenv",
            "GH_CONFIG_DIR",
            "/home/runner/config/gh",
            "--setenv",
            "TMP",
            "/tmp",
            "--setenv",
            "TEMP",
            "/tmp",
            "--setenv",
            "TMPDIR",
            "/tmp",
            "--setenv",
            "PATH",
            python_path,
            "--setenv",
            "GIT_CONFIG_GLOBAL",
            "/home/runner/gitconfig",
            "--setenv",
            "GIT_CONFIG_NOSYSTEM",
            "1",
            "--setenv",
            "GIT_CONFIG_COUNT",
            "2",
            "--setenv",
            "GIT_CONFIG_KEY_0",
            "credential.helper",
            "--setenv",
            "GIT_CONFIG_VALUE_0",
            "",
            "--setenv",
            "GIT_CONFIG_KEY_1",
            "core.sshCommand",
            "--setenv",
            "GIT_CONFIG_VALUE_1",
            "",
            "--setenv",
            "GIT_ALLOW_PROTOCOL",
            "file",
            "--setenv",
            "GIT_TERMINAL_PROMPT",
            "0",
            "--setenv",
            "PYTHONNOUSERSITE",
            "1",
            "--setenv",
            "PYTHONPATH",
            "/workspace/src",
            "--setenv",
            "CI",
            "1",
            "--setenv",
            "NO_COLOR",
            "1",
            "--setenv",
            "LANG",
            "C.UTF-8",
            "--setenv",
            "TERM",
            "dumb",
            "--setenv",
            "AROS_SANDBOXED",
            "1",
            "--",
            "/opt/opencode/opencode",
            *command[1:],
        ]
    )
    return args
