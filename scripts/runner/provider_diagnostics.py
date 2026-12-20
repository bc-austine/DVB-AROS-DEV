#!/usr/bin/env python3
"""Collect secret-safe, non-network OpenCode provider diagnostics for a runner task."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_RETRY_AFTER_MS = re.compile(r"retryAfterMs\s*[\"'=:\s]+(\d+)", re.IGNORECASE)
_CREDENTIAL_MARKERS = ("API_KEY", "APIKEY", "AUTH", "ACCESS_TOKEN", "SECRET", "CREDENTIAL")


def extract_retry_after_ms(log_text: str) -> int | None:
    """Extract a provider-supplied retry delay without retaining raw error payloads."""
    match = _RETRY_AFTER_MS.search(log_text)
    return int(match.group(1)) if match else None


def classify_auth_output(output: str, return_code: int) -> str:
    """Classify auth-list output without recording account names or identities."""
    if return_code != 0:
        return "unavailable"
    if "no authenticated integrations" in output.lower():
        return "none-listed"
    if output.strip():
        return "one-or-more-integrations-listed-identities-withheld"
    return "empty-or-unrecognised"


def run_read_only(command: list[str]) -> tuple[int, str]:
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=10, check=False
        )
        return result.returncode, result.stdout or ""
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""


def collect(model: str, log_path: Path | None) -> dict[str, Any]:
    version_code, version_output = run_read_only(["opencode", "--version"])
    auth_code, auth_output = run_read_only(["opencode", "auth", "list"])

    retry_after_ms: int | None = None
    provider_rate_limited = False
    if log_path and log_path.is_file():
        # Read only the redacted OpenCode log produced by the runner.
        log_text = log_path.read_text(encoding="utf-8", errors="replace")
        lower_log = log_text.lower()
        provider_rate_limited = (
            "provider.free-limit" in lower_log
            or "free usage limit reached" in lower_log
            or "http 429" in lower_log
        )
        retry_after_ms = extract_retry_after_ms(log_text)

    now = datetime.now(timezone.utc)
    retry_not_before = (
        (now + timedelta(milliseconds=retry_after_ms)).isoformat()
        if retry_after_ms is not None
        else None
    )
    env_names = sorted(
        name
        for name in os.environ
        if any(marker in name.upper() for marker in _CREDENTIAL_MARKERS)
        and not name.upper().startswith(("GITHUB_", "ACTIONS_"))
    )
    return {
        "schema_version": 1,
        "collected_at": now.isoformat(),
        "inspection_mode": "read-only; no model request; no provider API request",
        "opencode_version": (
            version_output.strip().splitlines()[0][:80]
            if version_code == 0 and version_output.strip()
            else "unavailable"
        ),
        "model": model,
        "provider": model.split("/", 1)[0] if "/" in model else "unknown",
        "provider_account_identity": "not exposed by local read-only diagnostics",
        "authentication_integrations": classify_auth_output(auth_output, auth_code),
        "auth_identity_or_output": "withheld",
        "home_is_isolated": bool(
            os.environ.get("RUNNER_TEMP")
            and Path.home().resolve()
            == (Path(os.environ["RUNNER_TEMP"]) / "opencode-home").resolve()
        ),
        "provider_credentials_forwarded_to_agent": False,
        "credential_environment_variable_names_present": env_names,
        "provider_rate_limit_observed": provider_rate_limited,
        "retry_after_ms": retry_after_ms,
        "retry_not_before_utc_estimate": retry_not_before,
        "quota_bucket_or_network_identity": "unknown; provider-side telemetry unavailable",
        "limitations": [
            "No provider quota endpoint or account identity was queried.",
            "No public IP lookup or network probe was performed.",
            "Retry time is an estimate from the provider-supplied delay, not a guarantee.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--log", type=Path)
    args = parser.parse_args()
    report = collect(args.model, args.log)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(
        "Provider diagnostics written: "
        f"rate_limited={report['provider_rate_limit_observed']}, "
        f"retry_after_ms={report['retry_after_ms']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
