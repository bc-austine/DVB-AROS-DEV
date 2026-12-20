"""Deterministic fixture builders shared by the experiment registry tests."""

from __future__ import annotations

from typing import Any

from dvbaros.domain.enums import ExperimentStatus
from dvbaros.domain.models import ExperimentSpecification
from tests.conftest import FIXED_NOW


def make_spec(
    experiment_id: str = "EXP-1",
    *,
    status: ExperimentStatus = ExperimentStatus.PLANNED,
    dataset_reference: str = "public-dataset-alpha",
    dataset_version: str = "1.0.0",
    environment_id: str = "env-local",
    **overrides: Any,
) -> ExperimentSpecification:
    values: dict[str, Any] = {
        "id": experiment_id,
        "objective": "Determine a deterministic baseline",
        "code_commit": "abcdef1234567890",
        "dataset_reference": dataset_reference,
        "dataset_version": dataset_version,
        "dependency_specification_reference": "deps/v1.lock",
        "environment_id": environment_id,
        "status": status,
        "created_at": FIXED_NOW,
    }
    values.update(overrides)
    return ExperimentSpecification.model_validate(values)
