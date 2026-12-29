"""GitHub-ref-backed shared lock for local and Actions OpenCode execution.

Lock acquisition uses atomic ref creation or a non-force fast-forward from a released lock. Heartbeats and release are non-force updates, and recovery requires the exact owner and ref SHA. Expired locks are never stolen automatically.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote


REPOSITORY = "bc-austine/DVB-AROS-DEV"
LOCK_REF = "heads/aros-coordination/opencode-active"
LOCK_PATH = ".aros-coordination/lock.json"
LOCK_REF_API_PATH = f"git/ref/{quote(LOCK_REF, safe='')}"
ALLOWED_BASE_REFS = frozenset({"feat/phases-2-8-mvp-integration"})
_TASK_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class SharedLockError(RuntimeError):
    """Raised when shared execution ownership cannot be proven."""


class SharedLockBusy(SharedLockError):
    """Raised when another local or Actions execution already owns the lock."""


def _api_path(repo: str, suffix: str) -> str:
    return f"repos/{repo}/{suffix}"


def _gh(repo: str, method: str, endpoint: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    command = ["gh", "api", "--method", method, endpoint]
    request = None
    if payload is not None:
        command.extend(["--input", "-"])
        request = json.dumps(payload)
    try:
        result = subprocess.run(
            command,
            input=request,
            text=True,
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        raise SharedLockError("GitHub CLI is unavailable; shared lock cannot be verified.") from exc
    if result.returncode:
        message = (result.stderr or result.stdout or "GitHub API request failed").strip()
        raise SharedLockError(f"GitHub lock operation failed: {message[:500]}")
    try:
        value = json.loads(result.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise SharedLockError("GitHub lock API returned invalid JSON.") from exc
    if not isinstance(value, dict):
        raise SharedLockError("GitHub lock API returned an unexpected response.")
    return value


def _create_lock_commit(repo: str, parent_sha: str, record: dict[str, Any]) -> str:
    parent = _gh(repo, "GET", _api_path(repo, f"git/commits/{parent_sha}"))
    blob = _gh(
        repo,
        "POST",
        _api_path(repo, "git/blobs"),
        {
            "content": json.dumps(record, sort_keys=True, indent=2) + "\n",
            "encoding": "utf-8",
        },
    )
    tree = _gh(
        repo,
        "POST",
        _api_path(repo, "git/trees"),
        {
            "base_tree": parent["tree"]["sha"],
            "tree": [
                {
                    "path": LOCK_PATH,
                    "mode": "100644",
                    "type": "blob",
                    "sha": blob["sha"],
                }
            ],
        },
    )
    commit = _gh(
        repo,
        "POST",
        _api_path(repo, "git/commits"),
        {
            "message": f"aros: shared execution lock {record['owner_id']}",
            "tree": tree["sha"],
            "parents": [parent_sha],
        },
    )
    sha = commit.get("sha")
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise SharedLockError("GitHub did not return a valid lock commit SHA.")
    return sha


def _read_lock_record(repo: str, lock_sha: str) -> dict[str, Any]:
    commit = _gh(repo, "GET", _api_path(repo, f"git/commits/{lock_sha}"))
    tree = _gh(
        repo,
        "GET",
        _api_path(repo, f"git/trees/{commit['tree']['sha']}?recursive=1"),
    )
    entry = next(
        (item for item in tree.get("tree", []) if item.get("path") == LOCK_PATH),
        None,
    )
    if not entry:
        raise SharedLockError("Shared lock owner record is missing; manual recovery required.")
    blob = _gh(repo, "GET", _api_path(repo, f"git/blobs/{entry['sha']}"))
    try:
        raw = base64.b64decode(blob["content"], validate=False)
        record = json.loads(raw.decode("utf-8"))
    except (KeyError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SharedLockError("Shared lock owner record is corrupt; manual recovery required.") from exc
    if not isinstance(record, dict):
        raise SharedLockError("Shared lock owner record has an invalid structure.")
    return record


def _ref(repo: str) -> dict[str, Any] | None:
    try:
        return _gh(repo, "GET", _api_path(repo, LOCK_REF_API_PATH))
    except SharedLockError as exc:
        message = str(exc).lower()
        if "404" in message or "not found" in message:
            return None
        raise


@dataclass
class GlobalLease:
    """A single owner of the repository-wide OpenCode execution lock."""

    repo: str
    owner_id: str
    task_id: str
    base_branch: str
    lease_seconds: int = 90
    current_sha: str | None = None

    def __post_init__(self) -> None:
        if self.repo != REPOSITORY:
            raise SharedLockError("Shared OpenCode lock is restricted to the DEV repository.")
        if self.base_branch not in ALLOWED_BASE_REFS:
            raise SharedLockError("Base branch is not in the explicit DEV allowlist.")
        if not _TASK_ID.fullmatch(self.task_id):
            raise SharedLockError("Task ID is invalid.")
        if not self.owner_id or len(self.owner_id) > 128:
            raise SharedLockError("Lock owner ID is invalid.")
        if self.lease_seconds < 30:
            raise SharedLockError("Lock heartbeat interval must be at least 30 seconds.")

    def acquire(self) -> str:
        if self.current_sha:
            raise SharedLockError("This lease object already holds a lock.")
        base = _gh(
            self.repo,
            "GET",
            _api_path(self.repo, f"git/ref/heads/{quote(self.base_branch, safe='/')}"),
        )
        base_sha = base["object"]["sha"]
        now = datetime.now(timezone.utc).isoformat()
        record = {
            "schema_version": 1,
            "protocol": "dvbaros-shared-lock/1",
            "state": "active",
            "owner_id": self.owner_id,
            "task_id": self.task_id,
            "environment": "github-actions" if os.getenv("GITHUB_ACTIONS") == "true" else "local",
            "run_id": os.getenv("GITHUB_RUN_ID") or None,
            "started_at": now,
            "heartbeat_at": now,
            "lease_seconds": self.lease_seconds,
            "base_commit": base_sha,
            "base_branch": self.base_branch,
        }
        existing = _ref(self.repo)
        if existing:
            existing_sha = existing.get("object", {}).get("sha")
            if not isinstance(existing_sha, str):
                raise SharedLockError("Existing shared lock ref has no commit SHA.")
            previous = _read_lock_record(self.repo, existing_sha)
            if previous.get("state") != "released":
                raise SharedLockBusy("Another DEV OpenCode execution owns the shared lock.")
            lock_commit = _create_lock_commit(self.repo, existing_sha, record)
            try:
                _gh(
                    self.repo,
                    "PATCH",
                    _api_path(self.repo, f"git/refs/{quote(LOCK_REF, safe='')}"),
                    {"sha": lock_commit, "force": False},
                )
            except SharedLockError as exc:
                raise SharedLockBusy(
                    "Another execution won the released-lock acquisition race."
                ) from exc
        else:
            lock_commit = _create_lock_commit(self.repo, base_sha, record)
            try:
                _gh(
                    self.repo,
                    "POST",
                    _api_path(self.repo, "git/refs"),
                    {"ref": f"refs/{LOCK_REF}", "sha": lock_commit},
                )
            except SharedLockError as exc:
                message = str(exc).lower()
                if "already exists" in message or "http 422" in message or "http 409" in message:
                    raise SharedLockBusy(
                        "Another DEV OpenCode execution won the lock acquisition race."
                    ) from exc
                raise
        self.current_sha = lock_commit
        self.verify()
        return lock_commit

    def verify(self) -> None:
        if not self.current_sha:
            raise SharedLockError("Cannot verify a lock that this process does not own.")
        current = _ref(self.repo)
        if not current or current.get("object", {}).get("sha") != self.current_sha:
            raise SharedLockError("Shared lock ownership was lost; stop execution immediately.")
        record = _read_lock_record(self.repo, self.current_sha)
        if record.get("owner_id") != self.owner_id or record.get("state") != "active":
            raise SharedLockError("Shared lock owner/state mismatch; stop execution immediately.")
        confirmed = _ref(self.repo)
        if not confirmed or confirmed.get("object", {}).get("sha") != self.current_sha:
            raise SharedLockError("Shared lock changed during verification; stop execution immediately.")

    def heartbeat(self) -> str:
        self.verify()
        assert self.current_sha is not None
        record = _read_lock_record(self.repo, self.current_sha)
        record["heartbeat_at"] = datetime.now(timezone.utc).isoformat()
        new_sha = _create_lock_commit(self.repo, self.current_sha, record)
        try:
            _gh(
                self.repo,
                "PATCH",
                _api_path(self.repo, f"git/refs/{quote(LOCK_REF, safe='')}"),
                {"sha": new_sha, "force": False},
            )
        except SharedLockError as exc:
            raise SharedLockError(
                "Shared lock heartbeat could not be committed; ownership is uncertain."
            ) from exc
        self.current_sha = new_sha
        self.verify()
        return new_sha

    def release(self) -> None:
        if not self.current_sha:
            return
        current = _ref(self.repo)
        if not current or current.get("object", {}).get("sha") != self.current_sha:
            raise SharedLockError("Refusing to release a lock now owned by another execution.")
        record = _read_lock_record(self.repo, self.current_sha)
        if record.get("owner_id") != self.owner_id or record.get("state") != "active":
            raise SharedLockError("Refusing to release a lock with a different owner or state.")
        record["state"] = "released"
        record["released_at"] = datetime.now(timezone.utc).isoformat()
        released_sha = _create_lock_commit(self.repo, self.current_sha, record)
        try:
            _gh(
                self.repo,
                "PATCH",
                _api_path(self.repo, f"git/refs/{quote(LOCK_REF, safe='')}"),
                {"sha": released_sha, "force": False},
            )
        except SharedLockError as exc:
            raise SharedLockError(
                "Shared lock release lost its compare-and-swap race; ownership is uncertain."
            ) from exc
        current = _ref(self.repo)
        if not current or current.get("object", {}).get("sha") != released_sha:
            raise SharedLockError("Shared lock changed during release; manual inspection is required.")
        self.current_sha = None


class LocalProcessLock:
    """Cross-platform non-blocking OS lock for multiple local coordinator processes."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.handle = None

    def acquire(self) -> None:
        if self.handle is not None:
            raise SharedLockError("This process already holds its local runner lock.")
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if os.name != "nt":
            self.path.parent.chmod(0o700)
        handle = self.path.open("a+", encoding="utf-8")
        try:
            if os.name != "nt":
                self.path.chmod(0o600)
        except OSError as exc:
            handle.close()
            raise SharedLockError("Could not secure the local process lock file.") from exc
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                if self.path.stat().st_size == 0:
                    handle.write(" ")
                    handle.flush()
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (OSError, BlockingIOError) as exc:
            handle.close()
            raise SharedLockBusy("Another local AROS coordinator holds the process lock.") from exc
        self.handle = handle
        try:
            handle.seek(0)
            handle.truncate()
            handle.write(json.dumps({"pid": os.getpid(), "owner_id": str(uuid.uuid4())}))
            handle.flush()
        except Exception:
            self.release()
            raise

    def release(self) -> None:
        if self.handle is None:
            return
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


def recover_stale_lock(
    *,
    repo: str,
    expected_sha: str,
    confirmed_owner_id: str,
    owner_confirmed_dead: bool,
) -> str:
    """Mark a stale lock released using a compare-and-swap update; never delete its ref."""
    if repo != REPOSITORY:
        raise SharedLockError("Stale-lock recovery is restricted to the DEV repository.")
    if not owner_confirmed_dead:
        raise SharedLockError("Explicit owner-dead confirmation is required.")
    if not re.fullmatch(r"[0-9a-fA-F]{40}", expected_sha):
        raise SharedLockError("Expected lock SHA must be a full commit SHA.")
    current = _ref(repo)
    if not current or current.get("object", {}).get("sha") != expected_sha:
        raise SharedLockError("Lock SHA changed or lock is absent; refusing stale recovery.")
    record = _read_lock_record(repo, expected_sha)
    if record.get("owner_id") != confirmed_owner_id:
        raise SharedLockError("Confirmed owner ID does not match the lock record.")
    if record.get("state") == "released":
        raise SharedLockError("Lock is already marked released.")
    if record.get("environment") == "github-actions" and record.get("run_id"):
        run = _gh(repo, "GET", _api_path(repo, f"actions/runs/{record['run_id']}"))
        if run.get("status") in {"queued", "in_progress", "waiting", "requested"}:
            raise SharedLockError("Owning GitHub Actions run is active; refusing stale recovery.")
    record["state"] = "released"
    record["released_at"] = datetime.now(timezone.utc).isoformat()
    released_sha = _create_lock_commit(repo, expected_sha, record)
    try:
        _gh(
            repo,
            "PATCH",
            _api_path(repo, f"git/refs/{quote(LOCK_REF, safe='')}"),
            {"sha": released_sha, "force": False},
        )
    except SharedLockError as exc:
        raise SharedLockError(
            "Stale recovery lost its compare-and-swap race; inspect the current lock owner."
        ) from exc
    current = _ref(repo)
    if not current or current.get("object", {}).get("sha") != released_sha:
        raise SharedLockError("Lock changed during stale recovery; manual inspection is required.")
    return released_sha


def _write_outputs(values: dict[str, str]) -> None:
    output_path = os.getenv("GITHUB_OUTPUT")
    if output_path:
        with Path(output_path).open("a", encoding="utf-8") as stream:
            for key, value in values.items():
                stream.write(f"{key}={value}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    acquire = subparsers.add_parser("acquire")
    acquire.add_argument("--repo", default=REPOSITORY)
    acquire.add_argument("--task-id", required=True)
    acquire.add_argument("--base-branch", required=True)
    acquire.add_argument("--lease-seconds", type=int, default=90)

    verify = subparsers.add_parser("verify")
    verify.add_argument("--repo", default=REPOSITORY)
    verify.add_argument("--task-id", required=True)
    verify.add_argument("--base-branch", required=True)
    verify.add_argument("--owner-id", required=True)
    verify.add_argument("--lock-sha", required=True)

    release = subparsers.add_parser("release")
    release.add_argument("--repo", default=REPOSITORY)
    release.add_argument("--owner-id", required=True)
    release.add_argument("--task-id", required=True)
    release.add_argument("--base-branch", required=True)
    release.add_argument("--lock-sha", required=True)

    recover = subparsers.add_parser("recover")
    recover.add_argument("--repo", default=REPOSITORY)
    recover.add_argument("--lock-sha", required=True)
    recover.add_argument("--owner-id", required=True)
    recover.add_argument("--confirm-owner-dead", action="store_true")

    args = parser.parse_args()
    if args.command == "acquire":
        owner_id = str(uuid.uuid4())
        lease = GlobalLease(
            args.repo, owner_id, args.task_id, args.base_branch, args.lease_seconds
        )
        lock_sha = lease.acquire()
        values = {"lock_owner_id": owner_id, "lock_sha": lock_sha}
        _write_outputs(values)
        print(json.dumps(values, sort_keys=True))
        return 0
    if args.command == "verify":
        lease = GlobalLease(
            args.repo, args.owner_id, args.task_id, args.base_branch, current_sha=args.lock_sha
        )
        lease.verify()
        print("Shared DEV execution lock ownership verified.")
        return 0
    if args.command == "release":
        lease = GlobalLease(args.repo, args.owner_id, args.task_id, args.base_branch, current_sha=args.lock_sha)
        lease.release()
        print("Shared DEV execution lock released.")
        return 0
    recover_stale_lock(
        repo=args.repo,
        expected_sha=args.lock_sha,
        confirmed_owner_id=args.owner_id,
        owner_confirmed_dead=args.confirm_owner_dead,
    )
    print("Stale shared DEV execution lock marked released.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
