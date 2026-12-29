from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from scripts.runner.runtime_bundle import RuntimeBundleError, verify_runtime_bundle


PIN = "a" * 40


def fake_git(monkeypatch: pytest.MonkeyPatch, *, commit: str = PIN, status: str = "") -> None:
    def run(command, **kwargs):
        args = command[1:]
        if args[:3] == ["rev-parse", "--verify", "HEAD"]:
            return subprocess.CompletedProcess(command, 0, commit + "\\n", "")
        if args[:2] == ["status", "--porcelain"]:
            return subprocess.CompletedProcess(command, 0, status, "")
        if args[:2] == ["ls-files", "--error-unmatch"]:
            return subprocess.CompletedProcess(command, 0, args[-1] + "\\n", "")
        raise AssertionError(command)

    monkeypatch.setattr("scripts.runner.runtime_bundle.subprocess.run", run)


def checkout(tmp_path: Path) -> Path:
    root = tmp_path / "runtime"
    (root / "scripts" / "runner").mkdir(parents=True)
    (root / "scripts" / "runner" / "execute_opencode.py").write_text("# executor\\n")
    (root / "scripts" / "runner" / "publish_execution.py").write_text("# publisher\\n")
    return root


def test_runtime_bundle_pins_both_scripts_to_one_clean_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = checkout(tmp_path)
    fake_git(monkeypatch)

    bundle = verify_runtime_bundle(root, PIN)

    assert bundle.root == root.resolve()
    assert bundle.commit == PIN
    assert bundle.executor == (root / "scripts/runner/execute_opencode.py").resolve()
    assert bundle.publisher == (root / "scripts/runner/publish_execution.py").resolve()


def test_runtime_bundle_rejects_short_or_non_hex_commit(tmp_path: Path) -> None:
    with pytest.raises(RuntimeBundleError, match="full 40-character"):
        verify_runtime_bundle(checkout(tmp_path), "abc123")


def test_runtime_bundle_rejects_checkout_at_different_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_git(monkeypatch, commit="b" * 40)
    with pytest.raises(RuntimeBundleError, match="does not match"):
        verify_runtime_bundle(checkout(tmp_path), PIN)


def test_runtime_bundle_rejects_dirty_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_git(monkeypatch, status=" M scripts/runner/execute_opencode.py")
    with pytest.raises(RuntimeBundleError, match="dirty"):
        verify_runtime_bundle(checkout(tmp_path), PIN)


def test_runtime_bundle_rejects_missing_or_untracked_runtime_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = checkout(tmp_path)
    (root / "scripts/runner/publish_execution.py").unlink()
    fake_git(monkeypatch)
    with pytest.raises(RuntimeBundleError, match="missing or is a symlink"):
        verify_runtime_bundle(root, PIN)


def test_runtime_bundle_rejects_path_traversal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_git(monkeypatch)
    with pytest.raises(RuntimeBundleError, match="escapes"):
        verify_runtime_bundle(
            checkout(tmp_path),
            PIN,
            executor_path="../outside.py",
        )


def test_runtime_bundle_rejects_symlinked_runtime_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = checkout(tmp_path)
    target = tmp_path / "external.py"
    target.write_text("# outside\\n")
    executor = root / "scripts/runner/execute_opencode.py"
    executor.unlink()
    executor.symlink_to(target)
    fake_git(monkeypatch)
    with pytest.raises(RuntimeBundleError, match="missing or is a symlink"):
        verify_runtime_bundle(root, PIN)
