"""Validation and outcome classification for coding-agent execution reports."""

from __future__ import annotations

from datetime import datetime
from fnmatch import fnmatchcase
from pathlib import PurePosixPath
from typing import Any, Mapping

from dvbaros.domain.enums import ExecutionStatus
from dvbaros.domain.models import ExecutionReport, utc_now
from dvbaros.redaction import redact_sensitive_text


class ExecutionReportingError(ValueError):
    """Raised when agent output or a proposed change set is unsafe or invalid."""


_AGENT_STATUSES = frozenset({"completed", "partial", "blocked"})
_ALLOWED_AGENT_FIELDS = frozenset(
    {"status", "summary", "blockers", "tests_executed", "limitations"}
)
_FORBIDDEN_SUFFIXES = frozenset(
    {".db", ".sqlite", ".sqlite3", ".pem", ".key", ".p12", ".pfx"}
)
_FORBIDDEN_NAMES = frozenset({"id_rsa", "id_ed25519", "credentials.json"})


def validate_agent_result(value: object) -> dict[str, Any]:
    """Validate the small, non-authoritative result object written by OpenCode."""
    if not isinstance(value, Mapping):
        raise ExecutionReportingError("agent result must be a JSON object")
    if set(value) - _ALLOWED_AGENT_FIELDS:
        raise ExecutionReportingError("agent result contains unsupported fields")

    status = value.get("status")
    summary = value.get("summary")
    if status not in _AGENT_STATUSES:
        raise ExecutionReportingError("agent result has an unsupported status")
    if not isinstance(summary, str) or not summary.strip():
        raise ExecutionReportingError("agent result requires a non-empty summary")

    result: dict[str, Any] = {
        "status": status,
        "summary": redact_sensitive_text(summary.strip())[:2000],
    }
    for field in ("blockers", "tests_executed", "limitations"):
        items = value.get(field, [])
        if not isinstance(items, list) or any(
            not isinstance(item, str) or not item.strip() for item in items
        ):
            raise ExecutionReportingError(f"agent result field {field!r} must be a list of text")
        result[field] = [
            redact_sensitive_text(item.strip())[:1000] for item in items[:100]
        ]

    if status == "blocked" and not result["blockers"]:
        raise ExecutionReportingError("blocked agent result must identify a blocker")
    return result


def classify_execution(
    agent_result: Mapping[str, Any] | None,
    *,
    exit_code: int | None,
    timed_out: bool = False,
) -> ExecutionStatus:
    """Classify the agent process without trusting its completion claim alone."""
    if timed_out:
        return ExecutionStatus.INTERRUPTED
    if agent_result is None:
        return ExecutionStatus.FAILED
    claimed = agent_result.get("status")
    if claimed == "blocked":
        return ExecutionStatus.BLOCKED
    if claimed == "partial":
        return ExecutionStatus.PARTIAL
    if claimed == "completed" and exit_code == 0:
        return ExecutionStatus.COMPLETED
    return ExecutionStatus.FAILED


def validate_changed_paths(
    paths: list[str] | tuple[str, ...],
    *,
    allowed_paths: tuple[str, ...] | list[str],
    max_files: int,
) -> tuple[str, ...]:
    """Enforce task path scope and reject credentials, local DBs and key material."""
    if max_files < 1:
        raise ExecutionReportingError("max_files must be positive")
    if not allowed_paths:
        raise ExecutionReportingError("allowed_paths must not be empty")

    normalised: list[str] = []
    for raw_path in paths:
        if not isinstance(raw_path, str) or not raw_path:
            raise ExecutionReportingError("changed paths must be non-empty text")
        if "\\" in raw_path:
            raise ExecutionReportingError("changed path contains a non-portable separator")
        path = PurePosixPath(raw_path)
        if path.is_absolute() or ".." in path.parts:
            raise ExecutionReportingError("changed path escapes the repository")
        value = path.as_posix()
        if value in {".", ""}:
            raise ExecutionReportingError("changed path is not a file")
        name = path.name.lower()
        if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
            raise ExecutionReportingError("secret environment files cannot be published")
        if name in _FORBIDDEN_NAMES or path.suffix.lower() in _FORBIDDEN_SUFFIXES:
            raise ExecutionReportingError("credential or local database files cannot be published")
        if not any(fnmatchcase(value, pattern) for pattern in allowed_paths):
            raise ExecutionReportingError(f"changed path is outside the task scope: {value}")
        normalised.append(value)

    unique = tuple(dict.fromkeys(normalised))
    if len(unique) > max_files:
        raise ExecutionReportingError("changed file count exceeds the task limit")
    return unique


def build_execution_report(
    *,
    execution_id: str,
    task_id: str,
    status: ExecutionStatus,
    started_at: datetime,
    summary: str,
    agent_exit_code: int | None,
    base_commit: str,
    branch: str,
    opencode_session_id: str | None = None,
    opencode_event_count: int = 0,
    opencode_tool_call_count: int = 0,
    changed_files: tuple[str, ...] = (),
    tests_executed: tuple[str, ...] = (),
    blockers: tuple[str, ...] = (),
    failure_reason: str | None = None,
    github_run_id: str | None = None,
    github_run_attempt: int | None = None,
    checkpoint_id: str | None = None,
    checkpoint_reference: str | None = None,
    checkpoint_durable: bool = False,
    pull_request_url: str | None = None,
) -> ExecutionReport:
    """Create the validated final report for one runner execution."""
    return ExecutionReport(
        execution_id=execution_id,
        task_id=task_id,
        status=status,
        started_at=started_at,
        finished_at=utc_now(),
        summary=redact_sensitive_text(summary),
        agent_exit_code=agent_exit_code,
        opencode_session_id=opencode_session_id,
        opencode_event_count=opencode_event_count,
        opencode_tool_call_count=opencode_tool_call_count,
        base_commit=base_commit,
        branch=branch,
        changed_files=list(changed_files),
        tests_executed=list(tests_executed),
        blockers=list(blockers),
        failure_reason=redact_sensitive_text(failure_reason) if failure_reason else None,
        github_run_id=github_run_id,
        github_run_attempt=github_run_attempt,
        checkpoint_id=checkpoint_id,
        checkpoint_reference=checkpoint_reference,
        checkpoint_durable=checkpoint_durable,
        pull_request_url=pull_request_url,
    )
