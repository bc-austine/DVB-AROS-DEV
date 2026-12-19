from __future__ import annotations

from scripts.runner.execute_opencode import (
    FREE_MODELS,
    contains_secret_pattern,
    quota_blocker,
    safe_environment,
)


def test_runner_model_allowlist_contains_only_opencode_models() -> None:
    assert FREE_MODELS
    assert all(model.startswith("opencode/") for model in FREE_MODELS)


def test_quota_errors_are_classified_as_blockers() -> None:
    assert quota_blocker(
        '{"type":"error","error":{"type":"provider.free-limit","status":429}}'
    ) == "OpenCode free-model usage limit reached; no paid fallback was attempted."


def test_unavailable_free_model_is_reported_without_paid_fallback() -> None:
    assert quota_blocker("Model unavailable") == (
        "The selected free OpenCode model is unavailable."
    )


def test_secret_scanner_detects_common_credentials() -> None:
    assert contains_secret_pattern(b"ghp_abcdefghijklmnopqrstuvwxyz123456")
    assert contains_secret_pattern(b"AKIA1234567890ABCDEF")
    assert not contains_secret_pattern(b"ordinary public source code")


def test_open_code_environment_does_not_receive_tokens_or_runner_controls(
    monkeypatch,
) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("RUNNER_TEMP", "/tmp/runner")
    monkeypatch.setenv("PATH", "/usr/bin")
    env = safe_environment()
    assert "GITHUB_TOKEN" not in env
    assert "OPENROUTER_API_KEY" not in env
    assert "RUNNER_TEMP" not in env
    assert env["PATH"] == "/usr/bin"
