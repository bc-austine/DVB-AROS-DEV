from __future__ import annotations

import hashlib
import json
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

from dvbaros.persistence.continuity_repository import CheckpointRepository
from dvbaros.persistence.database import Database
from dvbaros.services.checkpoint_snapshot import CheckpointSnapshotService
from scripts.runner import crce_restore
from scripts.runner.crce_restore import restore_latest_checkpoint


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
                "execution_status": "partial",
                "patch_sha256": digest,
                "changed_files": ["src/example.py"],
            },
        }
    }
    report = {
        "task_id": TASK_ID,
        "execution_id": EXECUTION_ID,
        "status": "partial",
        "changed_files": ["src/example.py"],
    }
    agent_result = {"status": "partial", "summary": "Implemented part of the task."}
    return checkpoint_data, bundle, report, agent_result, digest


def prepare_candidate_mocks(monkeypatch: pytest.MonkeyPatch, *, patch: bytes = PATCH):
    checkpoint_data, bundle, report, agent_result, _ = valid_records()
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

BASE_BRANCH = "feat/phases-2-8-mvp-integration"


def _git(cwd: Path, *args: str, input: bytes | None = None) -> bytes:
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        input=input,
        capture_output=True,
        check=True,
    )
    return result.stdout.strip()


def _make_real_checkpoint_repo(
    tmp_path: Path,
    *,
    status: str = "partial",
    tamper_patch_digest: bool = False,
    include_agent_result: bool = True,
):
    bare = tmp_path / "remote.git"
    seed = tmp_path / "seed"
    _git(tmp_path, "init", "--bare", str(bare))
    _git(tmp_path, "clone", str(bare), str(seed))
    _git(seed, "config", "user.name", "DVB-AROS Test")
    _git(seed, "config", "user.email", "test@example.invalid")
    _git(seed, "checkout", "-b", BASE_BRANCH)
    (seed / "src").mkdir()
    (seed / "src" / "example.py").write_text('VALUE = "base"\\n', encoding="utf-8")
    _git(seed, "add", "src/example.py")
    _git(seed, "commit", "-m", "base")
    base_commit = _git(seed, "rev-parse", "HEAD").decode().strip()
    _git(seed, "push", "origin", f"HEAD:refs/heads/{BASE_BRANCH}")

    execution_id = str(uuid.uuid4())
    branch_name = f"aros/checkpoint/{TASK_SLUG}-abcdef12"
    _git(seed, "checkout", "-b", branch_name)
    (seed / "src" / "example.py").write_text('VALUE = "resumed"\\n', encoding="utf-8")
    _git(seed, "add", "src/example.py")
    _git(seed, "commit", "-m", "partial task change")
    code_commit = _git(seed, "rev-parse", "HEAD").decode().strip()
    patch = _git(seed, "diff", "--binary", base_commit, code_commit, "--", "src/example.py")
    patch_digest = hashlib.sha256(patch).hexdigest()
    stored_digest = (
        ("0" if patch_digest[0] != "0" else "1") + patch_digest[1:]
        if tamper_patch_digest
        else patch_digest
    )

    checkpoint_dir = Path(".aros") / "checkpoints" / TASK_SLUG / execution_id
    checkpoint_path = checkpoint_dir / "checkpoint.json"
    bundle_path = checkpoint_dir / "crce-bundle.json"
    changed_files = ["src/example.py"]
    checkpoint_data = {
        "schema_version": 1,
        "task_id": TASK_ID,
        "execution_id": execution_id,
        "branch": branch_name,
        "base_commit": base_commit,
        "code_commit": code_commit,
        "status": status,
        "changed_files": changed_files,
        "patch_sha256": stored_digest,
        "patch_available": True,
        "checkpoint_durable": True,
        "published_at": datetime.now(timezone.utc).isoformat(),
        "crce_bundle_reference": f"{branch_name}:{bundle_path.as_posix()}",
    }
    source_db = Database(":memory:")
    bundle = CheckpointSnapshotService.create_bundle(
        source_db,
        task_id=TASK_ID,
        job_id=execution_id,
        code_commit=code_commit,
        location=f"github:{crce_restore.REPOSITORY}:{branch_name}:{checkpoint_dir.as_posix()}",
        summary="The task was partially completed and needs continuation.",
        from_specialist_id="opencode",
        to_specialist_id="technical_reviewer",
        context_reference=f"{branch_name}:{checkpoint_path.as_posix()}",
        metadata={
            "execution_id": execution_id,
            "execution_status": status,
            "patch_sha256": stored_digest,
            "changed_files": changed_files,
        },
    )
    source_db.close()

    full_dir = seed / checkpoint_dir
    full_dir.mkdir(parents=True)
    (full_dir / "checkpoint.json").write_text(json.dumps(checkpoint_data), encoding="utf-8")
    (full_dir / "crce-bundle.json").write_text(json.dumps(bundle), encoding="utf-8")
    report = {
        "task_id": TASK_ID,
        "execution_id": execution_id,
        "status": status,
        "summary": "The task was partially completed and needs continuation.",
        "blockers": ["One integration test remains."],
        "tests_executed": ["pytest tests/unit"],
        "changed_files": changed_files,
    }
    (full_dir / "execution-report.json").write_text(json.dumps(report), encoding="utf-8")
    if include_agent_result:
        agent_result = {
            "status": status,
            "summary": report["summary"],
            "blockers": report["blockers"],
            "tests_executed": report["tests_executed"],
            "limitations": ["Windows smoke test pending."],
        }
        (full_dir / "agent-result.json").write_text(json.dumps(agent_result), encoding="utf-8")
    (full_dir / "changes.patch").write_bytes(patch)
    _git(seed, "add", str(checkpoint_dir))
    _git(seed, "commit", "-m", "publish durable CRCE checkpoint")
    branch_sha = _git(seed, "rev-parse", "HEAD").decode().strip()
    _git(seed, "push", "origin", f"HEAD:refs/heads/{branch_name}")

    workspace = tmp_path / "workspace"
    _git(tmp_path, "clone", str(bare), str(workspace))
    _git(workspace, "checkout", "-b", BASE_BRANCH, f"origin/{BASE_BRANCH}")
    task_workspace = tmp_path / "task-worktree"
    _git(workspace, "worktree", "add", "--detach", str(task_workspace), base_commit)
    return {
        "workspace": workspace,
        "task_workspace": task_workspace,
        "base_commit": base_commit,
        "branch": branch_name,
        "branch_sha": branch_sha,
        "runtime_src": Path(__file__).resolve().parents[1] / "src",
    }


def _restore_real_checkpoint(repo, tmp_path: Path, **overrides):
    values = {
        "workspace": repo["workspace"],
        "task_workspace": repo["task_workspace"],
        "task_id": TASK_ID,
        "task_slug": TASK_SLUG,
        "base_commit": repo["base_commit"],
        "allowed_paths": ("src/**", "tests/**"),
        "max_files": 10,
        "output_dir": tmp_path / "restore-output",
        "runtime_src": repo["runtime_src"],
        "branch_refs": ((f"refs/heads/{repo['branch']}", repo["branch_sha"]),),
    }
    values.update(overrides)
    return restore_latest_checkpoint(**values)


def test_restore_real_checkpoint_applies_patch_and_imports_crce(tmp_path: Path) -> None:
    repo = _make_real_checkpoint_repo(tmp_path)
    result = _restore_real_checkpoint(repo, tmp_path)

    assert result.patch_applied is True
    assert result.changed_files == ("src/example.py",)
    assert (repo["task_workspace"] / "src/example.py").read_text(encoding="utf-8") == 'VALUE = "resumed"\\n'
    assert result.restore_record_path.is_file()
    assert "One integration test remains." in result.resume_context_path.read_text(encoding="utf-8")

    database = Database(str(tmp_path / "restore-output" / "crce-restore.sqlite"))
    restored = CheckpointRepository(database).get(result.checkpoint_id)
    assert restored is not None
    assert restored.status.value == "restored"
    database.close()


def test_restore_real_checkpoint_accepts_missing_agent_result(tmp_path: Path) -> None:
    repo = _make_real_checkpoint_repo(tmp_path, include_agent_result=False)
    result = _restore_real_checkpoint(repo, tmp_path)
    assert result.patch_applied is True


def test_restore_real_checkpoint_rejects_completed_checkpoint(tmp_path: Path) -> None:
    repo = _make_real_checkpoint_repo(tmp_path, status="completed")
    with pytest.raises(crce_restore.CRCERestoreError, match="No incomplete checkpoint"):
        _restore_real_checkpoint(repo, tmp_path)


def test_restore_real_checkpoint_rejects_base_mismatch(tmp_path: Path) -> None:
    repo = _make_real_checkpoint_repo(tmp_path)
    with pytest.raises(crce_restore.CRCERestoreError, match="exact DEV base commit"):
        _restore_real_checkpoint(repo, tmp_path, base_commit="f" * 40)


def test_restore_real_checkpoint_rejects_patch_digest_tampering(tmp_path: Path) -> None:
    repo = _make_real_checkpoint_repo(tmp_path, tamper_patch_digest=True)
    with pytest.raises(crce_restore.CRCERestoreError, match="digest does not match"):
        _restore_real_checkpoint(repo, tmp_path)


def test_restore_real_checkpoint_rejects_out_of_scope_changes(tmp_path: Path) -> None:
    repo = _make_real_checkpoint_repo(tmp_path)
    with pytest.raises(crce_restore.CRCERestoreError, match="file scope"):
        _restore_real_checkpoint(repo, tmp_path, allowed_paths=("docs/**",))

def test_list_checkpoint_refs_filters_exact_task_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    expected_ref = f"refs/heads/aros/checkpoint/{TASK_SLUG}-abcdef12"
    pages = [[
        {"ref": expected_ref, "object": {"sha": "a" * 40}},
        {"ref": "refs/heads/aros/checkpoint/another-task-abcdef12", "object": {"sha": "b" * 40}},
        {"ref": f"refs/heads/aros/checkpoint/{TASK_SLUG}-invalid", "object": {"sha": "not-a-sha"}},
    ]]
    monkeypatch.setattr(
        crce_restore.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args[0], 0, json.dumps(pages), ""
        ),
    )
    assert crce_restore.list_checkpoint_refs(TASK_SLUG) == ((expected_ref, "a" * 40),)
