"""Unit coverage for experiment lifecycle rules and input validation."""

from __future__ import annotations

from datetime import timedelta

import pytest
from pydantic import ValidationError

from dvbaros.domain.enums import ExperimentStatus, VerificationStatus
from dvbaros.domain.experiment import (
    ExperimentLifecycleError,
    ExperimentRecord,
    InvalidExperimentTransitionError,
    validate_transition,
)
from dvbaros.domain.models import ExperimentResult, ExperimentSpecification
from tests.conftest import FIXED_NOW
from tests.helpers_experiment import make_spec


def test_transition_table_allows_only_forward_moves() -> None:
    validate_transition(ExperimentStatus.PLANNED, ExperimentStatus.RUNNING)
    validate_transition(ExperimentStatus.PLANNED, ExperimentStatus.CANCELLED)
    validate_transition(ExperimentStatus.RUNNING, ExperimentStatus.COMPLETED)
    validate_transition(ExperimentStatus.RUNNING, ExperimentStatus.FAILED)
    validate_transition(ExperimentStatus.RUNNING, ExperimentStatus.CANCELLED)

    for current, target in (
        (ExperimentStatus.PLANNED, ExperimentStatus.COMPLETED),
        (ExperimentStatus.PLANNED, ExperimentStatus.FAILED),
        (ExperimentStatus.RUNNING, ExperimentStatus.RUNNING),
        (ExperimentStatus.COMPLETED, ExperimentStatus.RUNNING),
        (ExperimentStatus.FAILED, ExperimentStatus.PLANNED),
        (ExperimentStatus.CANCELLED, ExperimentStatus.COMPLETED),
    ):
        with pytest.raises(InvalidExperimentTransitionError):
            validate_transition(current, target)


def test_invalid_transition_error_does_not_echo_values() -> None:
    with pytest.raises(InvalidExperimentTransitionError) as exc:
        validate_transition(ExperimentStatus.PLANNED, ExperimentStatus.FAILED)
    assert str(exc.value) == "invalid experiment transition from planned to failed"
    assert isinstance(exc.value, ExperimentLifecycleError)


def test_experiment_record_validates_timestamp_ordering() -> None:
    spec = make_spec()
    with pytest.raises(ValidationError, match="updated_at must not precede created_at"):
        ExperimentRecord(
            specification=spec,
            updated_at=FIXED_NOW - timedelta(seconds=1),
        )
    with pytest.raises(ValidationError, match="ended_at requires started_at"):
        ExperimentRecord(
            specification=spec,
            updated_at=FIXED_NOW,
            ended_at=FIXED_NOW + timedelta(minutes=1),
        )
    with pytest.raises(ValidationError, match="ended_at must not precede started_at"):
        ExperimentRecord(
            specification=spec,
            updated_at=FIXED_NOW,
            started_at=FIXED_NOW + timedelta(minutes=2),
            ended_at=FIXED_NOW + timedelta(minutes=1),
        )


def test_experiment_record_requires_a_status_consistent_run_window() -> None:
    with pytest.raises(
        ValidationError, match="planned experiments must not have run timestamps"
    ):
        ExperimentRecord(
            specification=make_spec(),
            updated_at=FIXED_NOW,
            started_at=FIXED_NOW,
        )
    with pytest.raises(
        ValidationError, match="running experiments require started_at"
    ):
        ExperimentRecord(
            specification=make_spec(status=ExperimentStatus.RUNNING),
            updated_at=FIXED_NOW,
        )
    with pytest.raises(
        ValidationError, match="terminal experiments require a complete run window"
    ):
        ExperimentRecord(
            specification=make_spec(status=ExperimentStatus.COMPLETED),
            updated_at=FIXED_NOW + timedelta(minutes=2),
            started_at=FIXED_NOW + timedelta(minutes=1),
        )

    consistent = ExperimentRecord(
        specification=make_spec(status=ExperimentStatus.COMPLETED),
        updated_at=FIXED_NOW + timedelta(minutes=2),
        started_at=FIXED_NOW + timedelta(minutes=1),
        ended_at=FIXED_NOW + timedelta(minutes=2),
    )
    assert consistent.specification.status is ExperimentStatus.COMPLETED


def test_secret_like_keys_are_rejected_without_disclosure() -> None:
    secret_value = "unit-test-only-value"
    with pytest.raises(ValidationError) as exc:
        make_spec(configuration={"api_key": secret_value})
    assert secret_value not in str(exc.value)
    assert "api_key" not in str(exc.value)

    with pytest.raises(ValidationError) as exc:
        make_spec(metadata={"nested": {"client_secret": secret_value}})
    assert secret_value not in str(exc.value)

    with pytest.raises(ValidationError) as exc:
        ExperimentRecord(
            specification=make_spec(),
            updated_at=FIXED_NOW,
            evidence_metadata={"access_token": secret_value},
        )
    assert secret_value not in str(exc.value)
    assert "access_token" not in str(exc.value)


def test_malformed_input_is_rejected_by_typed_models() -> None:
    with pytest.raises(ValidationError):
        make_spec(status="bogus")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        make_spec(seed="not-an-integer")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        make_spec(created_at="2026-12-17T12:00:00")  # naive timestamp
    with pytest.raises(ValidationError):
        make_spec(id="")  # empty identifier


def test_reviewed_result_requires_a_verifier() -> None:
    with pytest.raises(ValidationError, match="verified_by is required"):
        ExperimentResult(
            id="RESULT-1",
            experiment_id="EXP-1",
            status=ExperimentStatus.COMPLETED,
            started_at=FIXED_NOW,
            verification_status=VerificationStatus.ACCEPTED,
        )
