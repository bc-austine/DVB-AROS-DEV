#!/usr/bin/env python3
"""Managed local OpenCode launcher: lock, sync, then load context and execute."""
from __future__ import annotations

import argparse
import json
import os
import re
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
    workspace = Path.cwd().resolve()
    if args.wait_interval_seconds < 1:
        raise SystemExit("Wait interval must be at least one second.")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", args.task_id):
        raise SystemExit("Task ID must contain only letters, numbers, dot, underscore or hyphen (max 64).")
    if args.base_branch != "main":
        raise SystemExit("The trusted local publisher is currently restricted to base branch main.")
    if not args.instruction_file.is_file():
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
        subprocess.run(["git", "switch", "-c", task_branch], cwd=workspace, check=True)
        # Only now is the instruction/context read.
        instruction = args.instruction_file.read_text(encoding="utf-8")
        if not instruction.strip():
            raise CoordinationError("Task instruction is empty.")
        command = [
            sys.executable, str(workspace / "scripts/runner/execute_opencode.py"),
            "--task-id", args.task_id, "--execution-id", execution_id,
            "--instruction-file", str(args.instruction_file), "--base-commit", base,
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
        child = subprocess.Popen(command, cwd=workspace, env=child_env)
        while child.poll() is None:
            try:
                lease.heartbeat()
            except CoordinationError as exc:
                child.terminate()
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                lost.append(str(exc))
                break
            time.sleep(25)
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
            published = subprocess.run(
                publisher_command, cwd=publisher_worktree, env=publisher_env,
                capture_output=True, text=True, check=False,
            )
            publisher_log = redact_sensitive_text((published.stdout or "") + "\n" + (published.stderr or ""))
            (artifact_dir / "publisher.log").write_text(publisher_log, encoding="utf-8")
            publisher_token = ""
            if published.returncode != 0:
                raise CoordinationError(
                    "Trusted publisher failed. Local execution evidence is preserved; inspect publisher.log."
                )
            print(redact_sensitive_text(published.stdout or ""), flush=True)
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
        try:
            lease.release()
        finally:
            local_lock.release()


if __name__ == "__main__":
    raise SystemExit(main())
