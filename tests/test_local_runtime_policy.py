from __future__ import annotations

from pathlib import Path

import pytest

from scripts.runner.local_runtime_policy import (
    LocalRuntimePolicyError,
    build_agent_environment,
    prepare_isolated_home,
    validate_dev_base_ref,
    validate_opencode_version,
)


def test_dev_base_allowlist_accepts_only_explicit_refs() -> None:
    assert validate_dev_base_ref("feat/phases-2-8-mvp-integration") == (
        "feat/phases-2-8-mvp-integration"
    )
    for ref in ("main", "feature/other", "feat/opencode-local-runtime", "release/prod", "../main", ""):
        with pytest.raises(LocalRuntimePolicyError):
            validate_dev_base_ref(ref)


def test_isolated_home_creates_separate_config_data_cache_and_state(tmp_path: Path) -> None:
    layout = prepare_isolated_home(tmp_path / "opencode-home")
    assert set(layout) == {"home", "config", "data", "cache", "state", "tmp", "runtime"}
    assert all(Path(path).is_dir() for path in layout.values())
    assert len(set(layout.values())) == len(layout)


def test_agent_environment_does_not_inherit_credentials_or_user_home(tmp_path: Path) -> None:
    layout = prepare_isolated_home(tmp_path / "isolated")
    source = {
        "PATH": "/usr/bin",
        "HOME": "/home/operator",
        "USERPROFILE": "C:\\Users\\operator",
        "GH_TOKEN": "github-secret",
        "GITHUB_TOKEN": "github-secret",
        "GROQ_API_KEY": "provider-secret",
        "OPENAI_API_KEY": "provider-secret",
        "OPENCODE_CONFIG": "/home/operator/.config/opencode/opencode.json",
        "AWS_ACCESS_KEY_ID": "cloud-secret",
        "HTTP_PROXY": "http://user:password@example.invalid",
        "GIT_CONFIG_GLOBAL": "/home/operator/.gitconfig",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "credential.helper",
        "GIT_CONFIG_VALUE_0": "!gh auth token",
        "GIT_ALLOW_PROTOCOL": "https:ssh",
        "LANG": "en_GB.UTF-8",
    }

    env = build_agent_environment(source, layout)

    assert env["PATH"] == "/usr/bin"
    assert env["HOME"] == layout["home"]
    assert env["USERPROFILE"] == layout["home"]
    assert env["XDG_CONFIG_HOME"] == layout["config"]
    assert env["XDG_DATA_HOME"] == layout["data"]
    assert env["XDG_CACHE_HOME"] == layout["cache"]
    assert env["XDG_STATE_HOME"] == layout["state"]
    assert env["XDG_RUNTIME_DIR"] == layout["runtime"]
    assert env["TMP"] == layout["tmp"]
    assert env["TEMP"] == layout["tmp"]
    assert env["TMPDIR"] == layout["tmp"]
    assert env["LANG"] == "en_GB.UTF-8"
    assert env["GH_CONFIG_DIR"] == str(Path(layout["config"]) / "gh")
    assert env["GIT_CONFIG_GLOBAL"] == str(Path(layout["home"]) / "gitconfig")
    assert Path(env["GIT_CONFIG_GLOBAL"]).read_text(encoding="utf-8") == ""
    assert env["GIT_CONFIG_NOSYSTEM"] == "1"
    assert env["GIT_CONFIG_COUNT"] == "2"
    assert env["GIT_CONFIG_KEY_0"] == "credential.helper"
    assert env["GIT_CONFIG_VALUE_0"] == ""
    assert env["GIT_CONFIG_KEY_1"] == "core.sshCommand"
    assert env["GIT_CONFIG_VALUE_1"] == ""
    assert env["GIT_ALLOW_PROTOCOL"] == "file"
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    for key in (
        "GH_TOKEN",
        "GITHUB_TOKEN",
        "GROQ_API_KEY",
        "OPENAI_API_KEY",
        "OPENCODE_CONFIG",
        "AWS_ACCESS_KEY_ID",
        "HTTP_PROXY",
    ):
        assert key not in env


def test_agent_environment_fails_closed_without_path(tmp_path: Path) -> None:
    layout = prepare_isolated_home(tmp_path / "isolated")
    with pytest.raises(LocalRuntimePolicyError):
        build_agent_environment({"HOME": "/home/operator"}, layout)


def test_agent_environment_rejects_incomplete_or_relative_home(tmp_path: Path) -> None:
    with pytest.raises(LocalRuntimePolicyError):
        build_agent_environment({"PATH": "/usr/bin"}, {"home": str(tmp_path)})
    layout = {
        "home": "relative/home",
        "config": str(tmp_path / "config"),
        "data": str(tmp_path / "data"),
        "cache": str(tmp_path / "cache"),
        "state": str(tmp_path / "state"),
    }
    with pytest.raises(LocalRuntimePolicyError):
        build_agent_environment({"PATH": "/usr/bin"}, layout)

def test_agent_environment_rejects_directories_outside_isolated_home(tmp_path: Path) -> None:
    layout = prepare_isolated_home(tmp_path / "isolated")
    layout["config"] = str(tmp_path / "operator-config")
    with pytest.raises(LocalRuntimePolicyError):
        build_agent_environment({"PATH": "/usr/bin"}, layout)


def test_agent_environment_rejects_symlink_escape(tmp_path: Path) -> None:
    layout = prepare_isolated_home(tmp_path / "isolated")
    outside = tmp_path / "outside-cache"
    outside.mkdir()
    cache = Path(layout["cache"])
    cache.rmdir()
    cache.symlink_to(outside, target_is_directory=True)
    with pytest.raises(LocalRuntimePolicyError):
        build_agent_environment({"PATH": "/usr/bin"}, layout)

def test_opencode_version_policy_accepts_only_the_pinned_cli() -> None:
    assert validate_opencode_version("2.7.0") == "2.7.0"
    assert validate_opencode_version("v2.7.0") == "2.7.0"
    assert validate_opencode_version("opencode version 2.7.0") == "2.7.0"
    for version in ("2.6.4", "2.7.1", "2.7.0-rc.1", "v2.7.01", ""):
        with pytest.raises(LocalRuntimePolicyError):
            validate_opencode_version(version)
