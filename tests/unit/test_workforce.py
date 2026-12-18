"""Specialist identity, bounded assignment and deterministic worker behaviour."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from dvbaros.domain.enums import SpecialistRole, SpecialistStatus, TaskStatus
from dvbaros.domain.models import Specialist, Task
from dvbaros.services.workers import DeterministicSpecialistWorker
from dvbaros.services.workforce import WorkforceError


def _specialist(specialist_id: str = "S-1") -> Specialist:
    return Specialist(
        id=specialist_id,
        role=SpecialistRole.DATA_SCIENTIST,
        display_name="Data Scientist",
        instructions="Analyse locally",
        status=SpecialistStatus.ACTIVE,
    )


def _task(owner: str | None = None) -> Task:
    return Task(
        id="T-1",
        title="Analyse",
        description="deterministic objective",
        status=TaskStatus.IN_PROGRESS,
        owner_specialist_id=owner,
        acceptance_criteria=["bounded output"],
        created_at=datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc),
    )


def test_assignment_uses_stable_identity_not_provider(mvp_harness) -> None:
    mvp_harness.workforce.register(_specialist())
    assignment = mvp_harness.workforce.assign(
        _task(), "S-1", constraints=("no live provider",), correlation_id="C-1"
    )
    assert assignment.specialist_id == "S-1"
    assert assignment.role == SpecialistRole.DATA_SCIENTIST.value
    assert assignment.constraints == ("no live provider",)
    assert assignment.correlation_id == "C-1"
    result = DeterministicSpecialistWorker().execute(assignment)
    assert result.task_id == "T-1"
    assert result.summary == DeterministicSpecialistWorker().execute(assignment).summary
    assert len(result.summary) <= 500
    assert result.artefacts == ("handover://T-1",)


def test_inactive_specialist_and_wrong_owner_are_rejected(mvp_harness) -> None:
    retired = _specialist("S-2").model_copy(update={"status": SpecialistStatus.RETIRED})
    mvp_harness.workforce.register(retired)
    with pytest.raises(WorkforceError, match="not ACTIVE"):
        mvp_harness.workforce.assign(_task(), "S-2")

    mvp_harness.workforce.register(_specialist())
    with pytest.raises(WorkforceError, match="already owned"):
        mvp_harness.workforce.assign(_task(owner="S-3"), "S-1")
