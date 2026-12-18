"""Stable specialist registry and provider-independent work assignment."""

from __future__ import annotations

from dataclasses import dataclass

from dvbaros.domain.enums import SpecialistStatus
from dvbaros.domain.models import Specialist, Task
from dvbaros.persistence.specialist_repository import SpecialistRepository
from dvbaros.redaction import SafeMessageError


@dataclass(frozen=True, slots=True)
class WorkAssignment:
    """Bounded, typed instruction package independent of any model or tool."""

    task_id: str
    specialist_id: str
    role: str
    instructions: str
    objective: str
    constraints: tuple[str, ...]
    acceptance_criteria: tuple[str, ...]
    correlation_id: str | None = None


class WorkforceError(SafeMessageError):
    """Base class for workforce failures."""


class SpecialistRegistry:
    """Register stable identities and produce bounded task assignments."""

    def __init__(self, specialists: SpecialistRepository) -> None:
        self._specialists = specialists

    def register(self, specialist: Specialist) -> Specialist:
        return self._specialists.add(specialist)

    def get(self, specialist_id: str) -> Specialist:
        return self._specialists.get_or_raise(specialist_id)

    def list_active(self) -> list[Specialist]:
        return self._specialists.list(status=SpecialistStatus.ACTIVE)

    def assign(
        self,
        task: Task,
        specialist_id: str,
        *,
        constraints: tuple[str, ...] = (),
        correlation_id: str | None = None,
    ) -> WorkAssignment:
        specialist = self.get(specialist_id)
        if specialist.status is not SpecialistStatus.ACTIVE:
            raise WorkforceError(f"specialist {specialist_id!r} is not ACTIVE")
        if task.owner_specialist_id not in (None, specialist_id):
            raise WorkforceError(
                f"task {task.id!r} is already owned by {task.owner_specialist_id!r}"
            )
        return WorkAssignment(
            task_id=task.id,
            specialist_id=specialist.id,
            role=specialist.role.value,
            instructions=specialist.instructions,
            objective=f"{task.title}: {task.description}",
            constraints=tuple(constraints),
            acceptance_criteria=tuple(task.acceptance_criteria),
            correlation_id=correlation_id,
        )
