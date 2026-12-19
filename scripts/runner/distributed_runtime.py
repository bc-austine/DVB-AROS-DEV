#!/usr/bin/env python3
"""Cross-platform process guard and GitHub-backed single-execution lease.

Requires GitHub CLI (gh) authenticated to the DEV repository. The OpenCode child
is launched with a sanitised environment; this module's gh credentials never
enter the child environment.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

LOCK_REF = "heads/aros-coordination/opencode-active"
LOCK_PATH = ".aros-coordination/lock.json"
LOCK_REF_API_PATH = f"git/ref/{quote(LOCK_REF, safe='')}"


class CoordinationError(RuntimeError):
    pass


class LockBusyError(CoordinationError):
    pass


def _gh(repo: str, method: str, endpoint: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    cmd = ["gh", "api", "--method", method, endpoint]
    if payload is not None:
        cmd += ["--input", "-"]
    result = subprocess.run(
        cmd, input=json.dumps(payload) if payload is not None else None,
        text=True, capture_output=True, check=False,
    )
    if result.returncode:
        raise CoordinationError((result.stderr or result.stdout or "GitHub API request failed").strip())
    try:
        return json.loads(result.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise CoordinationError("GitHub API returned invalid JSON") from exc


def _api_path(repo: str, suffix: str) -> str:
    return f"repos/{repo}/{suffix}"


def _create_lock_commit(repo: str, parent_sha: str, record: dict[str, Any]) -> str:
    """Create a commit containing the lock record using GitHub's Git database API."""
    commit = _gh(repo, "GET", _api_path(repo, f"git/commits/{parent_sha}"))
    base_tree = commit["tree"]["sha"]
    blob = _gh(repo, "POST", _api_path(repo, "git/blobs"), {
        "content": json.dumps(record, sort_keys=True, indent=2) + "\n",
        "encoding": "utf-8",
    })
    tree = _gh(repo, "POST", _api_path(repo, "git/trees"), {
        "base_tree": base_tree,
        "tree": [{"path": LOCK_PATH, "mode": "100644", "type": "blob", "sha": blob["sha"]}],
    })
    new_commit = _gh(repo, "POST", _api_path(repo, "git/commits"), {
        "message": f"aros: execution lock {record['owner_id']}",
        "tree": tree["sha"],
        "parents": [parent_sha],
    })
    return new_commit["sha"]


def _read_lock_record(repo: str, lock_sha: str) -> dict[str, Any]:
    commit = _gh(repo, "GET", _api_path(repo, f"git/commits/{lock_sha}"))
    tree_sha = commit["tree"]["sha"]
    tree = _gh(repo, "GET", _api_path(repo, f"git/trees/{tree_sha}?recursive=1"))
    entry = next((x for x in tree.get("tree", []) if x.get("path") == LOCK_PATH), None)
    if not entry:
        raise CoordinationError("Lock ref exists but its owner record is missing; manual recovery required.")
    blob = _gh(repo, "GET", _api_path(repo, f"git/blobs/{entry['sha']}"))
    import base64
    try:
        raw = base64.b64decode(blob["content"])
        return json.loads(raw.decode("utf-8"))
    except (KeyError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CoordinationError("Lock owner record is corrupt; manual recovery required.") from exc


def _ref(repo: str) -> dict[str, Any] | None:
    try:
        return _gh(repo, "GET", _api_path(repo, LOCK_REF_API_PATH))
    except CoordinationError as exc:
        if "404" in str(exc) or "Not Found" in str(exc):
            return None
        raise


@dataclass
class GlobalLease:
    repo: str
    owner_id: str
    task_id: str
    base_branch: str
    lease_seconds: int = 90
    current_sha: str | None = None

    def acquire(self) -> None:
        base = _gh(self.repo, "GET", _api_path(self.repo, f"git/ref/heads/{self.base_branch}"))
        base_sha = base["object"]["sha"]
        now = datetime.now(timezone.utc)
        record = {
            "schema_version": 1, "owner_id": self.owner_id, "task_id": self.task_id,
            "environment": "local" if not os.getenv("GITHUB_ACTIONS") else "github-actions",
            "machine": "local-runner", "started_at": now.isoformat(),
            "heartbeat_at": now.isoformat(), "lease_seconds": self.lease_seconds,
            "base_commit": base_sha, "base_branch": self.base_branch,
            "protocol": "dvbaros-opencode-lock/1",
        }
        lock_commit = _create_lock_commit(self.repo, base_sha, record)
        try:
            _gh(self.repo, "POST", _api_path(self.repo, "git/refs"), {
                "ref": f"refs/{LOCK_REF}", "sha": lock_commit,
            })
        except CoordinationError as exc:
            message = str(exc).lower()
            if "already exists" in message or "http 422" in message or "http 409" in message:
                raise LockBusyError(
                    "Another managed OpenCode execution owns the shared DEV lock."
                ) from exc
            raise
        self.current_sha = lock_commit

    def heartbeat(self) -> None:
        if not self.current_sha:
            raise CoordinationError("Cannot heartbeat a lock that is not owned.")
        ref = _ref(self.repo)
        if not ref or ref["object"]["sha"] != self.current_sha:
            raise CoordinationError("Shared lock ownership was lost; stop OpenCode immediately.")
        old = _read_lock_record(self.repo, self.current_sha)
        if old.get("owner_id") != self.owner_id:
            raise CoordinationError("Shared lock owner mismatch; stop immediately.")
        old["heartbeat_at"] = datetime.now(timezone.utc).isoformat()
        new_sha = _create_lock_commit(self.repo, self.current_sha, old)
        # Non-force update: only a descendant of the current lock commit can win.
        _gh(self.repo, "PATCH", _api_path(self.repo, f"git/refs/{quote(LOCK_REF, safe='')}"), {
            "sha": new_sha, "force": False,
        })
        self.current_sha = new_sha

    def verify(self) -> None:
        ref = _ref(self.repo)
        if not ref or ref["object"]["sha"] != self.current_sha:
            raise CoordinationError("Shared lock ownership lost; execution is no longer authorised.")

    def release(self) -> None:
        if not self.current_sha:
            return
        ref = _ref(self.repo)
        if not ref:
            self.current_sha = None
            return
        if ref["object"]["sha"] != self.current_sha:
            raise CoordinationError("Refusing to release a shared lock now owned by another execution.")
        # Deletion is attempted only after an exact owner-SHA check. Automatic stale
        # takeover is intentionally not supported; stale recovery is an operator action.
        _gh(self.repo, "DELETE", _api_path(self.repo, f"git/refs/{quote(LOCK_REF, safe='')}"))
        self.current_sha = None


class LocalProcessLock:
    """Cross-platform advisory lock; the OS releases ownership after process death."""
    def __init__(self, path: Path):
        self.path = path
        self.handle = None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open("a+", encoding="utf-8")
        try:
            if os.name == "nt":
                import msvcrt
                self.handle.seek(0)
                if self.path.stat().st_size == 0:
                    self.handle.write(" ")
                    self.handle.flush()
                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (OSError, BlockingIOError) as exc:
            self.handle.close()
            self.handle = None
            raise LockBusyError(f"Another AROS local runner holds {self.path}.") from exc
        self.handle.seek(0)
        self.handle.truncate()
        self.handle.write(json.dumps({"pid": os.getpid(), "owner": str(uuid.uuid4())}))
        self.handle.flush()

    def release(self) -> None:
        if self.handle:
            try:
                if os.name == "nt":
                    import msvcrt
                    self.handle.seek(0)
                    msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
            finally:
                self.handle.close()
                self.handle = None


def detect_opencode_processes() -> list[str]:
    """Find native or Node-launched OpenCode processes without exposing command lines."""
    system = platform.system().lower()
    if system == "windows":
        current_pid = os.getpid()
        script = (
            "$exclude=@(" + str(current_pid) + ",$PID); "
            "$p=Get-CimInstance Win32_Process | Where-Object { "
            "$_.ProcessId -notin $exclude -and "
            "(($_.Name -match '(?i)opencode') -or "
            "($_.CommandLine -match '(?i)([\\\\/])opencode(\\.exe|\\.js|\\.mjs)?(\\s|$)|@opencode/cli')) "
            "} | Select-Object ProcessId,Name; "
            "if ($p) { $p | ConvertTo-Json -Compress }"
        )
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            text=True, capture_output=True, check=False,
        )
        if result.returncode:
            raise CoordinationError("Could not reliably inspect local processes; refusing to launch.")
        if not result.stdout.strip():
            return []
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise CoordinationError("Windows process scan returned invalid data; refusing to launch.") from exc
        rows = payload if isinstance(payload, list) else [payload]
        return sorted(
            str(row["ProcessId"])
            for row in rows
            if "ProcessId" in row and str(row["ProcessId"]) != str(current_pid)
        )

    result = subprocess.run(
        ["ps", "-eo", "pid=,comm=,args="], text=True, capture_output=True, check=False,
    )
    if result.returncode:
        raise CoordinationError("Could not reliably inspect local processes; refusing to launch.")
    found: list[str] = []
    matcher = re.compile(r"(?i)(?:^|[\\/])opencode(?:\.exe|\.js|\.mjs)?(?:\s|$)|@opencode/cli")
    for line in result.stdout.splitlines():
        parts = line.strip().split(maxsplit=2)
        if len(parts) < 2 or parts[0] == str(os.getpid()):
            continue
        executable = Path(parts[1]).name.lower()
        command_line = parts[2] if len(parts) == 3 else ""
        if executable in {"opencode", "opencode.exe"} or matcher.search(command_line):
            found.append(parts[0])
    return sorted(set(found))


def wait_heartbeat(lease: GlobalLease, stop: Any, interval: int = 25) -> None:
    while not stop.wait(interval):
        lease.heartbeat()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--base-branch", default="main")
    parser.add_argument("--lock-dir", type=Path, default=Path.home() / ".dvbaros" / "locks")
    args = parser.parse_args()
    existing = detect_opencode_processes()
    if existing:
        raise SystemExit("OpenCode is already running locally (PID(s): " + ", ".join(existing) + "). Close it before AROS sync.")
    local = LocalProcessLock(args.lock_dir / "opencode.lock")
    local.acquire()
    lease = GlobalLease(args.repo, str(uuid.uuid4()), args.task_id, args.base_branch)
    try:
        lease.acquire()
        print(json.dumps({"owner_id": lease.owner_id, "lock_sha": lease.current_sha}))
        return 0
    finally:
        # This CLI is a preflight helper. Long-running launcher should own/release
        # the lease around sync, context restore and child process supervision.
        lease.release()
        local.release()


if __name__ == "__main__":
    raise SystemExit(main())
