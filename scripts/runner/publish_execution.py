#!/usr/bin/env python3
"""Publish a validated runner patch or preserve a non-success checkpoint."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dvbaros.domain.enums import ExecutionStatus
from dvbaros.domain.models import ExecutionReport
from dvbaros.persistence.database import Database
from dvbaros.services.checkpoint_snapshot import CheckpointSnapshotService
from dvbaros.services.execution_reporting import ExecutionReportingError, validate_changed_paths


ALLOWED_BASE_REFS = frozenset({
    "main",
    "feat/phases-2-8-mvp-integration",
    "infra/opencode-github-actions-runner-pr",
})


def validate_base_ref(base_ref: str) -> None:
    if base_ref not in ALLOWED_BASE_REFS:
        raise ValueError("The requested publisher base branch is not authorised.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-dir", required=True, type=Path)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--execution-id", required=True)
    parser.add_argument("--status", default="")
    parser.add_argument("--agent-job-result", required=True, choices=["success", "failure", "cancelled", "skipped"])
    parser.add_argument("--base-ref", required=True)
    parser.add_argument("--allowed-path", action="append", default=[])
    parser.add_argument("--max-files", type=int, default=10)
    return parser.parse_args()


def run(command: list[str], *, capture: bool = True) -> str:
    result = subprocess.run(
        command,
        check=True,
        capture_output=capture,
        text=True,
        env=os.environ.copy(),
    )
    return result.stdout.strip() if capture else ""


def safe_task_slug(task_id: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "-", task_id).strip("-._")
    if not value:
        raise ValueError("task ID cannot form a safe branch name")
    return value[:48]


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def write_publisher_outputs(
    *,
    branch: str,
    pr_url: str,
    checkpoint_path: str,
    crce_bundle_path: str,
) -> None:
    """Write all publisher outputs atomically within the open GITHUB_OUTPUT stream."""
    output_path = os.environ.get("GITHUB_OUTPUT")
    if not output_path:
        return
    with Path(output_path).open("a", encoding="utf-8") as stream:
        stream.write(f"published_branch={branch}\n")
        stream.write(f"pr_url={pr_url}\n")
        stream.write(f"checkpoint_path={checkpoint_path}\n")
        stream.write(f"crce_bundle_path={crce_bundle_path}\n")


def pull_request_number(pr_url: str) -> str:
    """Extract the numeric PR identifier from a canonical GitHub PR URL."""
    match = re.search(r"/pull/(\d+)$", pr_url)
    if not match:
        raise ValueError("GitHub CLI did not return a valid pull request URL.")
    return match.group(1)


def changed_paths_from_patch(patch_path: Path) -> tuple[str, ...]:
    output = run(["git", "apply", "--numstat", str(patch_path)])
    paths: list[str] = []
    for line in output.splitlines():
        parts = line.split("\t", 2)
        if len(parts) == 3:
            paths.append(parts[2])
    return tuple(paths)


def execution_environment_label(report: ExecutionReport) -> str:
    """Describe the execution host without assuming every run is on Actions."""
    return (
        "ephemeral GitHub Actions runner"
        if report.github_run_id
        else "authorised local workstation"
    )


def execution_run_reference(report: ExecutionReport, repository: str) -> str:
    """Return a real Actions URL only when the report contains a run ID."""
    if report.github_run_id:
        return f"https://github.com/{repository}/actions/runs/{report.github_run_id}"
    return "Authorised local workstation execution; no GitHub Actions run URL."


def build_pr_completion_report(
    *,
    report: ExecutionReport,
    task_id: str,
    base_ref: str,
    allowed_paths: list[str],
    branch: str,
    run_url: str,
    checkpoint_path: str,
    crce_bundle_path: str,
) -> str:
    files = "\n".join(f"- `{path}`" for path in report.changed_files) or "- No repository files changed."
    tests = (
        "\n".join(f"- `{command}` (agent-reported; independently re-run by CI)" for command in report.tests_executed)
        or "- No test commands were reported by the agent; independent PR CI is required."
    )
    blockers = "\n".join(f"- {item}" for item in report.blockers) or "- No agent-reported blockers."
    execution_environment = execution_environment_label(report)
    return f"""# PR Completion Report

## Executive Summary

{report.summary}

Task `{task_id}` was implemented by OpenCode on an {execution_environment} and submitted as a pull request for independent review.

## Objectives and Scope

The task was executed against base branch `{base_ref}`. The authorised path scope was: {", ".join(f"`{path}`" for path in allowed_paths)}.

## Requirements Addressed

The execution report records task `{task_id}`, execution `{report.execution_id}`, a successful agent process exit, and the files changed within the authorised task scope.

## Implementation Details

The implementation was produced on branch `{branch}`. OpenCode ran with the repository's deny-by-default permission configuration and did not receive GitHub write credentials.

## Files Changed

The validated patch changed the following repository files:

{files}

## Architecture and Design Decisions

The agent ran on an {execution_environment}. A separate trusted publisher process applied the validated patch, saved the checkpoint and created this PR for independent review. The publisher did not execute code supplied by the agent.

## Tests Executed

{tests}

## Test Results

The OpenCode process exited with code {report.agent_exit_code}. Agent-reported test commands are not treated as independent proof. The PR CI test matrix and required checks must pass before approval.

## Static Analysis and Quality Checks

PR CI compiles the Python source and runs the deterministic test suite on Python 3.11, 3.12 and 3.13. Reviewers should inspect the actual check results on this pull request.

## Security and Secrets Checks

The agent job had read-only repository permissions. Provider credentials and GitHub control tokens were not passed to the OpenCode process. The publisher validates changed paths and rejects credential-like material, environment files, private keys and local database files.

## CI/CD Evidence

Execution run: {run_url}

Checkpoint: `{checkpoint_path}`\n\nCRCE checkpoint bundle: `{crce_bundle_path}`

## Known Limitations

Free model availability and quota are not guaranteed. The workflow stops when free inference is unavailable and has no paid fallback. Runner files are ephemeral; the committed checkpoint and GitHub run artefacts provide the recovery trail.

## Outstanding Issues and Blockers

{blockers}

Independent CI, technical review and Project Director approval remain outstanding.

## Deviations from the Approved Task

No deviations were reported by the agent. Reviewers should compare the actual diff with the task specification and acceptance criteria.

## Handover and Recommended Next Steps

Review the complete diff, execution report, checkpoint, CI checks and test evidence. Request revisions through a new bounded execution if required.

## Approval Required

This PR must not be merged until independent technical review is complete, all required CI checks pass, and the Project Director explicitly approves the merge.
"""


def validate_restore_record(
    record: object,
    *,
    task_id: str,
    base_commit: str,
    allowed_paths: tuple[str, ...],
    max_files: int,
) -> dict[str, Any]:
    """Validate restore provenance before it is copied into a durable checkpoint."""
    if not isinstance(record, dict):
        raise ValueError("CRCE restore record must be a JSON object.")
    source_commit = record.get("source_code_commit")
    source_branch = record.get("source_branch")
    changed_files = record.get("changed_files")
    patch_applied = record.get("patch_applied")
    patch_digest = record.get("patch_sha256")
    source_checkpoint_path = record.get("source_checkpoint_path")
    expected_prefix = f"aros/checkpoint/{safe_task_slug(task_id)}-"
    if (
        record.get("schema_version") != 1
        or record.get("status") != "restored"
        or record.get("task_id") != task_id
        or record.get("base_commit") != base_commit
        or not isinstance(record.get("checkpoint_id"), str)
        or not record.get("checkpoint_id")
        or not isinstance(source_commit, str)
        or not re.fullmatch(r"[0-9a-f]{40}", source_commit)
        or not isinstance(source_branch, str)
        or not source_branch.startswith(expected_prefix)
        or not isinstance(changed_files, list)
        or any(not isinstance(path, str) for path in changed_files)
        or not isinstance(patch_applied, bool)
        or (patch_applied and (
            not isinstance(patch_digest, str)
            or not re.fullmatch(r"[0-9a-f]{64}", patch_digest)
        ))
        or (not patch_applied and patch_digest is not None)
        or not isinstance(source_checkpoint_path, str)
        or not source_checkpoint_path.startswith(
            f".aros/checkpoints/{safe_task_slug(task_id)}/"
        )
        or not source_checkpoint_path.endswith("/checkpoint.json")
    ):
        raise ValueError("CRCE restore record identity or provenance is invalid.")
    try:
        validate_changed_paths(
            changed_files,
            allowed_paths=allowed_paths,
            max_files=max_files,
        )
    except ExecutionReportingError as exc:
        raise ValueError("CRCE restore record contains out-of-scope paths.") from exc
    return record


def fallback_execution_status(agent_job_result: str, requested_status: str) -> ExecutionStatus:
    """Preserve interrupted as a first-class outcome when no valid report exists."""
    if agent_job_result == "cancelled" or requested_status == ExecutionStatus.INTERRUPTED.value:
        return ExecutionStatus.INTERRUPTED
    return ExecutionStatus.FAILED


def configure_trusted_git_environment(artifact_dir: Path) -> Path:
    """Use only the supplied GitHub token helper and disable all repository hooks."""
    hooks_dir = artifact_dir / "empty-git-hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
    os.environ["GIT_TERMINAL_PROMPT"] = "0"
    os.environ["GIT_ALLOW_PROTOCOL"] = "https"
    os.environ["GIT_CONFIG_COUNT"] = "3"
    os.environ["GIT_CONFIG_KEY_0"] = "credential.helper"
    os.environ["GIT_CONFIG_VALUE_0"] = ""
    os.environ["GIT_CONFIG_KEY_1"] = "credential.helper"
    os.environ["GIT_CONFIG_VALUE_1"] = "!gh auth git-credential"
    os.environ["GIT_CONFIG_KEY_2"] = "core.hooksPath"
    os.environ["GIT_CONFIG_VALUE_2"] = str(hooks_dir)
    os.environ["GIT_AUTHOR_NAME"] = "DVB-AROS Trusted Publisher"
    os.environ["GIT_AUTHOR_EMAIL"] = "aros-publisher@users.noreply.github.com"
    os.environ["GIT_COMMITTER_NAME"] = "DVB-AROS Trusted Publisher"
    os.environ["GIT_COMMITTER_EMAIL"] = "aros-publisher@users.noreply.github.com"
    return hooks_dir


def main() -> int:
    args = parse_args()
    try:
        validate_base_ref(args.base_ref)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", args.execution_id):
        raise SystemExit("Invalid execution ID.")
    if not args.allowed_path or args.max_files < 1:
        raise SystemExit("Task path scope and positive file limit are required.")

    artifact_dir = args.artifact_dir.resolve()
    report_path = artifact_dir / "execution-report.json"
    checkpoint_path = artifact_dir / "checkpoint.json"
    agent_result_path = artifact_dir / "agent-result.json"
    patch_path = artifact_dir / "changes.patch"

    artifact_dir.mkdir(parents=True, exist_ok=True)
    configure_trusted_git_environment(artifact_dir)
    fallback_reason: str | None = None
    report_data: dict[str, Any]
    checkpoint_data: dict[str, Any]
    report: ExecutionReport

    try:
        if not report_path.is_file() or not checkpoint_path.is_file():
            raise ValueError("Execution report or checkpoint artefact is missing.")
        report_data = json.loads(report_path.read_text(encoding="utf-8"))
        checkpoint_data = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        report = ExecutionReport.model_validate(report_data)
        if report.execution_id != args.execution_id or report.task_id != args.task_id:
            raise ValueError("Execution artefact identity does not match the workflow inputs.")
        if checkpoint_data.get("execution_id") != args.execution_id:
            raise ValueError("Checkpoint execution ID mismatch.")
        if checkpoint_data.get("task_id") != args.task_id:
            raise ValueError("Checkpoint task ID mismatch.")
        if checkpoint_data.get("status") != report.status.value:
            raise ValueError("Checkpoint status mismatch.")
        if args.status and report.status.value != args.status:
            raise ValueError("Agent output status does not match the execution report.")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        fallback_reason = f"Agent job ended without a valid evidence bundle: {exc}"
        now = datetime.now(timezone.utc)
        base_commit = run(["git", "rev-parse", args.base_ref])
        fallback_status = fallback_execution_status(args.agent_job_result, args.status)
        report = ExecutionReport(
            execution_id=args.execution_id,
            task_id=args.task_id,
            status=fallback_status,
            started_at=now,
            finished_at=now,
            summary="The runner ended before a valid OpenCode execution report was available.",
            agent_exit_code=None,
            base_commit=base_commit,
            branch=args.base_ref,
            blockers=[fallback_reason],
            failure_reason=fallback_reason,
            checkpoint_id=args.execution_id,
        )
        report_data = report.model_dump(mode="json")
        checkpoint_data = {
            "schema_version": 1,
            "execution_id": args.execution_id,
            "task_id": args.task_id,
            "created_at": now.isoformat(),
            "base_commit": base_commit,
            "branch": args.base_ref,
            "status": fallback_status.value,
            "changed_files": [],
            "patch_sha256": None,
            "patch_available": False,
            "checkpoint_durable": False,
            "failure_reason": fallback_reason,
        }

    patch_bytes = patch_path.read_bytes() if patch_path.is_file() else b""
    if fallback_reason is not None:
        patch_bytes = b""
    safe_patch_paths: tuple[str, ...] = ()
    patch_error: str | None = None
    if patch_bytes and fallback_reason is None:
        try:
            digest = hashlib.sha256(patch_bytes).hexdigest()
            if digest != checkpoint_data.get("patch_sha256"):
                raise ValueError("Patch digest does not match the checkpoint.")
            if any(
                pattern.search(patch_bytes)
                for pattern in (
                    re.compile(rb"gh[pousr]_[A-Za-z0-9_]{20,}"),
                    re.compile(rb"AKIA[0-9A-Z]{16}"),
                    re.compile(rb"sk-[A-Za-z0-9_-]{20,}"),
                    re.compile(rb"AIza[0-9A-Za-z_-]{30,}"),
                    re.compile(rb"xox[baprs]-[A-Za-z0-9-]{20,}"),
                    re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH |PRIVATE )?KEY-----"),
                    re.compile(rb"(?i)(api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*['\"][^'\"]{8,}['\"]"),
                )
            ):
                raise ValueError("Patch contains credential-like material.")
            patch_paths = changed_paths_from_patch(patch_path)
            safe_patch_paths = validate_changed_paths(
                patch_paths,
                allowed_paths=tuple(args.allowed_path),
                max_files=args.max_files,
            )
            if set(safe_patch_paths) != set(report.changed_files):
                raise ValueError("Patch paths do not match the execution report.")
        except (OSError, ValueError, subprocess.CalledProcessError, ExecutionReportingError) as exc:
            patch_error = f"Patch was withheld by publisher validation: {exc}"
            patch_bytes = b""
            safe_patch_paths = ()
    if not patch_bytes and report.status is ExecutionStatus.COMPLETED:
        patch_error = "Completed execution did not provide a valid patch."
    if patch_error:
        report_data["status"] = ExecutionStatus.FAILED.value
        report_data["summary"] = "The agent execution completed, but the publisher rejected its patch."
        report_data["failure_reason"] = patch_error
        report_data["blockers"] = [*report_data.get("blockers", []), patch_error]
        report_data["changed_files"] = []
        checkpoint_data["status"] = ExecutionStatus.FAILED.value
        checkpoint_data["changed_files"] = []
        checkpoint_data["patch_sha256"] = None
        checkpoint_data["patch_available"] = False
        checkpoint_data["failure_reason"] = patch_error
        report = ExecutionReport.model_validate(report_data)
    elif safe_patch_paths:
        report_data["changed_files"] = list(safe_patch_paths)
        report = ExecutionReport.model_validate(report_data)

    slug = safe_task_slug(args.task_id)
    suffix = args.execution_id.replace("-", "")[:8]
    successful = report.status is ExecutionStatus.COMPLETED
    branch = f"agent/{slug}-{suffix}" if successful else f"aros/checkpoint/{slug}-{suffix}"
    checkpoint_dir = Path(".aros") / "checkpoints" / slug / args.execution_id
    report_rel = checkpoint_dir / "execution-report.json"
    checkpoint_rel = checkpoint_dir / "checkpoint.json"

    run(["git", "switch", "--create", branch, f"origin/{args.base_ref}"])

    if successful:
        run(["git", "apply", "--check", "--binary", str(patch_path)])
        run(["git", "apply", "--index", "--binary", str(patch_path)])
        actual_paths = tuple(
            run(["git", "diff", "--cached", "--name-only"]).splitlines()
        )
        validated_actual = validate_changed_paths(
            actual_paths,
            allowed_paths=tuple(args.allowed_path),
            max_files=args.max_files,
        )
        if set(validated_actual) != set(safe_patch_paths):
            raise SystemExit("Applied patch file set differs from the validated patch.")
    elif patch_bytes:
        checkpoint_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(patch_path, checkpoint_dir / "changes.patch")

    report_data["branch"] = branch
    report_data["checkpoint_id"] = args.execution_id
    report_data["checkpoint_reference"] = f"{branch}:{checkpoint_rel.as_posix()}"
    report_data["checkpoint_durable"] = True
    report_data["pull_request_url"] = None
    report = ExecutionReport.model_validate(report_data)
    report_data = report.model_dump(mode="json")
    checkpoint_data["branch"] = branch
    checkpoint_data["checkpoint_reference"] = f"{branch}:{checkpoint_rel.as_posix()}"
    checkpoint_data["checkpoint_durable"] = True
    checkpoint_data["published_at"] = datetime.now(timezone.utc).isoformat()

    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    restore_record_path = artifact_dir / "crce-restore.json"
    if restore_record_path.is_file():
        try:
            restore_record = json.loads(restore_record_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit("CRCE restore record is unreadable; refusing publication.") from exc
        try:
            restore_record = validate_restore_record(
                restore_record,
                task_id=args.task_id,
                base_commit=checkpoint_data.get("base_commit", ""),
                allowed_paths=tuple(args.allowed_path),
                max_files=args.max_files,
            )
        except ValueError as exc:
            raise SystemExit("CRCE restore record identity is invalid; refusing publication.") from exc
        restore_relative = checkpoint_dir / "restore-record.json"
        checkpoint_data["restored_from_checkpoint_id"] = restore_record["checkpoint_id"]
        checkpoint_data["restore_reference"] = f"{branch}:{restore_relative.as_posix()}"
        shutil.copyfile(restore_record_path, restore_relative)

    write_json(report_rel, report_data)
    write_json(checkpoint_rel, checkpoint_data)
    if agent_result_path.is_file():
        shutil.copyfile(agent_result_path, checkpoint_dir / "agent-result.json")

    run(["git", "add", "--", checkpoint_dir.as_posix()])
    run(["git", "commit", "-m", f"aros: preserve execution {args.execution_id}"])
    run(["git", "push", "origin", branch])

    code_commit = run(["git", "rev-parse", "HEAD"])
    repository = os.environ.get("GITHUB_REPOSITORY", "bc-austine/DVB-AROS-DEV")
    crce_bundle_path = checkpoint_dir / "crce-bundle.json"
    crce_metadata = {
        "execution_id": args.execution_id,
        "execution_status": report.status.value,
        "changed_files": list(report.changed_files),
        "patch_sha256": checkpoint_data.get("patch_sha256"),
        "opencode_session_id": report.opencode_session_id,
        "opencode_event_count": report.opencode_event_count,
        "opencode_tool_call_count": report.opencode_tool_call_count,
        "github_run_id": report.github_run_id,
        "restored_from_checkpoint_id": checkpoint_data.get("restored_from_checkpoint_id"),
        "restore_reference": checkpoint_data.get("restore_reference"),
    }
    crce_bundle = CheckpointSnapshotService.create_bundle(
        Database(":memory:"),
        task_id=args.task_id,
        job_id=args.execution_id,
        code_commit=code_commit,
        location=f"github:{repository}:{branch}:{checkpoint_dir.as_posix()}",
        summary=report.summary,
        from_specialist_id="opencode",
        to_specialist_id="technical_reviewer",
        context_reference=f"{branch}:{report_rel.as_posix()}",
        metadata=crce_metadata,
    )
    crce_checkpoint_id = crce_bundle["checkpoint"]["id"]
    report_data["checkpoint_id"] = crce_checkpoint_id
    report_data["checkpoint_reference"] = f"{branch}:{crce_bundle_path.as_posix()}"
    report_data["checkpoint_durable"] = True
    validated_report = ExecutionReport.model_validate(report_data)
    write_json(report_rel, validated_report.model_dump(mode="json"))
    checkpoint_data["crce_checkpoint_id"] = crce_checkpoint_id
    checkpoint_data["crce_bundle_reference"] = f"{branch}:{crce_bundle_path.as_posix()}"
    checkpoint_data["code_commit"] = code_commit
    checkpoint_data["checkpoint_durable"] = True
    write_json(checkpoint_rel, checkpoint_data)
    write_json(crce_bundle_path, crce_bundle)
    run(["git", "add", "--", checkpoint_dir.as_posix()])
    run(["git", "commit", "-m", "aros: export CRCE checkpoint and handover bundle"])
    run(["git", "push", "origin", branch])

    pr_url = ""
    if successful:
        summary = report.summary.replace("\n", " ").strip()[:100]
        title = f"[{args.task_id}] {summary}"[:120]
        body = (
            f"## DVB-AROS automated implementation\n\n"
            f"- Task: `{args.task_id}`\n"
            f"- Execution: `{args.execution_id}`\n"
            f"- Base: `{args.base_ref}`\n"
            f"- Checkpoint: `{checkpoint_rel.as_posix()}`\n"
            f"- CRCE bundle: `{crce_bundle_path.as_posix()}`\n"
            f"- Execution report: `{report_rel.as_posix()}`\n"
            f"- Tests reported by agent: {', '.join(report.tests_executed) or 'None'}\n"
            f"- Changed files: {', '.join(report.changed_files)}\n\n"
            f"Independent CI and human technical review are required. "
            f"This PR must not be merged without Project Director approval."
        )
        body_path = artifact_dir / "pull-request-body.md"
        body_path.write_text(body, encoding="utf-8")
        pr_url = run(
            [
                "gh",
                "pr",
                "create",
                "--base",
                args.base_ref,
                "--head",
                branch,
                "--title",
                title,
                "--body-file",
                str(body_path),
            ]
        ).splitlines()[-1]

        report_data["pull_request_url"] = pr_url
        report_data["branch"] = branch
        validated_report = ExecutionReport.model_validate(report_data)
        write_json(report_rel, validated_report.model_dump(mode="json"))
        checkpoint_data["pull_request_url"] = pr_url
        write_json(checkpoint_rel, checkpoint_data)

        try:
            pr_number = pull_request_number(pr_url)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        pr_report_path = Path(
            f"documentation/implementation/pr-reports/PR-{pr_number}-completion-report.md"
        )
        repository = os.environ.get("GITHUB_REPOSITORY", "bc-austine/DVB-AROS-DEV")
        run_url = execution_run_reference(report, repository)
        body += f"\n\nExecution run: {run_url}\nCompletion report: `{pr_report_path.as_posix()}`"
        body_path.write_text(body, encoding="utf-8")
        run(["git", "add", "--", report_rel.as_posix(), checkpoint_rel.as_posix(), pr_report_path.as_posix()])
        run(["git", "commit", "-m", "aros: attach PR completion report and run evidence"])
        run(["git", "push", "origin", branch])
        run(["gh", "pr", "edit", pr_url, "--body-file", str(body_path)])

    write_publisher_outputs(
        branch=branch,
        pr_url=pr_url,
        checkpoint_path=checkpoint_rel.as_posix(),
        crce_bundle_path=crce_bundle_path.as_posix(),
    )
    print(f"Checkpoint saved on branch: {branch}")
    if pr_url:
        print(f"Pull request created: {pr_url}")
    else:
        print("No PR created because the agent execution did not complete successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
