"""Deterministic specialist workers: no provider, network or credential use."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from dvbaros.services.workforce import WorkAssignment


@dataclass(frozen=True, slots=True)
class WorkResult:
    """Bounded output plus a handover reference for the next phase."""

    task_id: str
    specialist_id: str
    summary: str
    artefacts: tuple[str, ...]
    correlation_id: str | None = None


class SpecialistWorker(Protocol):
    """Provider-neutral worker contract."""


class DeterministicSpecialistWorker:
    """Produce a bounded, reproducible result from the assignment alone."""

    def __init__(self, *, max_summary_chars: int = 500) -> None:
        if max_summary_chars < 20:
            raise ValueError("max_summary_chars must allow a useful summary")
        self._max_summary_chars = max_summary_chars

    def execute(self, assignment: WorkAssignment) -> WorkResult:
        prefix = f"{assignment.role} completed {assignment.task_id}: "
        available = self._max_summary_chars - len(prefix)
        if available <= 0:
            raise ValueError("max_summary_chars is too small for the role prefix")
        objective = " ".join(assignment.objective.split())[:available]
        summary = f"{prefix}{objective}"
        return WorkResult(
            task_id=assignment.task_id,
            specialist_id=assignment.specialist_id,
            summary=summary,
            artefacts=(f"handover://{assignment.task_id}",),
            correlation_id=assignment.correlation_id,
        )
