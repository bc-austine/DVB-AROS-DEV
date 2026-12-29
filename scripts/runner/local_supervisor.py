"""Independent local fallback reporter for an unexpectedly terminated coordinator."""

from __future__ import annotations

import argparse
import errno
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\\n",
        encoding="utf-8",
    )
    if os.name != "nt":
        temporary.chmod(0o600)
    temporary.replace(path)


def process_is_alive(pid: int) -> bool:
    """Return true unless the OS confirms that the coordinator PID is absent."""
    if pid < 1:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError as exc:
        if exc.errno == errno.ESRCH:
            return False
        return True
    return True


def handle_unexpected_exit(
    output_dir: Path,
    *,
    execution_id: str,
    task_id: str,
    coordinator_pid: int,
) -> bool:
    """Write independent crash evidence unless clean completion or durable publication exists."""
    completion = output_dir / "coordinator-complete.json"
    if completion.is_file():
        return False

    report_path = output_dir / "execution-report.json"
    durable_report = False
    if report_path.is_file():
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
            durable_report = isinstance(report, dict) and report.get("checkpoint_durable") is True
        except (OSError, json.JSONDecodeError):
            durable_report = False

    now = datetime.now(timezone.utc).isoformat()
    diagnostic = {
        "schema_version": 1,
        "execution_id": execution_id,
        "task_id": task_id,
        "coordinator_pid": coordinator_pid,
        "detected_at": now,
        "status": "coordinator_terminated",
        "durable_report_present": durable_report,
        "checkpoint_durable": durable_report,
        "note": (
            "Coordinator exited without its completion marker. A durable publisher report exists; "
            "inspect shared-lock release and local cleanup."
            if durable_report
            else "Coordinator exited before durable publication was confirmed. Local evidence only; "
            "reconcile before retrying."
        ),
    }
    _write_json(output_dir / "coordinator-crash-diagnostic.json", diagnostic)

    if durable_report:
        return True

    fallback_path = output_dir / "local-fallback.json"
    if not fallback_path.exists():
        _write_json(
            fallback_path,
            {
                "schema_version": 1,
                "execution_id": execution_id,
                "task_id": task_id,
                "status": "interrupted",
                "created_at": now,
                "base_commit": None,
                "summary": "Independent supervisor detected unexpected coordinator termination.",
                "failure_reason": "Coordinator process exited before durable publisher completion.",
                "checkpoint_durable": False,
                "recovery_note": "Local evidence only; inspect the run directory and reconcile before retrying.",
            },
        )
    return True


def supervise(
    output_dir: Path,
    *,
    execution_id: str,
    task_id: str,
    coordinator_pid: int,
    poll_seconds: float = 2.0,
    settle_seconds: float = 3.0,
) -> int:
    if poll_seconds <= 0 or settle_seconds < 0:
        raise ValueError("Supervisor polling and settle intervals are invalid.")
    resolved = output_dir.expanduser().resolve()
    while process_is_alive(coordinator_pid):
        if (resolved / "coordinator-complete.json").is_file():
            return 0
        time.sleep(poll_seconds)
    if settle_seconds:
        time.sleep(settle_seconds)
    handle_unexpected_exit(
        resolved,
        execution_id=execution_id,
        task_id=task_id,
        coordinator_pid=coordinator_pid,
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--execution-id", required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--coordinator-pid", required=True, type=int)
    parser.add_argument("--poll-seconds", type=float, default=2.0)
    parser.add_argument("--settle-seconds", type=float, default=3.0)
    args = parser.parse_args()
    return supervise(
        args.output_dir,
        execution_id=args.execution_id,
        task_id=args.task_id,
        coordinator_pid=args.coordinator_pid,
        poll_seconds=args.poll_seconds,
        settle_seconds=args.settle_seconds,
    )


if __name__ == "__main__":
    raise SystemExit(main())
