"""Checkpoint validation, resume and bounded retry policy."""

from __future__ import annotations

import pytest

from dvbaros.domain.enums import CheckpointStatus, RetryAction
from dvbaros.services.checkpoint import BoundedRetryPolicy, ContinuityError


def test_checkpoint_save_validate_and_resume(mvp_harness) -> None:
    checkpoint, package = mvp_harness.continuity.save(
        task_id="T-1",
        job_id="J-1",
        code_commit="abc123",
        location="checkpoint://T-1/1",
        summary="bounded worker result",
        from_specialist_id="S-1",
        to_specialist_id="S-2",
    )
    assert checkpoint.status is CheckpointStatus.CREATED
    assert package.summary == "bounded worker result"
    assert mvp_harness.continuity.validate(
        "T-1", expected_code_commit="abc123"
    ) == checkpoint

    restored = mvp_harness.continuity.resume(
        "T-1", expected_code_commit="abc123", actor_id="test-agent"
    )
    assert restored.status is CheckpointStatus.RESTORED
    with pytest.raises(ContinuityError):
        mvp_harness.continuity.validate("T-1", expected_code_commit="abc123")
    with pytest.raises(ContinuityError):
        mvp_harness.continuity.resume(
            "T-1", expected_code_commit="abc123", actor_id="test-agent"
        )


def test_checkpoint_rejects_wrong_code_commit(mvp_harness) -> None:
    mvp_harness.continuity.save(
        task_id="T-2",
        job_id="J-2",
        code_commit="abc123",
        location="checkpoint://T-2/1",
        summary="bounded worker result",
        from_specialist_id="S-1",
        to_specialist_id="S-2",
    )
    with pytest.raises(ContinuityError, match="code commit"):
        mvp_harness.continuity.validate("T-2", expected_code_commit="different")


def test_bounded_retry_policy_has_terminal_state() -> None:
    policy = BoundedRetryPolicy(max_attempts=3)
    assert policy.decide(1).action is RetryAction.RETRY
    assert policy.decide(1).delay_seconds == 1
    assert policy.decide(2).action is RetryAction.FALLBACK
    assert policy.decide(3).action is RetryAction.TERMINAL
    assert policy.decide(4).action is RetryAction.TERMINAL
