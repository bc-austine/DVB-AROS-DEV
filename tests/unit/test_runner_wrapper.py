from __future__ import annotations

from scripts.runner.execute_opencode import (
    FREE_MODELS,
    contains_secret_pattern,
    event_metrics,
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



def test_event_metrics_capture_session_and_tool_calls() -> None:
    events = "\\n".join(
        [
            '{"type":"step_start","sessionID":"ses-test-123"}',
            '{"type":"tool_use","sessionID":"ses-test-123","tool":"write"}',
            '{"type":"tool_use","sessionID":"ses-test-123","tool":"shell"}',
            '{"type":"step_finish","sessionID":"ses-test-123"}',
        ]
    )
    session_id, event_count, tool_count = event_metrics(events)
    assert session_id == "ses-test-123"
    assert event_count == 4
    assert tool_count == 2


def test_secret_scanner_detects_private_key_material() -> None:
    assert contains_secret_pattern(b"-----BEGIN PRIVATE KEY-----")
