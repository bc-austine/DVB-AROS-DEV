#!/usr/bin/env python3
"""Explicit, audited recovery of a stale DEV OpenCode lock. Never auto-steals."""
from __future__ import annotations

import argparse
import json
import sys

from distributed_runtime import (
    CoordinationError, _api_path, _gh, _read_lock_record, _ref,
)
from urllib.parse import quote

REPOSITORY = "bc-austine/DVB-AROS-DEV"
LOCK_REF = "heads/aros-coordination/opencode-active"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-lock-sha", required=True)
    parser.add_argument("--confirm-owner-id", required=True)
    parser.add_argument("--confirm-owner-dead", action="store_true")
    args = parser.parse_args()
    if not args.confirm_owner_dead:
        raise SystemExit("Refusing recovery without --confirm-owner-dead.")
    current = _ref(REPOSITORY)
    if not current:
        print("No shared lock exists.")
        return 0
    current_sha = current["object"]["sha"]
    if current_sha != args.expected_lock_sha:
        raise SystemExit("Lock SHA changed; refusing to remove a different owner's lock.")
    record = _read_lock_record(REPOSITORY, current_sha)
    print(json.dumps({
        "owner_id": record.get("owner_id"),
        "task_id": record.get("task_id"),
        "environment": record.get("environment"),
        "run_id": record.get("run_id"),
        "heartbeat_at": record.get("heartbeat_at"),
        "base_commit": record.get("base_commit"),
    }, indent=2))
    if record.get("owner_id") != args.confirm_owner_id:
        raise SystemExit("Owner ID confirmation does not match; refusing recovery.")
    if record.get("environment") == "github-actions" and record.get("run_id"):
        run = _gh(REPOSITORY, "GET", _api_path(REPOSITORY, f"actions/runs/{record['run_id']}"))
        if run.get("status") in {"queued", "in_progress", "waiting", "requested"}:
            raise SystemExit("Owning GitHub Actions run is still active; refusing recovery.")
    endpoint = _api_path(REPOSITORY, f"git/refs/{quote(LOCK_REF, safe='')}")
    _gh(REPOSITORY, "DELETE", endpoint)
    print("Stale DEV execution lock removed. Record this recovery in the project log.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
