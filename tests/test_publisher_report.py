from __future__ import annotations

from datetime import datetime, timezone
import os

import pytest

from dvbaros.domain.enums import ExecutionStatus
from dvbaros.services.execution_reporting import build_execution_report
from scripts.runner.publish_execution import (
    configure_trusted_git_environment,
    fallback_execution_status,
    validate_restore_record,
    execution_environment_label,
    execution_run_reference,
)


REPOSITORY = "bc-austine/DVB-AROS-DEV"


def make_report(github_run_id: str | None = None):
    return build_execution_report(
        execution_id="11111111-1111-4111-8111-111111111111",
        task_id="publisher-report-test",
        status=ExecutionStatus.COMPLETED,
        started_at=datetime(2026, 12, 29, tzinfo=timezone.utc),
        summary="Test execution report context.",
        agent_exit_code=0,
        base_commit="a" * 40,
        branch="agent/publisher-report-test",
        github_run_id=github_run_id,
    )


def test_local_execution_report_does_not_claim_github_actions() -> None:
    report = make_report()

    assert execution_environment_label(report) == "authorised local workstation"
    assert execution_run_reference(report, REPOSITORY) == (
        "Authorised local workstation execution; no GitHub Actions run URL."
    )


def test_actions_execution_report_links_to_its_real_run() -> None:
    report = make_report("52506330471")

    assert execution_environment_label(report) == "ephemeral GitHub Actions runner"
    assert execution_run_reference(report, REPOSITORY) == (
        "https://github.com/bc-austine/DVB-AROS-DEV/actions/runs/52506330471"
    )

def test_trusted_publisher_resets_credentials_and_disables_git_hooks(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "credential.helper")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "unsafe-user-helper")

    hooks = configure_trusted_git_environment(tmp_path)

    assert hooks.is_dir()
    assert list(hooks.iterdir()) == []
    assert os.environ["GIT_CONFIG_COUNT"] == "3"
    assert __import__("os").environ["GIT_CONFIG_KEY_0"] == "credential.helper"
    assert __import__("os").environ["GIT_CONFIG_VALUE_0"] == ""
    assert __import__("os").environ["GIT_CONFIG_KEY_1"] == "credential.helper"
    assert __import__("os").environ["GIT_CONFIG_VALUE_1"] == "!gh auth git-credential"
    assert __import__("os").environ["GIT_CONFIG_KEY_2"] == "core.hooksPath"
    assert __import__("os").environ["GIT_CONFIG_VALUE_2"] == str(hooks)
    assert __import__("os").environ["GIT_ALLOW_PROTOCOL"] == "https"
    assert __import__("os").environ["GIT_TERMINAL_PROMPT"] == "0"

def test_publisher_fallback_preserves_interrupted_outcome() -> None:
    assert fallback_execution_status("failure", "interrupted") is ExecutionStatus.INTERRUPTED
    assert fallback_execution_status("cancelled", "") is ExecutionStatus.INTERRUPTED
    assert fallback_execution_status("failure", "") is ExecutionStatus.FAILED

def test_publisher_accepts_restore_record_only_for_same_task_and_base() -> None:
    record = {
        "schema_version": 1,
        "status": "restored",
        "task_id": "task-123",
        "checkpoint_id": "checkpoint-123",
        "source_branch": "aros/checkpoint/task-123-abcdef12",
        "source_code_commit": "a" * 40,
        "base_commit": "b" * 40,
        "changed_files": ["src/example.py"],
        "patch_applied": True,
        "patch_sha256": "c" * 64,
        "source_checkpoint_path": ".aros/checkpoints/task-123/11111111-1111-4111-8111-111111111111/checkpoint.json",
    }
    assert validate_restore_record(
        record,
        task_id="task-123",
        base_commit="b" * 40,
        allowed_paths=("src/**",),
        max_files=5,
    ) == record


def test_publisher_rejects_restore_record_from_another_task_or_branch() -> None:
    record = {
        "schema_version": 1,
        "status": "restored",
        "task_id": "task-123",
        "checkpoint_id": "checkpoint-123",
        "source_branch": "aros/checkpoint/another-task-abcdef12",
        "source_code_commit": "a" * 40,
        "base_commit": "b" * 40,
        "changed_files": ["src/example.py"],
    }
    with pytest.raises(ValueError, match="provenance"):
        validate_restore_record(
            record,
            task_id="task-123",
            base_commit="b" * 40,
            allowed_paths=("src/**",),
            max_files=5,
        )
