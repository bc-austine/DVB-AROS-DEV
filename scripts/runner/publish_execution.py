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
import sys
from pathlib import Path
from typing import Any

from dvbaros.domain.enums import ExecutionStatus
from dvbaros.domain.models import ExecutionReport
from dvbaros.services.execution_reporting import (
    ExecutionReportingError,
    contains_secret_pattern if False else validate_changed_paths,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-dir", required=True, type=Path)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--execution-id", required=True)
    parser.add_argument("--status", required=True, choices=[item.value for item in ExecutionStatus])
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


def changed_paths_from_patch(patch_path: Path) -> tuple[str, ...]:
    output = run(["git", "apply", "--numstat", str(patch_path)])
    paths: list[str] = []
    for line in output.splitlines():
        parts = line.split("\t", 2)
        if len(parts) == 3:
            paths.append(parts[2])
    return tuple(paths)


def main() -> int:
    args = parse_args()
    if args.base_ref != "main":
        raise SystemExit("The initial runner publisher is restricted to base branch main.")
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", args.execution_id):
        raise SystemExit("Invalid execution ID.")
    if not args.allowed_path or args.max_files < 1:
        raise SystemExit("Task path scope and positive file limit are required.")

    artifact_dir = args.artifact_dir.resolve()
    report_path = artifact_dir / "execution-report.json"
    checkpoint_path = artifact_dir / "checkpoint.json"
    agent_result_path = artifact_dir / "agent-result.json"
    patch_path = artifact_dir / "changes.patch"

    if not report_path.is_file() or not checkpoint_path.is_file():
        raise SystemExit("Execution report or checkpoint artefact is missing.")

    report_data = json.loads(report_path.read_text(encoding="utf-8"))
    checkpoint_data = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    report = ExecutionReport.model_validate(report_data)

    if report.execution_id != args.execution_id or report.task_id != args.task_id:
        raise SystemExit("Execution artefact identity does not match the workflow inputs.")
    if report.status.value != args.status or checkpoint_data.get("status") != args.status:
        raise SystemExit("Execution status does not match the published artefacts.")
    if checkpoint_data.get("execution_id") != args.execution_id:
        raise SystemExit("Checkpoint execution ID mismatch.")

    patch_bytes = patch_path.read_bytes() if patch_path.is_file() else b""
    if patch_bytes:
        digest = hashlib.sha256(patch_bytes).hexdigest()
        if digest != checkpoint_data.get("patch_sha256"):
            raise SystemExit("Patch digest does not match the checkpoint.")
        if any(
            pattern.search(patch_bytes)
            for pattern in (
                re.compile(rb"gh[pousr]_[A-Za-z0-9_]{20,}"),
                re.compile(rb"AKIA[0-9A-Z]{16}"),
                re.compile(rb"sk-[A-Za-z0-9_-]{20,}"),
                re.compile(rb"(?i)(api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*['\"][^'\"]{8,}['\"]"),
            )
        ):
            raise SystemExit("Patch contains credential-like material and was not published.")
        patch_paths = changed_paths_from_patch(patch_path)
        safe_patch_paths = validate_changed_paths(
            patch_paths,
            allowed_paths=tuple(args.allowed_path),
            max_files=args.max_files,
        )
        if set(safe_patch_paths) != set(report.changed_files):
            raise SystemExit("Patch paths do not match the execution report.")
    else:
        safe_patch_paths = ()
        if report.status is ExecutionStatus.COMPLETED:
            raise SystemExit("Completed execution has no patch to publish.")

    slug = safe_task_slug(args.task_id)
    suffix = args.execution_id.replace("-", "")[:8]
    successful = report.status is ExecutionStatus.COMPLETED
    branch = f"agent/{slug}-{suffix}" if successful else f"aros/checkpoint/{slug}-{suffix}"
    checkpoint_dir = Path(".aros") / "checkpoints" / slug / args.execution_id
    report_rel = checkpoint_dir / "execution-report.json"
    checkpoint_rel = checkpoint_dir / "checkpoint.json"

    run(["git", "config", "user.name", "github-actions[bot]"])
    run(["git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"])
    run(["git", "config", "core.hooksPath", "/dev/null"])
    run(["git", "switch", "--create", branch, args.base_ref])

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
    checkpoint_data["branch"] = branch
    checkpoint_data["checkpoint_reference"] = f"{branch}:{checkpoint_rel.as_posix()}"
    checkpoint_data["checkpoint_durable"] = True
    checkpoint_data["published_at"] = __import__("datetime").datetime.now(
        __import__("datetime").timezone.utc
    ).isoformat()

    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    write_json(report_rel, report_data)
    write_json(checkpoint_rel, checkpoint_data)
    if agent_result_path.is_file():
        shutil.copyfile(agent_result_path, checkpoint_dir / "agent-result.json")

    run(["git", "add", "--", checkpoint_dir.as_posix()])
    run(["git", "commit", "-m", f"aros: preserve execution {args.execution_id}"])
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
            f"- Execution report: `{report_rel.as_posix()}`\n"
            f"- Tests reported by agent: {', '.join(report.tests_executed) or 'None'}\n"
            f"- Changed files: {', '.join(report.changed_files)}\n\n"
            f"Independent CI and human technical review are required. "
            f"This draft PR must not be merged without Project Director approval."
        )
        body_path = artifact_dir / "pull-request-body.md"
        body_path.write_text(body, encoding="utf-8")
        pr_url = run(
            [
                "gh",
                "pr",
                "create",
                "--draft",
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
        write_json(report_rel, report_data)
        run(["git", "add", "--", report_rel.as_posix()])
        run(["git", "commit", "-m", "aros: link execution report to pull request"])
        run(["git", "push", "origin", branch])

    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with Path(output_path).open("a", encoding="utf-8") as stream:
            stream.write(f"checkpoint_branch={branch}\n")
            stream.write(f"pr_url={pr_url}\n")
            stream.write(f"checkpoint_path={checkpoint_rel.as_posix()}\n")
    print(f"Checkpoint saved on branch: {branch}")
    if pr_url:
        print(f"Draft pull request created: {pr_url}")
    else:
        print("No PR created because the agent execution did not complete successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
