"""Fail-closed policy primitives for an isolated local OpenCode runner.

These helpers do not launch OpenCode, acquire credentials, or publish changes.
The coordinator must call them before starting any agent process.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Mapping

# Explicit DEV-only refs. Additions require a reviewed change and CI evidence.
ALLOWED_DEV_BASE_REFS = frozenset(
    {
        "feat/phases-2-8-mvp-integration",
    }
)

# Only operating-system/process essentials cross the coordinator boundary.
# In particular, no GitHub, OpenCode-auth, provider, proxy-auth or publisher
# credentials are forwarded to the agent process.
_SAFE_INHERITED_ENV = frozenset(
    {
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "PATHEXT",
        "PROCESSOR_ARCHITECTURE",
        "PROCESSOR_ARCHITEW6432",
        "TEMP",
        "TMP",
        "TMPDIR",
        "LANG",
        "LC_ALL",
        "TERM",
    }
)


PINNED_OPENCODE_VERSION = "2.7.0"


def validate_opencode_version(version_output: str) -> str:
    """Require the exact CLI version shared by the Actions and local runners."""
    pattern = rf"(?:^|[^0-9A-Za-z.+-])v?{re.escape(PINNED_OPENCODE_VERSION)}(?:$|[^0-9A-Za-z.+-])"
    if not isinstance(version_output, str) or not re.search(pattern, version_output.strip()):
        raise LocalRuntimePolicyError(
            f"OpenCode CLI must be version {PINNED_OPENCODE_VERSION}."
        )
    return PINNED_OPENCODE_VERSION


class LocalRuntimePolicyError(ValueError):
    """Raised when local runner policy cannot be satisfied safely."""


def validate_dev_base_ref(base_ref: str) -> str:
    """Accept only an explicitly allowlisted DEV branch name."""
    if not isinstance(base_ref, str) or base_ref not in ALLOWED_DEV_BASE_REFS:
        raise LocalRuntimePolicyError(
            "Base ref is not in the explicit DVB-AROS DEV branch allowlist."
        )
    return base_ref


def prepare_isolated_home(home: Path) -> dict[str, str]:
    """Create a private OpenCode home and return its isolated directory map."""
    root = home.expanduser().resolve()
    if root == Path(root.anchor):
        raise LocalRuntimePolicyError("Refusing to use a filesystem root as the isolated home.")

    directories = {
        "home": root,
        "config": root / "config",
        "data": root / "data",
        "cache": root / "cache",
        "state": root / "state",
        "tmp": root / "tmp",
        "runtime": root / "runtime",
    }
    for directory in directories.values():
        directory.mkdir(parents=True, exist_ok=True)
    return {name: str(path) for name, path in directories.items()}


def build_agent_environment(
    source: Mapping[str, str],
    isolated_home: Mapping[str, str],
) -> dict[str, str]:
    """Build a minimal environment with no inherited user or service credentials."""
    required = {"home", "config", "data", "cache", "state", "tmp", "runtime"}
    if not required.issubset(isolated_home):
        raise LocalRuntimePolicyError("Isolated OpenCode home is incomplete.")

    home = Path(isolated_home["home"]).resolve()
    if not home.is_dir():
        raise LocalRuntimePolicyError("Isolated OpenCode home must exist as a directory.")

    # Each child location must be the exact dedicated directory under HOME.
    # Checking resolved paths also rejects symlinks that escape the isolated root.
    for key in required - {"home"}:
        expected = home / key
        supplied = Path(isolated_home[key])
        if not supplied.is_absolute() or supplied.resolve() != expected:
            raise LocalRuntimePolicyError(
                "Isolated OpenCode directories must be their dedicated child paths."
            )
        if not expected.is_dir():
            raise LocalRuntimePolicyError(
                "Isolated OpenCode directories must exist before launching the agent."
            )


    inherited: dict[str, str] = {}
    for key, value in source.items():
        if key.upper() in _SAFE_INHERITED_ENV:
            inherited[key] = value

    path_key = next((key for key in inherited if key.upper() == "PATH"), None)
    if path_key is None or not inherited[path_key]:
        raise LocalRuntimePolicyError("PATH is required to start the pinned OpenCode executable.")

    git_config = home / "gitconfig"
    git_config.write_text("", encoding="utf-8")
    if os.name != "nt":
        git_config.chmod(0o600)

    env = dict(inherited)
    env.update(
        {
            "CI": "1",
            "NO_COLOR": "1",
            "HOME": str(home),
            "USERPROFILE": str(home),
            "XDG_CONFIG_HOME": isolated_home["config"],
            "XDG_DATA_HOME": isolated_home["data"],
            "XDG_CACHE_HOME": isolated_home["cache"],
            "XDG_STATE_HOME": isolated_home["state"],
            "XDG_RUNTIME_DIR": isolated_home["runtime"],
            "TMP": isolated_home["tmp"],
            "TEMP": isolated_home["tmp"],
            "TMPDIR": isolated_home["tmp"],
            "APPDATA": isolated_home["config"],
            "LOCALAPPDATA": isolated_home["data"],
            "GH_CONFIG_DIR": str(Path(isolated_home["config"]) / "gh"),
            "GIT_CONFIG_GLOBAL": str(git_config),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_COUNT": "2",
            "GIT_CONFIG_KEY_0": "credential.helper",
            "GIT_CONFIG_VALUE_0": "",
            "GIT_CONFIG_KEY_1": "core.sshCommand",
            "GIT_CONFIG_VALUE_1": "",
            "GIT_ALLOW_PROTOCOL": "file",
            "GIT_TERMINAL_PROMPT": "0",
        }
    )
    return env
