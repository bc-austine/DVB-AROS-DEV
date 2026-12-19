from __future__ import annotations

from pathlib import Path

import pytest

from scripts.runner.publish_execution import (
    pull_request_number,
    validate_base_ref,
    write_publisher_outputs,
)


def test_pull_request_number_extracts_numeric_identifier() -> None:
    assert pull_request_number("https://github.com/example/project/pull/123") == "123"


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/example/project/pull/",
        "https://github.com/example/project/issues/123",
        "not-a-url",
        "https://github.com/example/project/pull/123/comments",
    ],
)
def test_pull_request_number_rejects_noncanonical_urls(url: str) -> None:
    with pytest.raises(ValueError, match="valid pull request URL"):
        pull_request_number(url)


def test_publisher_outputs_write_all_values_inside_open_stream(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_file = tmp_path / "github-output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output_file))

    write_publisher_outputs(
        branch="agent/task-12345678",
        pr_url="https://github.com/example/project/pull/123",
        checkpoint_path=".aros/checkpoints/task/checkpoint.json",
        crce_bundle_path=".aros/checkpoints/task/crce-bundle.json",
    )

    assert output_file.read_text(encoding="utf-8").splitlines() == [
        "published_branch=agent/task-12345678",
        "pr_url=https://github.com/example/project/pull/123",
        "checkpoint_path=.aros/checkpoints/task/checkpoint.json",
        "crce_bundle_path=.aros/checkpoints/task/crce-bundle.json",
    ]


def test_publisher_outputs_are_optional_outside_github_actions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    write_publisher_outputs(
        branch="agent/task-12345678",
        pr_url="",
        checkpoint_path=".aros/checkpoints/task/checkpoint.json",
        crce_bundle_path=".aros/checkpoints/task/crce-bundle.json",
    )



def test_publisher_accepts_only_main_and_approved_integration_base() -> None:
    validate_base_ref("main")
    validate_base_ref("feat/phases-2-8-mvp-integration")
    validate_base_ref("infra/opencode-github-actions-runner-pr")


def test_publisher_rejects_unapproved_base_branch() -> None:
    with pytest.raises(ValueError, match="not authorised"):
        validate_base_ref("some-other-branch")
