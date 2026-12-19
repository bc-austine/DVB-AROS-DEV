#!/usr/bin/env python3
"""Managed local OpenCode launcher: lock, sync, then load context and execute."""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from dvbaros.redaction import redact_sensitive_text

from distributed_runtime import (
    CoordinationError, LockBusyError, GlobalLease, LocalProcessLock, detect_opencode_processes,
)



def terminate_process_tree(child: subprocess.Popen) -> None:
    """Stop OpenCode and descendants before releasing the shared execution lock."""
    if child.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(child.pid), "/T", "/F"],
            capture_output=True, text=True, check=False,
        )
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


def _termination_signal(signum, frame) -> None:
    raise KeyboardInterrupt(f"Received termination signal {signum}")

def verify_dev_origin(workspace: Path, repository: str) -> None:
    allowed = "bc-austine/DVB-AROS-DEV"
    if repository != allowed:
        raise CoordinationError(f"Local OpenCode runner is restricted to {allowed}.")
    remote = subprocess.run(
        ["git", "remote", "get-url", "origin"], cwd=workspace,
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    if remote.startswith("https://github.com/"):
        remote_path = remote.removeprefix("https://github.com/")
    elif remote.startswith("git@github.com:"):
        remote_path = remote.removeprefix("git@github.com:")
    elif remote.startswith("ssh://git@github.com/"):
        remote_path = remote.removeprefix("ssh://git@github.com/")
    else:
        raise CoordinationError("Origin must be the official GitHub DEV repository URL.")
    if remote_path.removesuffix(".git").lower() != allowed.lower():
        raise CoordinationError("Local origin does not match the authorised DEV repository.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=os.getenv("AROS_REPOSITORY", "bc-austine/DVB-AROS-DEV"))
    parser.add_argument("--base-branch", default="main")
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--instruction-file", type=Path, required=True)
    parser.add_argument("--allowed-path", action="append", required=True)
    parser.add_argument("--model", default="opencode/big-pickle")
    parser.add_argument("--max-files", type=int, default=10)
    parser.add_argument("--timeout-seconds", type=int, default=1800)
    parser.add_argument("--wait-interval-seconds", type=int, default=15)
    parser.add_argument("--no-wait", action="store_true", help="Exit instead of waiting for another run to finish.")
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, _termination_signal)
    workspace = Path.cwd().resolve()
    verify_dev_origin(workspace, args.repo)
    if args.wait_interval_seconds < 1:
        raise SystemExit("Wait interval must be at least one second.")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", args.task_id):
        raise SystemExit("Task ID must contain only letters, numbers, dot, underscore or hyphen (max 64).")
    if args.base_branch != "main":
        raise SystemExit("The trusted local publisher is currently restricted to base branch main.")
    instruction_path = args.instruction_file.resolve()
    if not instruction_path.is_file():
        raise SystemExit("Task instruction file not found.")
    local_lock = LocalProcessLock(Path.home() / ".dvbaros" / "locks" / "opencode.lock")
    lease = GlobalLease(args.repo, str(uuid.uuid4()), args.task_id, args.base_branch)
    while True:
        active = detect_opencode_processes()
        if active:
            if args.no_wait:
                raise SystemExit("OpenCode is already running locally (PID(s): " + ", ".join(active) + ").")
            print("Waiting for existing local OpenCode process to finish: " + ", ".join(active), flush=True)
            time.sleep(args.wait_interval_seconds)
            continue
        try:
            local_lock.acquire()
        except LockBusyError:
            if args.no_wait:
                raise
            print("Waiting for the existing local AROS runner to release its lock.", flush=True)
            time.sleep(args.wait_interval_seconds)
            continue
        # Re-scan after obtaining the local lock to close the process-scan race.
        active = detect_opencode_processes()
        if active:
            local_lock.release()
            if args.no_wait:
                raise SystemExit("OpenCode started locally during preflight; refusing sync.")
            time.sleep(args.wait_interval_seconds)
            continue
        try:
            lease.acquire()
            break
        except LockBusyError:
            if args.no_wait:
                local_lock.release()
                raise
            print("Waiting for another managed DEV execution to release the shared lock.", flush=True)
            time.sleep(args.wait_interval_seconds)
        except Exception:
            local_lock.release()
            raise
    lost: list[str] = []
    task_workspace: Path | None = None
    preserve_task_workspace = False
    try:
        # Repository sync and context refresh are deliberately after global lock acquisition.
        if subprocess.run(["git", "status", "--porcelain"], cwd=workspace, capture_output=True, text=True, check=True).stdout.strip():
            raise CoordinationError("Worktree is dirty; refusing to overwrite or stash local changes.")
        current_branch = subprocess.run(["git", "branch", "--show-current"], cwd=workspace, check=True, capture_output=True, text=True).stdout.strip()
        if current_branch != args.base_branch:
            raise CoordinationError(f"Local checkout must be on {args.base_branch!r}; current branch is {current_branch!r}.")
        subprocess.run(["git", "fetch", "origin", args.base_branch], cwd=workspace, check=True)
        subprocess.run(["git", "merge", "--ff-only", f"origin/{args.base_branch}"], cwd=workspace, check=True)
        base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=workspace, check=True, capture_output=True, text=True).stdout.strip()
        execution_id = str(uuid.uuid4())
        task_branch = f"aros/local/{args.task_id}-{execution_id[:8]}"
        task_workspace = Path(tempfile.mkdtemp(prefix="dvbaros-task-"))
        subprocess.run(
            ["git", "worktree", "add", "--detach", str(task_workspace), base],
            cwd=workspace, check=True, capture_output=True, text=True,
        )
        subprocess.run(["git", "switch", "-c", task_branch], cwd=task_workspace, check=True)
        # Only now is the instruction/context read.
        instruction = instruction_path.read_text(encoding="utf-8")
        if not instruction.strip():
            raise CoordinationError("Task instruction is empty.")
        command = [
            sys.executable, str(task_workspace / "scripts/runner/execute_opencode.py"),
            "--task-id", args.task_id, "--execution-id", execution_id,
            "--instruction-file", str(instruction_path), "--base-commit", base,
            "--branch", task_branch, "--max-files", str(args.max_files),
            "--timeout-seconds", str(args.timeout_seconds), "--model", args.model,
            "--output-dir", str(workspace / ".aros-runner" / "local-output"),
        ]
        for item in args.allowed_path:
            command += ["--allowed-path", item]
        approved_provider_keys = {"GROQ_API_KEY"}
        child_env = {
            k: v for k, v in os.environ.items()
            if k in approved_provider_keys
            or not any(x in k.upper() for x in ("TOKEN", "SECRET", "PASSWORD", "API_KEY", "CREDENTIAL", "GITHUB_", "GH_TOKEN"))
        }
        popen_options = {"start_new_session": True} if os.name != "nt" else {
            "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        }
        child = subprocess.Popen(command, cwd=task_workspace, env=child_env, **popen_options)
        preserve_task_workspace = True
        try:
            while child.poll() is None:
                try:
                    lease.heartbeat()
                except CoordinationError as exc:
                    terminate_process_tree(child)
                    lost.append(str(exc))
                    break
                time.sleep(25)
        except BaseException:
            terminate_process_tree(child)
            raise
        if lost:
            raise CoordinationError(lost[0])

        # Trusted publication runs only after OpenCode has exited. The GitHub
        # credential is retrieved for this publisher process only and never
        # enters the OpenCode child environment.
        artifact_dir = workspace / ".aros-runner" / "local-output"
        report_file = artifact_dir / "execution-report.json"
        report_status = ""
        if report_file.is_file():
            report_status = json.loads(report_file.read_text(encoding="utf-8")).get("status", "")
        publisher_worktree = Path(tempfile.mkdtemp(prefix="dvbaros-publisher-"))
        try:
            subprocess.run(
                ["git", "worktree", "add", "--detach", str(publisher_worktree), f"origin/{args.base_branch}"],
                cwd=workspace, check=True, capture_output=True, text=True,
            )
            token_result = subprocess.run(
                ["gh", "auth", "token"], capture_output=True, text=True, check=True,
            )
            publisher_token = token_result.stdout.strip()
            if not publisher_token:
                raise CoordinationError("GitHub CLI returned no publisher credential.")
            publisher_env = {
                key: value for key, value in os.environ.items()
                if key.upper() in {"PATH", "HOME", "USERPROFILE", "APPDATA", "SYSTEMROOT", "TEMP", "TMP"}
            }
            publisher_env["GH_TOKEN"] = publisher_token
            publisher_env["GITHUB_REPOSITORY"] = args.repo
            publisher_command = [
                sys.executable, str(workspace / "scripts/runner/publish_execution.py"),
                "--artifact-dir", str(artifact_dir),
                "--task-id", args.task_id,
                "--execution-id", execution_id,
                "--status", report_status,
                "--agent-job-result", "success" if child.returncode == 0 else "failure",
                "--base-ref", args.base_branch,
                "--max-files", str(args.max_files),
            ]
            for item in args.allowed_path:
                publisher_command += ["--allowed-path", item]
            publisher_options = {"start_new_session": True} if os.name != "nt" else {
                "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            }
            publisher_process = subprocess.Popen(
                publisher_command, cwd=publisher_worktree, env=publisher_env,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, **publisher_options,
            )
            try:
                while publisher_process.poll() is None:
                    try:
                        lease.heartbeat()
                    except CoordinationError:
                        terminate_process_tree(publisher_process)
                        raise
                    time.sleep(25)
                publisher_stdout, publisher_stderr = publisher_process.communicate()
            except BaseException:
                terminate_process_tree(publisher_process)
                raise
            publisher_log = redact_sensitive_text((publisher_stdout or "") + "\n" + (publisher_stderr or ""))
            (artifact_dir / "publisher.log").write_text(publisher_log, encoding="utf-8")
            publisher_token = ""
            if publisher_process.returncode != 0:
                raise CoordinationError(
                    "Trusted publisher failed. Local execution evidence is preserved; inspect publisher.log."
                )
            print(redact_sensitive_text(publisher_stdout or ""), flush=True)
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(task_workspace)],
                cwd=workspace, capture_output=True, text=True, check=False,
            )
            try:
                task_workspace.rmdir()
            except OSError:
                pass
            subprocess.run(
                ["git", "branch", "-D", task_branch],
                cwd=workspace, capture_output=True, text=True, check=False,
            )
            task_workspace = None
            preserve_task_workspace = False
        finally:
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(publisher_worktree)],
                cwd=workspace, capture_output=True, text=True, check=False,
            )
            try:
                publisher_worktree.rmdir()
            except OSError:
                pass
        return child.returncode or 0
    finally:
        if task_workspace is not None and not preserve_task_workspace:
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(task_workspace)],
                cwd=workspace, capture_output=True, text=True, check=False,
            )
            try:
                task_workspace.rmdir()
            except OSError:
                pass
        try:
            lease.release()
        finally:
            local_lock.release()


if __name__ == "__main__":
    raise SystemExit(main())
