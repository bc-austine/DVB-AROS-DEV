#!/usr/bin/env python3
"""Managed local OpenCode launcher: lock, sync, then load context and execute."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from distributed_runtime import CoordinationError, GlobalLease, LocalProcessLock, detect_opencode_processes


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
    args = parser.parse_args()
    workspace = Path.cwd().resolve()
    if detect_opencode_processes():
        raise SystemExit("An OpenCode process is already active locally; refusing repository sync.")
    if not args.instruction_file.is_file():
        raise SystemExit("Task instruction file not found.")
    local_lock = LocalProcessLock(Path.home() / ".dvbaros" / "locks" / "opencode.lock")
    local_lock.acquire()
    lease = GlobalLease(args.repo, str(uuid.uuid4()), args.task_id, args.base_branch)
    stop = threading.Event()
    lost: list[str] = []
    try:
        lease.acquire()
        # Repository sync and context refresh are deliberately after global lock acquisition.
        if subprocess.run(["git", "status", "--porcelain"], cwd=workspace, capture_output=True, text=True, check=True).stdout.strip():
            raise CoordinationError("Worktree is dirty; refusing to overwrite or stash local changes.")
        subprocess.run(["git", "fetch", "origin", args.base_branch], cwd=workspace, check=True)
        subprocess.run(["git", "merge", "--ff-only", f"origin/{args.base_branch}"], cwd=workspace, check=True)
        base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=workspace, check=True, capture_output=True, text=True).stdout.strip()
        # Only now is the instruction/context read.
        instruction = args.instruction_file.read_text(encoding="utf-8")
        if not instruction.strip():
            raise CoordinationError("Task instruction is empty.")
        command = [
            sys.executable, str(workspace / "scripts/runner/execute_opencode.py"),
            "--task-id", args.task_id, "--execution-id", str(uuid.uuid4()),
            "--instruction-file", str(args.instruction_file), "--base-commit", base,
            "--branch", args.base_branch, "--max-files", str(args.max_files),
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
        return child.returncode or 0
    finally:
        stop.set()
        try:
            lease.release()
        finally:
            local_lock.release()


if __name__ == "__main__":
    raise SystemExit(main())
