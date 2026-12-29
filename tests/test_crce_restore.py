from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest

from scripts.runner import crce_restore


TASK_ID = "task-123"
TASK_SLUG = "task-123"
EXECUTION_ID = "11111111-1111-4111-8111-111111111111"
BASE_COMMIT = "b" * 40
CODE_COMMIT = "a" * 40
BRANCH = f"aros/checkpoint/{TASK_SLUG}-{EXECUTION_ID}"
REMOTE_REF = f"refs/remotes/aros-checkpoints/{BRANCH}"
CHECKPOINT_PATH = f".aros/checkpoints/{TASK_SLUG}/{EXECUTION_ID}/checkpoint.json"
PATCH = b"diff --git a/src/example.py b/src/example.py\n"


def valid_records(patch: bytes = PATCH):
    digest = hashlib.sha256(patch).hexdigest()
    checkpoint_data = {
        "task_id": TASK_ID,
        "execution_id": EXECUTION_ID,
        "branch": BRANCH,
        "base_commit": BASE_COMMIT,
        "code_commit": CODE_COMMIT,
        "checkpoint_durable": True,
        "status": "partial",
        "changed_files": ["src/example.py"],
        "patch_available": True,
        "patch_sha256": digest,
        "crce_bundle_reference": f"{BRANCH}:.aros/checkpoints/{TASK_SLUG}/{EXECUTION_ID}/crce-bundle.json",
        "published_at": "2026-12-29T10:00:00+00:00",
    }
    bundle = {
        "checkpoint": {
            "task_id": TASK_ID,
            "code_commit": CODE_COMMIT,
            "metadata": {
                "execution_id": EXECUTION_ID,
                "patch_sha256": digest,
                "changed_files": ["src/example.py"],
            },
        }
    }
    report = {"task_id": TASK_ID, "execution_id": EXECUTION_ID, "status": "partial"}
    agent_result = {"status": "partial", "summary": "Implemented part of the task."}
    return checkpoint_data, bundle, report, agent_result, digest


def prepare_candidate_mocks(monkeypatch: pytest.MonkeyPatch, *, patch: bytes = PATCH):
    checkpoint_data, bundle, report, agent_result, _ = valid_records(patch)
    paths = [
        CHECKPOINT_PATH,
        CHECKPOINT_PATH.replace("checkpoint.json", "crce-bundle.json"),
        CHECKPOINT_PATH.replace("checkpoint.json", "execution-report.json"),
        CHECKPOINT_PATH.replace("checkpoint.json", "agent-result.json"),
    ]
    records = {
        paths[0]: checkpoint_data,
        paths[1]: bundle,
        paths[2]: report,
        paths[3]: agent_result,
    }

    def fake_git_text(workspace: Path, *args: str) -> str:
        if args[0] == "rev-parse":
            return "c" * 40
        if args[0] == "ls-tree":
            return "\n".join(paths)
        return ""

    monkeypatch.setattr(crce_restore, "_git_text", fake_git_text)
    monkeypatch.setattr(
        crce_restore,
        "_read_json",
        lambda workspace, ref, path: records[path],
    )
    monkeypatch.setattr(crce_restore, "_git_bytes", lambda workspace, *args: patch)
    monkeypatch.setattr(
        crce_restore.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 0, b"", b""),
    )
    return checkpoint_data, bundle, report, agent_result


def test_validate_candidate_accepts_matching_durable_checkpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    prepare_candidate_mocks(monkeypatch)
    candidates = crce_restore._validate_candidate(
        tmp_path,
        branch=BRANCH,
        commit_sha="c" * 40,
        task_id=TASK_ID,
        task_slug=TASK_SLUG,
        base_commit=BASE_COMMIT,
    )
    assert len(candidates) == 1
    assert candidates[0].checkpoint_data["execution_id"] == EXECUTION_ID
    assert candidates[0].patch == PATCH


def test_validate_candidate_rejects_branch_outside_task_scope(tmp_path: Path) -> None:
    assert crce_restore._validate_candidate(
        tmp_path,
        branch="aros/checkpoint/another-task-" + EXECUTION_ID,
        commit_sha="c" * 40,
        task_id=TASK_ID,
        task_slug=TASK_SLUG,
        base_commit=BASE_COMMIT,
    ) == []


def test_validate_candidate_rejects_changed_patch_digest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    prepare_candidate_mocks(monkeypatch, patch=b"tampered patch")
    with pytest.raises(crce_restore.CRCERestoreError, match="digest"):
        crce_restore._validate_candidate(
            tmp_path,
            branch=BRANCH,
            commit_sha="c" * 40,
            task_id=TASK_ID,
            task_slug=TASK_SLUG,
            base_commit=BASE_COMMIT,
        )


def test_validate_candidate_rejects_bundle_identity_mismatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    prepare_candidate_mocks(monkeypatch)
    original = crce_restore._read_json

    def mismatched_bundle(workspace: Path, ref: str, path: str):
        value = original(workspace, ref, path)
        if path.endswith("crce-bundle.json"):
            value["checkpoint"]["metadata"]["execution_id"] = "22222222-2222-4222-8222-222222222222"
        return value

    monkeypatch.setattr(crce_restore, "_read_json", mismatched_bundle)
    with pytest.raises(crce_restore.CRCERestoreError, match="identity"):
        crce_restore._validate_candidate(
            tmp_path,
            branch=BRANCH,
            commit_sha="c" * 40,
            task_id=TASK_ID,
            task_slug=TASK_SLUG,
            base_commit=BASE_COMMIT,
        )


@pytest.mark.parametrize("timestamp", [None, "", "not-a-date", "2026-12-29T10:00:00"])
def test_parse_timestamp_requires_valid_timezone_aware_value(timestamp: object) -> None:
    with pytest.raises(crce_restore.CRCERestoreError):
        crce_restore._parse_timestamp(timestamp)


def test_parse_timestamp_normalises_utc() -> None:
    parsed = crce_restore._parse_timestamp("2026-12-29T11:00:00+01:00")
    assert parsed.isoformat() == "2026-12-29T10:00:00+00:00"
