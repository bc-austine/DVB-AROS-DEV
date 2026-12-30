from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from scripts.runner.runtime_bundle import RuntimeBundleError, verify_runtime_bundle


PIN = "a" * 40
RUNNER_FILES = (
    "scripts/runner/run_local.py",
    "scripts/runner/local_runtime_policy.py",
    "scripts/runner/shared_lock.py",
    "scripts/runner/runtime_bundle.py",
    "scripts/runner/crce_restore.py",
    "scripts/runner/linux_sandbox.py",
    "scripts/runner/local_supervisor.py",
    "scripts/runner/execute_opencode.py",
    "scripts/runner/publish_execution.py",
)


def fake_git(
    monkeypatch: pytest.MonkeyPatch,
    root: Path,
    *,
    commit: str = PIN,
    status: str = "",
) -> None:
    committed = {
        path: (root / path).read_bytes()
        for path in RUNNER_FILES
        if (root / path).is_file()
    }

    def run(command, **kwargs):
        args = command[1:]
        if args[:3] == ["rev-parse", "--verify", "HEAD"]:
            return subprocess.CompletedProcess(command, 0, commit + "\n", "")
        if args[:2] == ["status", "--porcelain"]:
            return subprocess.CompletedProcess(command, 0, status, "")
        if args[:2] == ["ls-files", "--error-unmatch"]:
            return subprocess.CompletedProcess(command, 0, args[-1] + "\n", "")
        if args[:1] == ["show"]:
            path = args[1].removeprefix("HEAD:")
            return subprocess.CompletedProcess(command, 0, committed[path], b"")
        raise AssertionError(command)

    monkeypatch.setattr("scripts.runner.runtime_bundle.subprocess.run", run)


def checkout(tmp_path: Path) -> Path:
    root = tmp_path / "runtime"
    runner_dir = root / "scripts" / "runner"
    runner_dir.mkdir(parents=True)
    (runner_dir / "run_local.py").write_text("# coordinator\n")
    (runner_dir / "local_runtime_policy.py").write_text("# policy\n")
    (runner_dir / "shared_lock.py").write_text("# lock\n")
    (runner_dir / "runtime_bundle.py").write_text("# verifier\n")
    (runner_dir / "crce_restore.py").write_text("# crce restore\n")
    (runner_dir / "linux_sandbox.py").write_text("# linux sandbox\n")
    (runner_dir / "local_supervisor.py").write_text("# supervisor\n")
    (runner_dir / "execute_opencode.py").write_text("# executor\n")
    (runner_dir / "publish_execution.py").write_text("# publisher\n")
    return root


def test_runtime_bundle_pins_coordinator_executor_and_publisher_to_one_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = checkout(tmp_path)
    fake_git(monkeypatch, root)

    bundle = verify_runtime_bundle(root, PIN)

    assert bundle.root == root.resolve()
    assert bundle.commit == PIN
    assert bundle.coordinator == (root / RUNNER_FILES[0]).resolve()
    assert bundle.policy == (root / RUNNER_FILES[1]).resolve()
    assert bundle.lock == (root / RUNNER_FILES[2]).resolve()
    assert bundle.verifier == (root / RUNNER_FILES[3]).resolve()
    assert bundle.crce_restore == (root / RUNNER_FILES[4]).resolve()
    assert bundle.linux_sandbox == (root / RUNNER_FILES[5]).resolve()
    assert bundle.supervisor == (root / RUNNER_FILES[6]).resolve()
    assert bundle.executor == (root / RUNNER_FILES[7]).resolve()
    assert bundle.publisher == (root / RUNNER_FILES[8]).resolve()


def test_runtime_bundle_rejects_short_or_non_hex_commit(tmp_path: Path) -> None:
    with pytest.raises(RuntimeBundleError, match="full 40-character"):
        verify_runtime_bundle(checkout(tmp_path), "abc123")


def test_runtime_bundle_rejects_checkout_at_different_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = checkout(tmp_path)
    fake_git(monkeypatch, root, commit="b" * 40)
    with pytest.raises(RuntimeBundleError, match="does not match"):
        verify_runtime_bundle(root, PIN)


def test_runtime_bundle_rejects_dirty_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = checkout(tmp_path)
    fake_git(monkeypatch, root, status=" M scripts/runner/execute_opencode.py")
    with pytest.raises(RuntimeBundleError, match="dirty"):
        verify_runtime_bundle(root, PIN)


def test_runtime_bundle_rejects_missing_runner_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = checkout(tmp_path)
    (root / RUNNER_FILES[8]).unlink()
    fake_git(monkeypatch, root)
    with pytest.raises(RuntimeBundleError, match="missing or is a symlink"):
        verify_runtime_bundle(root, PIN)


def test_runtime_bundle_rejects_path_traversal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = checkout(tmp_path)
    fake_git(monkeypatch, root)
    with pytest.raises(RuntimeBundleError, match="escapes"):
        verify_runtime_bundle(root, PIN, executor_path="../outside.py")


def test_runtime_bundle_rejects_symlinked_runtime_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = checkout(tmp_path)
    target = tmp_path / "external.py"
    target.write_text("# outside\n")
    executor = root / RUNNER_FILES[7]
    executor.unlink()
    executor.symlink_to(target)
    fake_git(monkeypatch, root)
    with pytest.raises(RuntimeBundleError, match="missing or is a symlink"):
        verify_runtime_bundle(root, PIN)


def test_runtime_bundle_rejects_contents_that_differ_from_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = checkout(tmp_path)
    fake_git(monkeypatch, root)
    (root / RUNNER_FILES[0]).write_text("# locally modified coordinator\n")
    with pytest.raises(RuntimeBundleError, match="contents differ"):
        verify_runtime_bundle(root, PIN)

def test_runtime_bundle_rejects_modified_shared_lock_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = checkout(tmp_path)
    fake_git(monkeypatch, root)
    (root / RUNNER_FILES[2]).write_text("# tampered lock implementation\n")
    with pytest.raises(RuntimeBundleError, match="contents differ"):
        verify_runtime_bundle(root, PIN)

def test_runtime_bundle_rejects_modified_runtime_verifier(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = checkout(tmp_path)
    fake_git(monkeypatch, root)
    (root / RUNNER_FILES[3]).write_text("# tampered verifier\n")
    with pytest.raises(RuntimeBundleError, match="contents differ"):
        verify_runtime_bundle(root, PIN)

def test_runtime_bundle_rejects_modified_crce_restore_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = checkout(tmp_path)
    fake_git(monkeypatch, root)
    (root / RUNNER_FILES[4]).write_text("# tampered CRCE restore implementation\n")
    with pytest.raises(RuntimeBundleError, match="contents differ"):
        verify_runtime_bundle(root, PIN)

def test_runtime_bundle_rejects_modified_linux_sandbox_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = checkout(tmp_path)
    fake_git(monkeypatch, root)
    (root / RUNNER_FILES[5]).write_text("# tampered sandbox implementation\n")
    with pytest.raises(RuntimeBundleError, match="contents differ"):
        verify_runtime_bundle(root, PIN)
