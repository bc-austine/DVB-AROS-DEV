"""Verify runner coordinator, executor and publisher source from one immutable checkout.

The coordinator must create this checkout from a reviewed commit and keep it
separate from the task worktree that OpenCode is allowed to modify.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


_COMMIT_SHA = re.compile(r"^[0-9a-fA-F]{40}$")
_REQUIRED_RUNTIME_FILES = (
    "scripts/runner/run_local.py",
    "scripts/runner/execute_opencode.py",
    "scripts/runner/publish_execution.py",
)


class RuntimeBundleError(ValueError):
    """Raised when the pinned runner checkout cannot be verified."""


@dataclass(frozen=True, slots=True)
class RuntimeBundle:
    """Verified source paths for one immutable runner revision."""

    root: Path
    commit: str
    coordinator: Path
    executor: Path
    publisher: Path


def _git(root: Path, *args: str) -> str:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeBundleError("Could not verify the pinned runner checkout.") from exc
    return result.stdout.strip()


def _git_bytes(root: Path, *args: str) -> bytes:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=root,
            check=True,
            capture_output=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeBundleError("Could not verify pinned runner file contents.") from exc
    return result.stdout


def _safe_relative_path(raw_path: str) -> PurePosixPath:
    if not isinstance(raw_path, str) or not raw_path or "\\" in raw_path:
        raise RuntimeBundleError("Runtime script paths must be non-empty repository-relative paths.")
    relative = PurePosixPath(raw_path)
    if relative.is_absolute() or ".." in relative.parts or relative.as_posix() in {".", ""}:
        raise RuntimeBundleError("Runtime script path escapes the pinned checkout.")
    return relative


def verify_runtime_bundle(
    checkout: Path,
    expected_commit: str,
    *,
    coordinator_path: str = _REQUIRED_RUNTIME_FILES[0],
    executor_path: str = _REQUIRED_RUNTIME_FILES[1],
    publisher_path: str = _REQUIRED_RUNTIME_FILES[2],
) -> RuntimeBundle:
    """Require a clean checkout and byte-exact tracked runner files at one full commit SHA."""
    if not isinstance(expected_commit, str) or not _COMMIT_SHA.fullmatch(expected_commit):
        raise RuntimeBundleError("Runtime pin must be a full 40-character Git commit SHA.")

    root = checkout.expanduser().resolve()
    if not root.is_dir():
        raise RuntimeBundleError("Pinned runner checkout must be an existing directory.")

    actual_commit = _git(root, "rev-parse", "--verify", "HEAD")
    if actual_commit.lower() != expected_commit.lower():
        raise RuntimeBundleError("Runner checkout does not match the pinned commit.")

    if _git(root, "status", "--porcelain", "--untracked-files=all"):
        raise RuntimeBundleError("Pinned runner checkout is dirty; refusing mixed runtime sources.")

    resolved: list[Path] = []
    for raw_path in (coordinator_path, executor_path, publisher_path):
        relative = _safe_relative_path(raw_path)
        candidate = root.joinpath(*relative.parts)
        if candidate.is_symlink() or not candidate.is_file():
            raise RuntimeBundleError("Pinned runtime script is missing or is a symlink.")
        actual_path = candidate.resolve()
        try:
            actual_path.relative_to(root)
        except ValueError as exc:
            raise RuntimeBundleError("Runtime script resolves outside the pinned checkout.") from exc

        tracked = _git(root, "ls-files", "--error-unmatch", "--", relative.as_posix())
        if tracked != relative.as_posix():
            raise RuntimeBundleError("Runtime script is not tracked at the pinned commit.")
        committed_bytes = _git_bytes(root, "show", f"HEAD:{relative.as_posix()}")
        if candidate.read_bytes() != committed_bytes:
            raise RuntimeBundleError("Runtime script contents differ from the pinned commit.")
        resolved.append(actual_path)

    if len(set(resolved)) != len(resolved):
        raise RuntimeBundleError("Coordinator, executor and publisher must be distinct scripts.")

    return RuntimeBundle(
        root=root,
        commit=actual_commit.lower(),
        coordinator=resolved[0],
        executor=resolved[1],
        publisher=resolved[2],
    )
