"""Restore one exact, durable incomplete CRCE checkpoint into a task worktree."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence


REPOSITORY = "bc-austine/DVB-AROS-DEV"
_ALLOWED_RESUME_STATUSES = frozenset({"partial", "blocked", "failed", "interrupted"})
_FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class CRCERestoreError(RuntimeError):
    """Raised when a previous execution checkpoint cannot be safely resumed."""


@dataclass(frozen=True, slots=True)
class CheckpointCandidate:
    branch: str
    remote_ref: str
    checkpoint_path: str
    bundle_path: str
    checkpoint_data: dict[str, Any]
    bundle: dict[str, Any]
    report: dict[str, Any]
    agent_result: dict[str, Any]
    patch: bytes | None
    published_at: datetime


@dataclass(frozen=True, slots=True)
class RestoreResult:
    checkpoint_id: str
    execution_id: str
    source_branch: str
    source_code_commit: str
    base_commit: str
    changed_files: tuple[str, ...]
    patch_sha256: str | None
    patch_applied: bool
    restore_record_path: Path
    resume_context_path: Path


def _git_text(workspace: Path, *args: str) -> str:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=workspace,
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise CRCERestoreError("Git checkpoint inspection or fetch failed.") from exc
    return result.stdout.strip()


def _git_bytes(workspace: Path, *args: str) -> bytes:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=workspace,
            check=True,
            capture_output=True,
            timeout=60,
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise CRCERestoreError("Could not read a checkpoint object from Git.") from exc
    return result.stdout


def list_checkpoint_refs(task_slug: str) -> tuple[tuple[str, str], ...]:
    """List durable incomplete-checkpoint branches for exactly one task slug."""
    endpoint = f"repos/{REPOSITORY}/git/matching-refs/heads/aros/checkpoint/{task_slug}"
    try:
        result = subprocess.run(
            ["gh", "api", "--paginate", "--slurp", endpoint],
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
        pages = json.loads(result.stdout or "[]")
    except (
        OSError,
        subprocess.CalledProcessError,
        subprocess.TimeoutExpired,
        json.JSONDecodeError,
    ) as exc:
        raise CRCERestoreError("Could not list durable checkpoint branches through GitHub CLI.") from exc

    if not isinstance(pages, list):
        raise CRCERestoreError("GitHub returned an invalid checkpoint branch listing.")
    if pages and isinstance(pages[0], dict):
        pages = [pages]
    refs: list[tuple[str, str]] = []
    prefix = f"refs/heads/aros/checkpoint/{task_slug}-"
    for page in pages:
        if not isinstance(page, list):
            continue
        for item in page:
            if not isinstance(item, dict):
                continue
            ref = item.get("ref")
            obj = item.get("object")
            sha = obj.get("sha") if isinstance(obj, dict) else None
            if (
                isinstance(ref, str)
                and ref.startswith(prefix)
                and isinstance(sha, str)
                and _FULL_SHA.fullmatch(sha)
            ):
                refs.append((ref, sha))
    if len(refs) > 100:
        raise CRCERestoreError("More than 100 checkpoint branches exist for this task; reconcile them before resume.")
    return tuple(sorted(set(refs)))


def _read_json(workspace: Path, ref: str, path: str) -> dict[str, Any]:
    try:
        value = json.loads(_git_bytes(workspace, "show", f"{ref}:{path}").decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CRCERestoreError("A checkpoint JSON artefact is malformed.") from exc
    if not isinstance(value, dict):
        raise CRCERestoreError("A checkpoint JSON artefact must contain an object.")
    return value


def _parse_timestamp(value: object) -> datetime:
    if not isinstance(value, str) or not value:
        raise CRCERestoreError("Checkpoint publication timestamp is missing.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise CRCERestoreError("Checkpoint publication timestamp is invalid.") from exc
    if parsed.tzinfo is None:
        raise CRCERestoreError("Checkpoint publication timestamp must include a timezone.")
    return parsed.astimezone(timezone.utc)


def _validate_candidate(
    workspace: Path,
    *,
    branch: str,
    commit_sha: str,
    task_id: str,
    task_slug: str,
    base_commit: str,
) -> list[CheckpointCandidate]:
    branch_name = branch.removeprefix("refs/heads/")
    expected_prefix = f"aros/checkpoint/{task_slug}-"
    if not branch_name.startswith(expected_prefix):
        return []
    remote_ref = f"refs/remotes/aros-checkpoints/{branch_name}"
    refspec = f"refs/heads/{branch_name}:{remote_ref}"
    _git_text(workspace, "fetch", "--no-tags", "origin", refspec)
    fetched_sha = _git_text(workspace, "rev-parse", remote_ref)
    if fetched_sha != commit_sha:
        raise CRCERestoreError("Checkpoint branch changed during restore discovery.")

    paths = _git_text(
        workspace,
        "ls-tree",
        "-r",
        "--name-only",
        remote_ref,
        "--",
        f".aros/checkpoints/{task_slug}",
    ).splitlines()
    checkpoint_paths = sorted(path for path in paths if path.endswith("/checkpoint.json"))
    candidates: list[CheckpointCandidate] = []
    for checkpoint_path in checkpoint_paths:
        checkpoint_dir = str(Path(checkpoint_path).parent).replace("\\", "/")
        execution_id = Path(checkpoint_path).parent.name
        try:
            uuid.UUID(execution_id)
        except ValueError:
            continue
        checkpoint_data = _read_json(workspace, remote_ref, checkpoint_path)
        if (
            checkpoint_data.get("task_id") != task_id
            or checkpoint_data.get("execution_id") != execution_id
            or checkpoint_data.get("branch") != branch_name
            or checkpoint_data.get("base_commit") != base_commit
            or checkpoint_data.get("checkpoint_durable") is not True
            or checkpoint_data.get("status") not in _ALLOWED_RESUME_STATUSES
        ):
            continue

        code_commit = checkpoint_data.get("code_commit")
        if not isinstance(code_commit, str) or not _FULL_SHA.fullmatch(code_commit):
            continue
        if subprocess.run(
            ["git", "merge-base", "--is-ancestor", base_commit, code_commit],
            cwd=workspace,
            capture_output=True,
            check=False,
        ).returncode != 0:
            continue
        if subprocess.run(
            ["git", "merge-base", "--is-ancestor", code_commit, remote_ref],
            cwd=workspace,
            capture_output=True,
            check=False,
        ).returncode != 0:
            continue

        bundle_path = f"{checkpoint_dir}/crce-bundle.json"
        report_path = f"{checkpoint_dir}/execution-report.json"
        agent_result_path = f"{checkpoint_dir}/agent-result.json"
        bundle = _read_json(workspace, remote_ref, bundle_path)
        report = _read_json(workspace, remote_ref, report_path)
        agent_result = (
            _read_json(workspace, remote_ref, agent_result_path)
            if agent_result_path in paths
            else {"status": "missing_or_invalid"}
        )

        checkpoint = bundle.get("checkpoint")
        metadata = checkpoint.get("metadata") if isinstance(checkpoint, dict) else None
        if (
            not isinstance(checkpoint, dict)
            or checkpoint.get("task_id") != task_id
            or checkpoint.get("code_commit") != code_commit
            or not isinstance(metadata, dict)
            or metadata.get("execution_id") != execution_id
            or metadata.get("patch_sha256") != checkpoint_data.get("patch_sha256")
            or metadata.get("changed_files") != checkpoint_data.get("changed_files")
            or metadata.get("execution_status") != checkpoint_data.get("status")
            or checkpoint_data.get("crce_bundle_reference")
            != f"{branch_name}:{bundle_path}"
        ):
            raise CRCERestoreError("CRCE bundle identity does not match its checkpoint record.")
        if (
            report.get("task_id") != task_id
            or report.get("execution_id") != execution_id
            or report.get("status") != checkpoint_data.get("status")
        ):
            raise CRCERestoreError("Execution report identity or status does not match its checkpoint.")
        if agent_result.get("status") not in {
            *_ALLOWED_RESUME_STATUSES,
            "completed",
            "missing_or_invalid",
        }:
            raise CRCERestoreError("Checkpoint agent-result status is invalid.")

        changed_files = checkpoint_data.get("changed_files")
        if not isinstance(changed_files, list) or any(not isinstance(x, str) for x in changed_files):
            raise CRCERestoreError("Checkpoint changed-file list is invalid.")
        patch_available = checkpoint_data.get("patch_available") is True
        patch_sha256 = checkpoint_data.get("patch_sha256")
        patch: bytes | None = None
        if patch_available:
            if not changed_files:
                raise CRCERestoreError("Checkpoint marks an empty file set as a durable patch.")
            if not isinstance(patch_sha256, str) or not _SHA256.fullmatch(patch_sha256):
                raise CRCERestoreError("Checkpoint patch digest is invalid.")
            patch_path = f"{checkpoint_dir}/changes.patch"
            patch = _git_bytes(workspace, "show", f"{remote_ref}:{patch_path}")
            if hashlib.sha256(patch).hexdigest() != patch_sha256:
                raise CRCERestoreError("Checkpoint patch digest does not match its stored patch.")
        elif changed_files or patch_sha256 is not None:
            raise CRCERestoreError("Checkpoint claims changes without a durable patch.")

        published_at = _parse_timestamp(
            checkpoint_data.get("published_at") or checkpoint_data.get("created_at")
        )
        candidates.append(
            CheckpointCandidate(
                branch=branch_name,
                remote_ref=remote_ref,
                checkpoint_path=checkpoint_path,
                bundle_path=bundle_path,
                checkpoint_data=checkpoint_data,
                bundle=bundle,
                report=report,
                agent_result=agent_result,
                patch=patch,
                published_at=published_at,
            )
        )
    return candidates


def _validate_changed_paths(
    paths: Sequence[str],
    *,
    allowed_paths: tuple[str, ...],
    max_files: int,
    runtime_src: Path,
) -> tuple[str, ...]:
    source = str(runtime_src.resolve())
    if source not in sys.path:
        sys.path.insert(0, source)
    try:
        from dvbaros.services.execution_reporting import (
            ExecutionReportingError,
            validate_changed_paths,
        )
        return validate_changed_paths(
            list(paths),
            allowed_paths=allowed_paths,
            max_files=max_files,
        )
    except (ImportError, ExecutionReportingError) as exc:
        raise CRCERestoreError("Checkpoint file scope failed validation.") from exc


def _apply_patch(
    task_workspace: Path,
    patch: bytes,
    *,
    expected_paths: tuple[str, ...],
    allowed_paths: tuple[str, ...],
    max_files: int,
    runtime_src: Path,
) -> None:
    try:
        subprocess.run(
            ["git", "apply", "--check", "--binary", "-"],
            cwd=task_workspace,
            input=patch,
            capture_output=True,
            check=True,
            timeout=30,
        )
        subprocess.run(
            ["git", "apply", "--binary", "-"],
            cwd=task_workspace,
            input=patch,
            capture_output=True,
            check=True,
            timeout=30,
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise CRCERestoreError("Checkpoint patch does not apply cleanly to the authorised base.") from exc

    tracked = _git_text(task_workspace, "diff", "--name-only", "HEAD").splitlines()
    untracked = _git_text(
        task_workspace,
        "ls-files",
        "--others",
        "--exclude-standard",
    ).splitlines()
    actual_paths = _validate_changed_paths(
        sorted(set(tracked + untracked)),
        allowed_paths=allowed_paths,
        max_files=max_files,
        runtime_src=runtime_src,
    )
    if set(actual_paths) != set(expected_paths):
        raise CRCERestoreError("Restored patch file set differs from its checkpoint manifest.")


def _text_items(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str)]
    return []


def restore_latest_checkpoint(
    workspace: Path,
    task_workspace: Path,
    *,
    task_id: str,
    task_slug: str,
    base_commit: str,
    allowed_paths: tuple[str, ...],
    max_files: int,
    output_dir: Path,
    runtime_src: Path,
    branch_refs: Sequence[tuple[str, str]] | None = None,
) -> RestoreResult:
    """Restore the newest incomplete checkpoint matching this exact task and base commit."""
    refs = tuple(branch_refs) if branch_refs is not None else list_checkpoint_refs(task_slug)
    if not refs:
        raise CRCERestoreError("No durable incomplete checkpoint exists for this task.")

    candidates: list[CheckpointCandidate] = []
    for branch, sha in refs:
        if not isinstance(branch, str) or not isinstance(sha, str) or not _FULL_SHA.fullmatch(sha):
            raise CRCERestoreError("Checkpoint branch listing contains an invalid ref.")
        candidates.extend(
            _validate_candidate(
                workspace,
                branch=branch,
                commit_sha=sha,
                task_id=task_id,
                task_slug=task_slug,
                base_commit=base_commit,
            )
        )
    if not candidates:
        raise CRCERestoreError(
            "No incomplete checkpoint matches the current task and exact DEV base commit."
        )
    candidate = max(candidates, key=lambda item: (item.published_at, item.branch))
    checkpoint_data = candidate.checkpoint_data
    changed_files = _validate_changed_paths(
        checkpoint_data.get("changed_files", []),
        allowed_paths=allowed_paths,
        max_files=max_files,
        runtime_src=runtime_src,
    )
    if candidate.patch is not None:
        _apply_patch(
            task_workspace,
            candidate.patch,
            expected_paths=changed_files,
            allowed_paths=allowed_paths,
            max_files=max_files,
            runtime_src=runtime_src,
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    source = str(runtime_src.resolve())
    if source not in sys.path:
        sys.path.insert(0, source)
    try:
        from dvbaros.persistence.database import Database
        from dvbaros.services.checkpoint_snapshot import CheckpointSnapshotService

        database_path = output_dir / "crce-restore.sqlite"
        database = Database(str(database_path))
        try:
            restored_checkpoint = CheckpointSnapshotService(database).restore_bundle(
                candidate.bundle,
                expected_code_commit=str(checkpoint_data["code_commit"]),
                actor_id="local_opencode_runner",
            )
        finally:
            database.close()
    except Exception as exc:
        raise CRCERestoreError("CRCE checkpoint bundle failed import or restore validation.") from exc

    restored_at = datetime.now(timezone.utc).isoformat()
    restored_checkpoint_id = str(restored_checkpoint.id)
    record_path = output_dir / "crce-restore.json"
    context_path = output_dir / "resume-context.md"
    patch_digest = checkpoint_data.get("patch_sha256")
    record = {
        "schema_version": 1,
        "task_id": task_id,
        "execution_id": checkpoint_data["execution_id"],
        "checkpoint_id": restored_checkpoint_id,
        "source_branch": candidate.branch,
        "source_checkpoint_path": candidate.checkpoint_path,
        "source_code_commit": checkpoint_data["code_commit"],
        "base_commit": base_commit,
        "status": "restored",
        "changed_files": list(changed_files),
        "patch_sha256": patch_digest,
        "patch_applied": candidate.patch is not None,
        "restored_at": restored_at,
        "actor_id": "local_opencode_runner",
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    record_path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    report = candidate.report
    agent_result = candidate.agent_result
    summary = str(agent_result.get("summary") or report.get("summary") or "No prior summary recorded.")
    blockers = _text_items(agent_result.get("blockers", report.get("blockers", [])))
    tests = _text_items(agent_result.get("tests_executed", report.get("tests_executed", [])))
    limitations = _text_items(agent_result.get("limitations", []))
    context_lines = [
        "# Restored DVB-AROS checkpoint context",
        "",
        f"- Previous execution: {checkpoint_data['execution_id']}",
        f"- Previous status: {checkpoint_data['status']}",
        f"- CRCE checkpoint: {restored_checkpoint.id}",
        f"- Source branch: {candidate.branch}",
        f"- Source code commit: {checkpoint_data['code_commit']}",
        f"- Base commit: {base_commit}",
        f"- Restored files: {', '.join(changed_files) if changed_files else 'None'}",
        "",
        "## Previous execution summary",
        "",
        summary,
        "",
        "## Outstanding blockers",
        "",
    ]
    context_lines.extend(f"- {item}" for item in blockers)
    context_lines.extend(["", "## Tests previously executed", ""])
    context_lines.extend(f"- {item}" for item in tests)
    context_lines.extend(["", "## Limitations previously recorded", ""])
    context_lines.extend(f"- {item}" for item in limitations)
    context_lines.extend(
        [
            "",
            "Continue from the restored working-tree state. Recheck the existing changes,",
            "do not discard them, and report any conflicts or stale assumptions explicitly.",
        ]
    )
    context_path.write_text("\n".join(context_lines) + "\n", encoding="utf-8")

    return RestoreResult(
        checkpoint_id=restored_checkpoint_id,
        execution_id=str(checkpoint_data["execution_id"]),
        source_branch=candidate.branch,
        source_code_commit=str(checkpoint_data["code_commit"]),
        base_commit=base_commit,
        changed_files=changed_files,
        patch_sha256=patch_digest if isinstance(patch_digest, str) else None,
        patch_applied=candidate.patch is not None,
        restore_record_path=record_path,
        resume_context_path=context_path,
    )
