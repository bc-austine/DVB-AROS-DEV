#!/usr/bin/env python3
"""Run one bounded OpenCode task and emit a secret-safe evidence bundle."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dvbaros.domain.enums import ExecutionStatus
from dvbaros.services.execution_reporting import (
    ExecutionReportingError,
    build_execution_report,
    classify_execution,
    validate_agent_result,
    validate_changed_paths,
)
from dvbaros.redaction import redact_sensitive_text
try:
    from .free_model_failover import classify_failure, load_routes, next_route
except ImportError:  # direct script execution
    from free_model_failover import classify_failure, load_routes, next_route

FREE_MODELS = frozenset(
    {
        "opencode/big-pickle",
        "opencode/deepseek-v4.1-flash-free",
        "opencode/flint-v1.1-free",
        "opencode/hy4-flash-free",
        "opencode/iceman-free",
        "opencode/mimo-v2.6-flash-free",
        "opencode/muse-ember-1.1-free",
        "opencode/nemotron-3.5-lightning-free",
        "opencode/nemotron-3.5-super-vl-free",
        "opencode/subq-savant-1.4-free",
    }
)
SECRET_PATTERNS = (
    re.compile(rb"gh[pousr]_[A-Za-z0-9_]{20,}"),
    re.compile(rb"AKIA[0-9A-Z]{16}"),
    re.compile(rb"sk-[A-Za-z0-9_-]{20,}"),
    re.compile(rb"AIza[0-9A-Za-z_-]{30,}"),
    re.compile(rb"xox[baprs]-[A-Za-z0-9-]{20,}"),
    re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH |PRIVATE )?KEY-----"),
    re.compile(
        rb"(?i)(api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*['\"][^'\"]{8,}['\"]"
    ),
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--execution-id", required=True)
    parser.add_argument("--instruction-file", required=True, type=Path)
    parser.add_argument("--base-commit", required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--allowed-path", action="append", default=[])
    parser.add_argument("--max-files", type=int, default=10)
    parser.add_argument("--model", default="opencode/big-pickle")
    parser.add_argument("--timeout-seconds", type=int, default=1800)
    parser.add_argument("--output-dir", required=True, type=Path)
    return parser.parse_args()


def safe_environment() -> dict[str, str]:
    """Do not pass GitHub tokens, credentials or runner control variables to OpenCode."""
    blocked_markers = (
        "TOKEN",
        "SECRET",
        "PASSWORD",
        "PASSWD",
        "API_KEY",
        "APIKEY",
        "CREDENTIAL",
        "PRIVATE_KEY",
        "AUTH",
        "COOKIE",
        "GITHUB_",
        "ACTIONS_",
        "RUNNER_",
    )
    approved_provider_keys = {"GROQ_API_KEY"}
    return {
        key: value
        for key, value in os.environ.items()
        if key in approved_provider_keys
        or not any(marker in key.upper() for marker in blocked_markers)
    } | {"CI": "1", "NO_COLOR": "1"}


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def run_agent(
    *,
    prompt: str,
    model: str,
    timeout_seconds: int,
    workspace: Path,
    output_dir: Path,
) -> tuple[int, bool, str, str]:
    command = [
        "opencode",
        "run",
        "--standalone",
        "--archived",
        "--model",
        model,
        "--format",
        "json",
        prompt,
    ]
    timed_out = False
    try:
        completed = subprocess.run(
            command,
            cwd=workspace,
            env=safe_environment(),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        stdout = completed.stdout or ""
        stderr = completed.stderr or ""
        exit_code = completed.returncode
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", errors="replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", errors="replace")
        exit_code = 124

    combined = redact_sensitive_text(stdout + ("\n" + stderr if stderr else ""))
    if contains_secret_pattern(combined.encode("utf-8", errors="replace")):
        combined = "[REDACTED: execution output matched a credential pattern]"
        stdout = combined
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "opencode.log").write_text(combined, encoding="utf-8")
    # The JSONL event stream is also redacted before it becomes an artefact.
    (output_dir / "opencode-events.jsonl").write_text(
        "\n".join(redact_sensitive_text(line) for line in stdout.splitlines()) + "\n",
        encoding="utf-8",
    )
    return exit_code, timed_out, combined, stdout


def event_metrics(stdout: str) -> tuple[str | None, int, int]:
    session_id: str | None = None
    event_count = 0
    tool_call_count = 0
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        event_count += 1
        candidate = event.get("sessionID") or event.get("sessionId")
        if isinstance(candidate, str):
            session_id = candidate
        if event.get("type") == "tool_use":
            tool_call_count += 1
    return session_id, event_count, tool_call_count


def quota_blocker(output: str) -> str | None:
    lower = output.lower()
    if "provider.free-limit" in lower or "free usage limit reached" in lower:
        return "OpenCode free-model usage limit reached; no paid fallback was attempted."
    if "model unavailable" in lower:
        return "The selected free OpenCode model is unavailable."
    return None


def changed_paths(workspace: Path) -> list[str]:
    tracked = subprocess.run(
        ["git", "diff", "--name-only", "HEAD"],
        cwd=workspace,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    untracked = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard"],
        cwd=workspace,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    return sorted(set(tracked + untracked))


def make_patch(workspace: Path, paths: tuple[str, ...]) -> bytes:
    untracked = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard", "-z"],
        cwd=workspace,
        check=True,
        capture_output=True,
    ).stdout.decode("utf-8", errors="strict").split("\0")
    untracked = [path for path in untracked if path and path in paths]
    if untracked:
        subprocess.run(
            ["git", "add", "-N", "--", *untracked],
            cwd=workspace,
            check=True,
            capture_output=True,
        )
    return subprocess.run(
        ["git", "diff", "--binary", "HEAD"],
        cwd=workspace,
        check=True,
        capture_output=True,
    ).stdout


def contains_secret_pattern(patch: bytes) -> bool:
    return any(pattern.search(patch) for pattern in SECRET_PATTERNS)


def write_step_outputs(*, status: str, execution_id: str, summary: str) -> None:
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with Path(output_path).open("a", encoding="utf-8") as stream:
            stream.write(f"status={status}\n")
            stream.write(f"execution_id={execution_id}\n")
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with Path(summary_path).open("a", encoding="utf-8") as stream:
            stream.write(f"## OpenCode execution: {status}\n\n")
            stream.write(f"- Execution ID: `{execution_id}`\n")
            stream.write(f"- Task ID: `{os.environ.get('AROS_TASK_ID', 'not supplied')}`\n\n")
            stream.write(redact_sensitive_text(summary) + "\n")


def main() -> int:
    args = parse_args()
    workspace = Path.cwd().resolve()
    output_dir = args.output_dir.resolve()
    try:
        uuid.UUID(args.execution_id)
    except ValueError as exc:
        raise SystemExit("Invalid execution ID.") from exc
    execution_id = args.execution_id
    started_at = datetime.now(timezone.utc)
    result_path = workspace / ".aros-runner" / "agent-result.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.unlink(missing_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    write_json(
        output_dir / "execution-start.json",
        {
            "execution_id": execution_id,
            "task_id": args.task_id,
            "started_at": started_at.isoformat(),
            "base_commit": args.base_commit,
            "branch": args.branch,
            "model": args.model,
            "github_run_id": os.environ.get("GITHUB_RUN_ID"),
            "github_run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
        },
    )

    routes = load_routes()
    route_by_model = {route.model: route for route in routes if route.enabled and route.verified_free}
    if args.model not in route_by_model:
        raise SystemExit("Selected model is not enabled and verified free in the provider registry.")
    if args.timeout_seconds < 60 or args.max_files < 1 or not args.allowed_path:
        raise SystemExit("Invalid task limits or empty allowed-path scope.")

    instruction = args.instruction_file.read_text(encoding="utf-8").strip()
    if not instruction:
        raise SystemExit("Task instruction file is empty.")
    allowed = "\n".join(f"- {path}" for path in args.allowed_path)
    prompt = f"""You are implementing one authorised DVB-AROS DEV task.

Task ID: {args.task_id}
Allowed paths:
{allowed}
Maximum changed files: {args.max_files}

Task instruction:
{instruction}

Mandatory boundaries:
- Work only inside the checked-out repository and only within the allowed paths.
- Do not read environment files, credentials, tokens or files under .git.
- Do not install dependencies or access the network.
- Do not stage, commit, push, create branches, create PRs, approve, merge, release, deploy or promote to PROD.
- Do not claim tests passed unless you ran them and observed the result.
- Preserve any partial work and report blockers honestly.
- Before finishing, create .aros-runner/agent-result.json using the file-write tool.
  It must be a JSON object with only these fields:
  status (completed, partial, or blocked), summary, blockers (array of strings),
  tests_executed (array of strings), limitations (array of strings).
- Use status completed only when implementation is finished and required task checks pass.
"""

    # Switch only on safe, classified failures before any tool has run.
    current_route = route_by_model[args.model]
    attempted = {args.model}
    model_attempts: list[dict[str, Any]] = []
    provider_retries: dict[str, int] = {}
    blocked_quota_scopes: set[str] = set()
    deadline = time.monotonic() + args.timeout_seconds
    while True:
        remaining = int(deadline - time.monotonic())
        if remaining < 1:
            exit_code, timed_out, output, stdout = 124, True, "Overall model fallback time budget exhausted.", ""
            break
        result_path.unlink(missing_ok=True)
        exit_code, timed_out, output, stdout = run_agent(
            prompt=prompt,
            model=current_route.model,
            timeout_seconds=remaining,
            workspace=workspace,
            output_dir=output_dir,
        )
        session_id_attempt, event_count_attempt, tool_calls_attempt = event_metrics(stdout)
        failure_kind = classify_failure(output)
        model_attempts.append({
            "provider": current_route.provider,
            "model": current_route.model,
            "quota_scope": current_route.quota_scope,
            "failure_classification": failure_kind if exit_code != 0 else None,
            "exit_code": exit_code,
            "timed_out": timed_out,
            "session_id": session_id_attempt,
            "tool_calls": tool_calls_attempt,
        })
        if exit_code == 0 or timed_out or tool_calls_attempt > 0:
            break
        if failure_kind == "provider_outage" and provider_retries.get(current_route.provider, 0) < 1:
            retry_number = provider_retries.get(current_route.provider, 0) + 1
            provider_retries[current_route.provider] = retry_number
            backoff_seconds = min(2 ** retry_number, 8)
            time.sleep(min(backoff_seconds, max(0, int(deadline - time.monotonic()))))
            continue
        if failure_kind in {"provider_quota", "ambiguous_quota", "provider_outage"}:
            blocked_quota_scopes.add(current_route.quota_scope)
        next_model = next_route(
            routes, current_route, failure_kind, attempted, blocked_quota_scopes
        )
        if next_model is None:
            break
        current_route = next_model
        attempted.add(current_route.model)
    write_json(output_dir / "model-failover.json", {"attempts": model_attempts})

    agent_result: dict[str, Any] | None = None
    result_error: str | None = None
    if result_path.is_file():
        try:
            agent_result = validate_agent_result(
                json.loads(result_path.read_text(encoding="utf-8"))
            )
            if contains_secret_pattern(json.dumps(agent_result).encode("utf-8")):
                agent_result = None
                result_error = "Agent result contained credential-like material and was withheld."
        except (OSError, json.JSONDecodeError, ExecutionReportingError) as exc:
            result_error = f"Agent result was invalid: {redact_sensitive_text(exc)}"
    else:
        result_error = "OpenCode did not produce the required agent result file."

    quota_reason = quota_blocker(output)
    if exit_code != 0 and not timed_out and classify_failure(output) in {"provider_quota", "ambiguous_quota"}:
        quota_reason = (
            "All enabled independent free-provider routes were exhausted or unavailable; "
            "execution is blocked until a verified independent free route is available or quota resets."
        )
    if quota_reason:
        agent_result = {
            "status": "blocked",
            "summary": quota_reason,
            "blockers": [quota_reason],
            "tests_executed": [],
            "limitations": [],
        }
        result_error = None

    status = classify_execution(
        agent_result,
        exit_code=exit_code,
        timed_out=timed_out,
    )
    failure_reason = (
        "OpenCode execution timed out." if timed_out else result_error
    )
    if quota_reason:
        failure_reason = None

    raw_paths = changed_paths(workspace)
    safe_paths: tuple[str, ...] = ()
    patch = b""
    path_error: str | None = None
    try:
        safe_paths = validate_changed_paths(
            raw_paths,
            allowed_paths=tuple(args.allowed_path),
            max_files=args.max_files,
        )
        if safe_paths:
            patch = make_patch(workspace, safe_paths)
            if contains_secret_pattern(patch):
                raise ExecutionReportingError(
                    "Change patch appears to contain credential-like material."
                )
        elif status is ExecutionStatus.COMPLETED:
            raise ExecutionReportingError(
                "Completed coding task produced no repository changes."
            )
    except (ExecutionReportingError, subprocess.CalledProcessError) as exc:
        path_error = redact_sensitive_text(exc)
        status = ExecutionStatus.FAILED
        failure_reason = path_error
        patch = b""

    if patch:
        (output_dir / "changes.patch").write_bytes(patch)
    patch_digest = hashlib.sha256(patch).hexdigest() if patch else None
    diff_stat = subprocess.run(
        ["git", "diff", "--stat", "HEAD"],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    (output_dir / "change-summary.txt").write_text(
        "Changed files:\n"
        + ("\n".join(f"- {path}" for path in safe_paths) or "- None")
        + "\n\nDiff statistics:\n"
        + (diff_stat or "No diff statistics available.\n"),
        encoding="utf-8",
    )

    session_id, event_count, tool_call_count = event_metrics(stdout)
    blockers = tuple(agent_result.get("blockers", [])) if agent_result else ()
    tests = tuple(agent_result.get("tests_executed", [])) if agent_result else ()
    summary = (
        agent_result.get("summary", "Execution did not produce a valid agent summary.")
        if agent_result
        else "Execution did not produce a valid agent summary."
    )
    if quota_reason:
        blockers = (quota_reason,)
        summary = quota_reason
    if path_error:
        blockers = (*blockers, path_error)

    report = build_execution_report(
        execution_id=execution_id,
        task_id=args.task_id,
        status=status,
        started_at=started_at,
        summary=summary,
        agent_exit_code=exit_code,
        base_commit=args.base_commit,
        branch=args.branch,
        opencode_session_id=session_id,
        opencode_event_count=event_count,
        opencode_tool_call_count=tool_call_count,
        changed_files=safe_paths,
        tests_executed=tests,
        blockers=blockers,
        failure_reason=failure_reason,
        github_run_id=os.environ.get("GITHUB_RUN_ID"),
        github_run_attempt=int(os.environ["GITHUB_RUN_ATTEMPT"])
        if os.environ.get("GITHUB_RUN_ATTEMPT", "").isdigit()
        else None,
        checkpoint_id=execution_id,
        checkpoint_reference="runner-artifact:checkpoint.json",
        checkpoint_durable=False,
    )
    write_json(output_dir / "execution-report.json", report.model_dump(mode="json"))
    write_json(
        output_dir / "checkpoint.json",
        {
            "schema_version": 1,
            "execution_id": execution_id,
            "task_id": args.task_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "base_commit": args.base_commit,
            "branch": args.branch,
            "status": status.value,
            "changed_files": list(safe_paths),
            "patch_sha256": patch_digest,
            "patch_available": bool(patch),
            "checkpoint_durable": False,
            "agent_result": agent_result,
            "opencode_session_id": session_id,
            "opencode_event_count": event_count,
            "opencode_tool_call_count": tool_call_count,
            "failure_reason": failure_reason,
        },
    )
    write_json(
        output_dir / "agent-result.json",
        agent_result or {"status": "missing_or_invalid", "reason": result_error},
    )
    write_step_outputs(
        status=status.value,
        execution_id=execution_id,
        summary=summary,
    )

    return 0 if status is ExecutionStatus.COMPLETED else 1


if __name__ == "__main__":
    raise SystemExit(main())
