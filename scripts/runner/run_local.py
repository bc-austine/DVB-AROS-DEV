#!/usr/bin/env python3
"""Activation-gated local coordinator using the reviewed DEV runner bundle."""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any


REPOSITORY = "bc-austine/DVB-AROS-DEV"
BASE_BRANCH = "feat/phases-2-8-mvp-integration"
FREE_MODEL = "opencode/deepseek-v4.1-flash-free"
HEARTBEAT_SECONDS = 25
PUBLISHER_TIMEOUT_SECONDS = 900
_TASK_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_RUNNER_ROOT = Path(__file__).resolve().parents[2]
if str(_RUNNER_ROOT) not in sys.path:
    sys.path.insert(0, str(_RUNNER_ROOT))

from scripts.runner import crce_restore as crce_restore_module  # noqa: E402
from scripts.runner import local_runtime_policy as local_runtime_policy_module  # noqa: E402
from scripts.runner import local_supervisor as local_supervisor_module  # noqa: E402
from scripts.runner import runtime_bundle as runtime_bundle_module  # noqa: E402
from scripts.runner import shared_lock as shared_lock_module  # noqa: E402
from scripts.runner.local_runtime_policy import (  # noqa: E402
    PINNED_OPENCODE_VERSION,
    LocalRuntimePolicyError,
    build_agent_environment,
    prepare_isolated_home,
    validate_dev_base_ref,
    validate_opencode_version,
)
from scripts.runner.crce_restore import (  # noqa: E402
    CRCERestoreError,
    restore_latest_checkpoint,
)
from scripts.runner.runtime_bundle import (  # noqa: E402
    RuntimeBundleError,
    verify_runtime_bundle,
)
from scripts.runner.shared_lock import (  # noqa: E402
    GlobalLease,
    LocalProcessLock,
    SharedLockBusy,
    SharedLockError,
)


class LocalRunnerError(RuntimeError):
    """Raised when local runner preconditions or execution cannot be satisfied."""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--instruction-file", required=True, type=Path)
    parser.add_argument("--allowed-path", action="append", required=True)
    parser.add_argument("--base-branch", default=BASE_BRANCH)
    parser.add_argument("--max-files", type=int, default=10)
    parser.add_argument("--timeout-seconds", type=int, default=1800)
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Restore the latest durable incomplete CRCE checkpoint for this exact task and base commit.",
    )
    parser.add_argument("--output-root", type=Path, default=Path.home() / ".dvbaros" / "runs")
    parser.add_argument("--worktree-root", type=Path, default=Path.home() / ".dvbaros" / "worktrees")
    parser.add_argument(
        "--isolated-home-root",
        type=Path,
        default=Path.home() / ".dvbaros" / "opencode-homes",
    )
    parser.add_argument(
        "--activate",
        action="store_true",
        help="Enable execution only with an explicit Project Director approval reference.",
    )
    parser.add_argument("--approval-reference", default="")
    return parser.parse_args()


def activation_is_authorised(activate: bool, approval_reference: str) -> bool:
    return bool(activate and isinstance(approval_reference, str) and approval_reference.strip())


def validate_task_scope(task_id: str, allowed_paths: list[str], max_files: int) -> tuple[str, ...]:
    if not isinstance(task_id, str) or not _TASK_ID.fullmatch(task_id):
        raise LocalRunnerError("Task ID must use letters, numbers, dot, underscore or hyphen (max 64).")
    if not re.sub(r"[^A-Za-z0-9._-]+", "-", task_id).strip("-._"):
        raise LocalRunnerError("Task ID cannot form a safe checkpoint or branch name.")
    if max_files < 1 or not allowed_paths:
        raise LocalRunnerError("A positive file limit and at least one allowed path are required.")
    safe_paths: list[str] = []
    for raw in allowed_paths:
        if not isinstance(raw, str) or not raw or "\\" in raw:
            raise LocalRunnerError("Allowed paths must be non-empty repository-relative patterns.")
        path = PurePosixPath(raw)
        if path.is_absolute() or ".." in path.parts or path.as_posix() in {".", ""}:
            raise LocalRunnerError("Allowed paths must not escape the repository.")
        safe_paths.append(path.as_posix())
    return tuple(dict.fromkeys(safe_paths))


def git_text(command: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> str:
    try:
        result = subprocess.run(
            command,
            cwd=cwd,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise LocalRunnerError(f"Required local command failed: {Path(command[0]).name}.") from exc
    return result.stdout.strip()


def verify_dev_origin(workspace: Path) -> None:
    remote = git_text(["git", "remote", "get-url", "origin"], cwd=workspace)
    prefix = "https://github.com/"
    if not remote.startswith(prefix):
        raise LocalRunnerError("Origin must use the official HTTPS DEV repository URL.")
    remote_path = remote.removeprefix(prefix).removesuffix(".git")
    if remote_path.lower() != REPOSITORY.lower():
        raise LocalRunnerError("Local origin does not match the authorised DEV repository.")


def _private_directory(path: Path) -> Path:
    resolved = path.expanduser().resolve()
    resolved.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        resolved.chmod(0o700)
    return resolved


def ensure_outside_workspace(path: Path, workspace: Path) -> Path:
    resolved = path.expanduser().resolve()
    try:
        resolved.relative_to(workspace)
    except ValueError:
        return resolved
    raise LocalRunnerError("Runner state and worktree directories must be outside the repository checkout.")


def validate_state_roots(*roots: Path) -> tuple[Path, ...]:
    resolved = tuple(root.expanduser().resolve() for root in roots)
    for index, first in enumerate(resolved):
        for second in resolved[index + 1 :]:
            if first == second or first in second.parents or second in first.parents:
                raise LocalRunnerError("Output, worktree and isolated-home roots must be separate directories.")
    return resolved


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def write_local_fallback(
    output_dir: Path,
    *,
    execution_id: str,
    task_id: str,
    status: str,
    reason: str,
    base_commit: str | None,
) -> None:
    write_json(
        output_dir / "local-fallback.json",
        {
            "schema_version": 1,
            "execution_id": execution_id,
            "task_id": task_id,
            "status": status,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "base_commit": base_commit,
            "summary": "Local coordinator stopped before confirming durable publisher completion.",
            "failure_reason": reason[:500],
            "checkpoint_durable": False,
            "recovery_note": "Local evidence only; inspect the run directory and reconcile before retrying.",
        },
    )


def reconcile_stale_runs(output_root: Path, *, current_execution_id: str) -> tuple[str, ...]:
    """Record unfinished prior runs after acquiring the exclusive local/shared locks."""
    recovered: list[str] = []
    output_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    for run_dir in sorted(output_root.iterdir()):
        if (
            not run_dir.is_dir()
            or run_dir.is_symlink()
            or run_dir.name == current_execution_id
            or (run_dir / "coordinator-complete.json").is_file()
        ):
            continue
        start_path = run_dir / "local-supervisor-start.json"
        if not start_path.is_file():
            continue
        try:
            start = json.loads(start_path.read_text(encoding="utf-8"))
            execution_id = start.get("execution_id")
            task_id = start.get("task_id")
            coordinator_pid = int(start.get("coordinator_pid", 0))
            uuid.UUID(run_dir.name)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            continue
        if execution_id != run_dir.name or not isinstance(task_id, str) or not coordinator_pid:
            continue
        if local_supervisor_module.process_is_alive(coordinator_pid):
            continue

        report_path = run_dir / "execution-report.json"
        durable_report = False
        if report_path.is_file():
            try:
                report = json.loads(report_path.read_text(encoding="utf-8"))
                durable_report = isinstance(report, dict) and report.get("checkpoint_durable") is True
            except (OSError, json.JSONDecodeError):
                durable_report = False

        detected_at = datetime.now(timezone.utc).isoformat()
        recovery = {
            "schema_version": 1,
            "execution_id": execution_id,
            "task_id": task_id,
            "detected_at": detected_at,
            "status": "durable_report_found" if durable_report else "interrupted_fallback_recorded",
            "durable_report_present": durable_report,
            "checkpoint_durable": durable_report,
            "recovery_source": "next_coordinator_startup",
        }
        if durable_report:
            diagnostic_path = run_dir / "coordinator-crash-diagnostic.json"
            if not diagnostic_path.exists():
                write_json(
                    diagnostic_path,
                    {
                        **recovery,
                        "status": "coordinator_terminated_after_publication",
                        "note": "A durable publisher report exists; inspect lock release and local cleanup.",
                    },
                )
        elif not (run_dir / "local-fallback.json").exists():
            write_local_fallback(
                run_dir,
                execution_id=execution_id,
                task_id=task_id,
                status="interrupted",
                reason="An unfinished coordinator run was found during the next startup.",
                base_commit=start.get("base_commit"),
            )
        write_json(run_dir / "startup-recovery.json", recovery)
        recovered.append(execution_id)
    return tuple(recovered)


def detect_opencode_processes() -> list[str]:
    """Find unmanaged OpenCode CLI processes without matching this coordinator."""
    if os.name == "nt":
        script = (
            "Get-CimInstance Win32_Process | "
            "Select-Object ProcessId,Name,CommandLine | ConvertTo-Json -Compress"
        )
        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", script],
                check=True,
                capture_output=True,
                text=True,
            )
            payload = json.loads(result.stdout or "[]")
        except (OSError, subprocess.CalledProcessError, json.JSONDecodeError) as exc:
            raise LocalRunnerError("Could not safely inspect running processes.") from exc
        items = payload if isinstance(payload, list) else [payload]
        found = []
        for item in items:
            if not isinstance(item, dict):
                continue
            pid = str(item.get("ProcessId", ""))
            name = str(item.get("Name", ""))
            command = str(item.get("CommandLine", ""))
            if pid == str(os.getpid()):
                continue
            if name.lower() == "opencode.exe" or re.search(
                r"(?i)(?:^|[\\/])opencode(?:\.exe|\.cmd)?(?:\s|$)|\bopencode\s+run\b",
                command,
            ):
                found.append(pid)
        return found

    try:
        result = subprocess.run(
            ["ps", "-eo", "pid=,args="],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise LocalRunnerError("Could not safely inspect running processes.") from exc
    found: list[str] = []
    pattern = re.compile(
        r"(?i)(?:^|[\\/])opencode(?:\.exe|\.cmd)?(?:\s|$)|\bopencode\s+run\b"
    )
    for line in result.stdout.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2 or parts[0] == str(os.getpid()):
            continue
        if pattern.search(parts[1]):
            found.append(parts[0])
    return found


def terminate_process_tree(child: subprocess.Popen[Any]) -> None:
    if child.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(child.pid), "/T", "/F"],
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError:
            child.kill()
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
        return
    try:
        os.killpg(child.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        child.wait(timeout=10)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        child.wait()


def ensure_lock_owned(lease: GlobalLease, phase: str) -> None:
    try:
        lease.verify()
    except SharedLockError as exc:
        raise LocalRunnerError(
            f"Shared lock ownership could not be verified before {phase}."
        ) from exc


def monitor_process(
    child: subprocess.Popen[Any],
    lease: GlobalLease,
    *,
    timeout_seconds: int,
) -> int:
    deadline = time.monotonic() + timeout_seconds
    next_heartbeat = time.monotonic() + HEARTBEAT_SECONDS
    try:
        while child.poll() is None:
            if time.monotonic() >= deadline:
                terminate_process_tree(child)
                return 124
            if time.monotonic() >= next_heartbeat:
                try:
                    lease.heartbeat()
                except SharedLockError as exc:
                    raise LocalRunnerError(
                        "Shared lock ownership was lost; managed process tree terminated."
                    ) from exc
                next_heartbeat = time.monotonic() + HEARTBEAT_SECONDS
            time.sleep(1)
    except BaseException:
        terminate_process_tree(child)
        raise
    return child.returncode or 0


def build_publisher_environment(
    source: dict[str, str],
    *,
    token: str,
    publisher_home: Path,
    runtime_src: Path,
) -> dict[str, str]:
    if not token.strip():
        raise LocalRunnerError("GitHub CLI returned no trusted-publisher credential.")
    home = _private_directory(publisher_home)
    config = _private_directory(home / "config")
    data = _private_directory(home / "data")
    git_config = home / "gitconfig"
    git_config.write_text("", encoding="utf-8")
    if os.name != "nt":
        git_config.chmod(0o600)
    inherited_keys = {
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "TEMP",
        "TMP",
        "TMPDIR",
        "LANG",
        "LC_ALL",
        "TERM",
    }
    env = {key: value for key, value in source.items() if key.upper() in inherited_keys}
    if "PATH" not in env or not env["PATH"]:
        raise LocalRunnerError("PATH is required by the trusted publisher.")
    env.update(
        {
            "HOME": str(home),
            "USERPROFILE": str(home),
            "XDG_CONFIG_HOME": str(config),
            "XDG_DATA_HOME": str(data),
            "APPDATA": str(config),
            "LOCALAPPDATA": str(data),
            "GH_CONFIG_DIR": str(config / "gh"),
            "GH_TOKEN": token.strip(),
            "GITHUB_REPOSITORY": REPOSITORY,
            "PYTHONPATH": str(runtime_src),
            "GIT_CONFIG_GLOBAL": str(git_config),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_COUNT": "2",
            "GIT_CONFIG_KEY_0": "credential.helper",
            "GIT_CONFIG_VALUE_0": "",
            "GIT_CONFIG_KEY_1": "credential.helper",
            "GIT_CONFIG_VALUE_1": "!gh auth git-credential",
            "GIT_ALLOW_PROTOCOL": "https",
            "GIT_TERMINAL_PROMPT": "0",
        }
    )
    return env


def _add_worktree(workspace: Path, path: Path, commit: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    git_text(["git", "worktree", "add", "--detach", str(path), commit], cwd=workspace)


def _remove_worktree(workspace: Path, path: Path | None) -> None:
    if path is None:
        return
    subprocess.run(
        ["git", "worktree", "remove", "--force", str(path)],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=False,
    )


def _read_report_status(output_dir: Path) -> str:
    report_path = output_dir / "execution-report.json"
    if not report_path.is_file():
        return ""
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    status = report.get("status", "") if isinstance(report, dict) else ""
    return status if isinstance(status, str) else ""


def _get_publisher_token() -> str:
    try:
        result = subprocess.run(
            ["gh", "auth", "token"],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise LocalRunnerError("Trusted publisher could not obtain GitHub CLI authentication.") from exc
    return result.stdout.strip()


def run_local(args: argparse.Namespace, workspace: Path, allowed_paths: tuple[str, ...]) -> int:
    execution_id = str(uuid.uuid4())
    output_root = ensure_outside_workspace(args.output_root, workspace)
    worktree_root = ensure_outside_workspace(args.worktree_root, workspace)
    isolated_home_root = ensure_outside_workspace(args.isolated_home_root, workspace)
    output_root, worktree_root, isolated_home_root = validate_state_roots(
        output_root,
        worktree_root,
        isolated_home_root,
    )
    lock_path = ensure_outside_workspace(
        Path.home() / ".dvbaros" / "locks" / "opencode.lock",
        workspace,
    )
    output_dir: Path | None = None
    task_worktree: Path | None = None
    runtime_worktree: Path | None = None
    publisher_worktree: Path | None = None
    base_commit: str | None = None
    preserve_worktrees = False

    local_lock = LocalProcessLock(lock_path)
    lease = GlobalLease(REPOSITORY, execution_id, args.task_id, args.base_branch)
    local_lock.acquire()
    try:
        lease.acquire()
        try:
            reconcile_stale_runs(output_root, current_execution_id=execution_id)
            verify_dev_origin(workspace)
            current_branch = git_text(["git", "branch", "--show-current"], cwd=workspace)
            if current_branch != args.base_branch:
                raise LocalRunnerError(
                    f"Local checkout must be on {args.base_branch}; current branch is {current_branch or '(detached)' }."
                )
            if git_text(["git", "status", "--porcelain", "--untracked-files=all"], cwd=workspace):
                raise LocalRunnerError("Worktree is dirty; refusing to overwrite or stash local changes.")
            active = detect_opencode_processes()
            if active:
                raise LocalRunnerError(
                    "Unmanaged OpenCode process detected (PID(s): " + ", ".join(active) + ")."
                )

            instruction_path = args.instruction_file.expanduser().resolve()
            if not instruction_path.is_file():
                raise LocalRunnerError("Task instruction file does not exist.")
            instruction = instruction_path.read_text(encoding="utf-8").strip()
            if not instruction:
                raise LocalRunnerError("Task instruction file is empty.")

            git_text(
                [
                    "git",
                    "fetch",
                    "origin",
                    f"refs/heads/{args.base_branch}:refs/remotes/origin/{args.base_branch}",
                ],
                cwd=workspace,
            )
            base_commit = git_text(["git", "rev-parse", f"origin/{args.base_branch}"], cwd=workspace)
            local_commit = git_text(["git", "rev-parse", "HEAD"], cwd=workspace)
            if local_commit != base_commit:
                raise LocalRunnerError(
                    "Local checkout is not at the fetched DEV base commit; update it deliberately before retrying."
                )

            output_dir = _private_directory(output_root / execution_id)
            execution_worktrees = _private_directory(worktree_root / execution_id)
            runtime_worktree = execution_worktrees / "runtime"
            task_worktree = execution_worktrees / "task"
            publisher_worktree = execution_worktrees / "publisher"

            _add_worktree(workspace, runtime_worktree, base_commit)
            bundle = verify_runtime_bundle(runtime_worktree, base_commit)
            running_sources = (
                (Path(__file__).resolve(), bundle.coordinator),
                (Path(local_runtime_policy_module.__file__).resolve(), bundle.policy),
                (Path(shared_lock_module.__file__).resolve(), bundle.lock),
                (Path(runtime_bundle_module.__file__).resolve(), bundle.verifier),
                (Path(crce_restore_module.__file__).resolve(), bundle.crce_restore),
                (Path(local_supervisor_module.__file__).resolve(), bundle.supervisor),
            )
            if any(source.read_bytes() != pinned.read_bytes() for source, pinned in running_sources):
                raise RuntimeBundleError(
                    "A running trusted runner module differs from the immutable runtime bundle."
                )

            supervisor_env = {
                key: value
                for key, value in os.environ.items()
                if key.upper() in {
                    "PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR", "LANG"
                }
            }
            if "PATH" not in supervisor_env:
                raise LocalRunnerError("PATH is required to start the independent local supervisor.")
            supervisor_options = {"start_new_session": True} if os.name != "nt" else {
                "creationflags": (
                    getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
                )
            }
            write_json(
                output_dir / "local-supervisor-start.json",
                {
                    "execution_id": execution_id,
                    "task_id": args.task_id,
                    "supervisor_pid": None,
                    "coordinator_pid": os.getpid(),
                    "base_commit": base_commit,
                    "started_at": datetime.now(timezone.utc).isoformat(),
                },
            )
            try:
                supervisor = subprocess.Popen(
                    [
                        sys.executable,
                        str(bundle.supervisor),
                        "--output-dir", str(output_dir),
                        "--execution-id", execution_id,
                        "--task-id", args.task_id,
                        "--coordinator-pid", str(os.getpid()),
                    ],
                    cwd=runtime_worktree,
                    env=supervisor_env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    close_fds=True,
                    **supervisor_options,
                )
            except OSError as exc:
                raise LocalRunnerError(
                    "Independent local fallback supervisor could not be started; refusing execution."
                ) from exc
            write_json(
                output_dir / "local-supervisor-start.json",
                {
                    "execution_id": execution_id,
                    "task_id": args.task_id,
                    "supervisor_pid": supervisor.pid,
                    "coordinator_pid": os.getpid(),
                    "base_commit": base_commit,
                    "started_at": datetime.now(timezone.utc).isoformat(),
                },
            )

            _add_worktree(workspace, task_worktree, base_commit)
            _add_worktree(workspace, publisher_worktree, base_commit)

            isolated_home = prepare_isolated_home(isolated_home_root / execution_id)
            agent_env = build_agent_environment(os.environ, isolated_home)
            runtime_src = runtime_worktree / "src"
            # The executor imports the pinned sandbox helper from the same runtime checkout.
            # OpenCode itself receives a cleared, minimal environment inside bubblewrap.
            agent_env["PYTHONPATH"] = os.pathsep.join((str(runtime_worktree), str(runtime_src)))
            if sys.platform.startswith("linux"):
                agent_env["AROS_LINUX_SANDBOX_REQUIRED"] = "1"
            try:
                version_result = subprocess.run(
                    ["opencode", "--version"],
                    check=True,
                    capture_output=True,
                    text=True,
                    env=agent_env,
                )
            except (OSError, subprocess.CalledProcessError) as exc:
                raise LocalRunnerError("Pinned OpenCode CLI is not available on PATH.") from exc
            validate_opencode_version(version_result.stdout + "\n" + version_result.stderr)

            task_slug = re.sub(r"[^A-Za-z0-9._-]+", "-", args.task_id).strip("-._")[:48]
            task_branch = f"aros/local/{task_slug}-{execution_id[:8]}"
            restore_result = None
            effective_instruction_path = instruction_path
            if args.resume:
                restore_result = restore_latest_checkpoint(
                    workspace,
                    task_worktree,
                    task_id=args.task_id,
                    task_slug=task_slug,
                    base_commit=base_commit,
                    allowed_paths=allowed_paths,
                    max_files=args.max_files,
                    output_dir=output_dir,
                    runtime_src=runtime_src,
                )
                resume_context = restore_result.resume_context_path.read_text(encoding="utf-8")
                effective_instruction_path = output_dir / "effective-instruction.md"
                effective_instruction_path.write_text(
                    instruction + "\n\n" + resume_context,
                    encoding="utf-8",
                )
            write_json(
                output_dir / "local-coordinator-start.json",
                {
                    "execution_id": execution_id,
                    "task_id": args.task_id,
                    "approval_reference": args.approval_reference.strip(),
                    "base_branch": args.base_branch,
                    "base_commit": base_commit,
                    "runtime_commit": bundle.commit,
                    "opencode_version": PINNED_OPENCODE_VERSION,
                    "started_at": datetime.now(timezone.utc).isoformat(),
                    "environment": "authorised-local-workstation",
                    "resume_requested": args.resume,
                    "restored_checkpoint_id": (
                        restore_result.checkpoint_id if restore_result is not None else None
                    ),
                },
            )

            agent_command = [
                sys.executable,
                str(bundle.executor),
                "--task-id",
                args.task_id,
                "--execution-id",
                execution_id,
                "--instruction-file",
                str(effective_instruction_path),
                "--base-commit",
                base_commit,
                "--branch",
                task_branch,
                "--max-files",
                str(args.max_files),
                "--timeout-seconds",
                str(args.timeout_seconds),
                "--model",
                FREE_MODEL,
                "--output-dir",
                str(output_dir),
            ]
            for path in allowed_paths:
                agent_command.extend(["--allowed-path", path])
            agent_options = {"start_new_session": True} if os.name != "nt" else {
                "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            }
            agent_error: BaseException | None = None
            ensure_lock_owned(lease, "OpenCode launch")
            try:
                agent = subprocess.Popen(
                    agent_command,
                    cwd=task_worktree,
                    env=agent_env,
                    **agent_options,
                )
                agent_exit = monitor_process(
                    agent,
                    lease,
                    timeout_seconds=args.timeout_seconds + 60,
                )
            except BaseException as exc:
                try:
                    lease.verify()
                except SharedLockError as lock_error:
                    raise LocalRunnerError(
                        "Agent process stopped after shared-lock ownership became uncertain; "
                        "remote publication is prohibited."
                    ) from lock_error
                agent_error = exc
                agent_exit = 130 if isinstance(exc, KeyboardInterrupt) else 1
                write_json(
                    output_dir / "agent-process-diagnostic.json",
                    {
                        "execution_id": execution_id,
                        "task_id": args.task_id,
                        "error_type": type(exc).__name__,
                        "exit_code": agent_exit,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "shared_lock_verified": True,
                    },
                )

            ensure_lock_owned(lease, "trusted publication")
            token = _get_publisher_token()
            publisher_home = output_dir / "publisher-home"
            publisher_env = build_publisher_environment(
                os.environ,
                token=token,
                publisher_home=publisher_home,
                runtime_src=runtime_src,
            )
            publisher_command = [
                sys.executable,
                str(bundle.publisher),
                "--artifact-dir",
                str(output_dir),
                "--task-id",
                args.task_id,
                "--execution-id",
                execution_id,
                "--status",
                _read_report_status(output_dir)
                or ("interrupted" if isinstance(agent_error, KeyboardInterrupt) else ""),
                "--agent-job-result",
                "success" if agent_exit == 0 else "failure",
                "--base-ref",
                args.base_branch,
                "--max-files",
                str(args.max_files),
            ]
            for path in allowed_paths:
                publisher_command.extend(["--allowed-path", path])

            ensure_lock_owned(lease, "trusted publisher launch")
            publisher_log = output_dir / "publisher.log"
            with publisher_log.open("w", encoding="utf-8") as log_stream:
                try:
                    publisher = subprocess.Popen(
                        publisher_command,
                        cwd=publisher_worktree,
                        env=publisher_env,
                        stdout=log_stream,
                        stderr=subprocess.STDOUT,
                        **agent_options,
                    )
                except OSError as exc:
                    raise LocalRunnerError("Could not start the pinned trusted publisher.") from exc
                publisher_exit = monitor_process(
                    publisher,
                    lease,
                    timeout_seconds=PUBLISHER_TIMEOUT_SECONDS,
                )
            ensure_lock_owned(lease, "publisher completion")
            if publisher_exit != 0:
                preserve_worktrees = True
                write_local_fallback(
                    output_dir,
                    execution_id=execution_id,
                    task_id=args.task_id,
                    status="failed",
                    reason="Trusted publisher did not complete successfully.",
                    base_commit=base_commit,
                )
                raise LocalRunnerError(
                    "Trusted publisher failed; local evidence and worktrees were preserved."
                )

            for worktree in (task_worktree, publisher_worktree, runtime_worktree):
                _remove_worktree(workspace, worktree)
            if agent_error is not None:
                return 130 if isinstance(agent_error, KeyboardInterrupt) else 1
            return 0 if agent_exit == 0 else 1
        except BaseException as exc:
            if output_dir is not None:
                preserve_worktrees = preserve_worktrees or any(
                    path is not None and path.exists()
                    for path in (task_worktree, publisher_worktree, runtime_worktree)
                )
                write_local_fallback(
                    output_dir,
                    execution_id=execution_id,
                    task_id=args.task_id,
                    status=(
                        "interrupted"
                        if isinstance(exc, KeyboardInterrupt)
                        else "blocked"
                        if isinstance(
                            exc,
                            (SharedLockBusy, LocalRuntimePolicyError, CRCERestoreError),
                        )
                        else "failed"
                    ),
                    reason=type(exc).__name__,
                    base_commit=base_commit,
                )
            raise
        finally:
            try:
                lease.release()
            except SharedLockError as exc:
                if output_dir is not None:
                    write_local_fallback(
                        output_dir,
                        execution_id=execution_id,
                        task_id=args.task_id,
                        status="blocked",
                        reason="SharedLockReleaseUnconfirmed",
                        base_commit=base_commit,
                    )
                preserve_worktrees = True
                raise LocalRunnerError(
                    "Shared lock release could not be confirmed; local worktrees were preserved."
                ) from exc
    finally:
        if not preserve_worktrees:
            for worktree in (task_worktree, publisher_worktree, runtime_worktree):
                _remove_worktree(workspace, worktree)
        local_lock.release()
        if output_dir is not None:
            try:
                write_json(
                    output_dir / "coordinator-complete.json",
                    {
                        "execution_id": execution_id,
                        "task_id": args.task_id,
                        "completed_at": datetime.now(timezone.utc).isoformat(),
                        "status": "coordinator_exited",
                    },
                )
            except OSError:
                # The detached supervisor will report the missing completion marker.
                pass


def _termination_signal(signum: int, frame: Any) -> None:
    raise KeyboardInterrupt(f"Received termination signal {signum}")


def main() -> int:
    args = parse_args()
    signal.signal(signal.SIGTERM, _termination_signal)
    try:
        validate_dev_base_ref(args.base_branch)
        allowed_paths = validate_task_scope(args.task_id, args.allowed_path, args.max_files)
        if args.timeout_seconds < 60:
            raise LocalRunnerError("Execution timeout must be at least 60 seconds.")
        workspace = Path.cwd().resolve()
        verify_dev_origin(workspace)
        if args.activate and not activation_is_authorised(args.activate, args.approval_reference):
            raise LocalRunnerError("--approval-reference is required when --activate is supplied.")
        if not args.activate:
            print(
                json.dumps(
                    {
                        "repository": REPOSITORY,
                        "task_id": args.task_id,
                        "base_branch": args.base_branch,
                        "allowed_paths": list(allowed_paths),
                        "max_files": args.max_files,
                        "timeout_seconds": args.timeout_seconds,
                        "model": FREE_MODEL,
                        "opencode_version": PINNED_OPENCODE_VERSION,
                        "resume_requested": args.resume,
                        "activation_authorised": False,
                        "required_gate": "--activate plus --approval-reference",
                        "repository_sync": False,
                        "worktree_changes": False,
                        "opencode_started": False,
                    },
                    indent=2,
                )
            )
            return 0
        return run_local(args, workspace, allowed_paths)
    except KeyboardInterrupt:
        print("Local runner interrupted; managed child processes were stopped.", file=sys.stderr)
        return 130
    except (
        LocalRunnerError,
        LocalRuntimePolicyError,
        RuntimeBundleError,
        CRCERestoreError,
        SharedLockError,
        OSError,
    ) as exc:
        print(f"Local runner stopped safely: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
