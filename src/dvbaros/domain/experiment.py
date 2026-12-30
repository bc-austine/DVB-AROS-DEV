"""Experiment lifecycle read model and transition rules.

This module composes the existing :class:`ExperimentSpecification` and
:class:`ExperimentResult` domain models. It does not introduce new domain
semantics: it only adds the persistence-level timestamps and non-secret
evidence metadata needed by the experiment registry service.
"""

from __future__ import annotations

from typing import Final

from pydantic import Field, field_validator, model_validator

from dvbaros.domain.enums import ExperimentStatus
from dvbaros.domain.models import (
    ExperimentSpecification,
    FoundationModel,
    JsonObject,
    NonEmptyText,
    UtcTimestamp,
    _reject_secret_like_json_keys,
)
from dvbaros.redaction import SafeMessageError

ALLOWED_EXPERIMENT_TRANSITIONS: Final[
    dict[ExperimentStatus, frozenset[ExperimentStatus]]
] = {
    ExperimentStatus.PLANNED: frozenset(
        {ExperimentStatus.RUNNING, ExperimentStatus.CANCELLED}
    ),
    ExperimentStatus.RUNNING: frozenset(
        {
            ExperimentStatus.COMPLETED,
            ExperimentStatus.FAILED,
            ExperimentStatus.CANCELLED,
        }
    ),
    ExperimentStatus.COMPLETED: frozenset(),
    ExperimentStatus.FAILED: frozenset(),
    ExperimentStatus.CANCELLED: frozenset(),
}
"""Valid forward transitions only. Terminal states are intentionally absorbing."""

TERMINAL_EXPERIMENT_STATUSES: Final[frozenset[ExperimentStatus]] = frozenset(
    {
        ExperimentStatus.COMPLETED,
        ExperimentStatus.FAILED,
        ExperimentStatus.CANCELLED,
    }
)


class ExperimentLifecycleError(SafeMessageError):
    """Base error for experiment lifecycle violations.

    The message is redacted at construction so a secret-like value can never be
    echoed through an exception or log record.
    """


class InvalidExperimentTransitionError(ExperimentLifecycleError):
    """Raised when a requested lifecycle transition is not permitted."""


def validate_transition(
    current: ExperimentStatus, target: ExperimentStatus
) -> None:
    """Raise when ``current -> target`` is not an allowed forward transition."""
    allowed = ALLOWED_EXPERIMENT_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise InvalidExperimentTransitionError(
            f"invalid experiment transition from {current.value} to {target.value}"
        )


class ExperimentRecord(FoundationModel):
    """Persisted experiment state composed from the existing domain models."""

    specification: ExperimentSpecification
    updated_at: UtcTimestamp
    started_at: UtcTimestamp | None = None
    ended_at: UtcTimestamp | None = None
    evidence_metadata: JsonObject = Field(default_factory=dict)
    archived_at: UtcTimestamp | None = None
    archived_by: NonEmptyText | None = None
    archive_reason: NonEmptyText | None = None

    @field_validator("evidence_metadata")
    @classmethod
    def reject_secret_like_evidence_metadata(cls, value: JsonObject) -> JsonObject:
        return _reject_secret_like_json_keys(value)

    @model_validator(mode="after")
    def validate_lifecycle_timestamps(self) -> ExperimentRecord:
        created = self.specification.created_at
        if self.updated_at < created:
            raise ValueError("updated_at must not precede created_at")
        if self.started_at is not None and self.started_at < created:
            raise ValueError("started_at must not precede created_at")
        status = self.specification.status
        if self.ended_at is not None:
            if self.started_at is None and status is not ExperimentStatus.CANCELLED:
                raise ValueError("ended_at requires started_at except for cancellation before execution")
            if self.started_at is not None and self.ended_at < self.started_at:
                raise ValueError("ended_at must not precede started_at")
        if status is ExperimentStatus.PLANNED:
            if self.started_at is not None or self.ended_at is not None:
                raise ValueError("planned experiments must not have run timestamps")
        elif status is ExperimentStatus.RUNNING:
            if self.started_at is None:
                raise ValueError("running experiments require started_at")
        elif self.ended_at is None:
            raise ValueError("terminal experiments require ended_at")
        elif status in {ExperimentStatus.COMPLETED, ExperimentStatus.FAILED} and self.started_at is None:
            raise ValueError("completed and failed experiments require started_at")
        archive_fields=(self.archived_at,self.archived_by,self.archive_reason)
        if any(value is not None for value in archive_fields):
            if not all(value is not None for value in archive_fields):
                raise ValueError("archived experiments require timestamp, actor and reason")
            if status not in TERMINAL_EXPERIMENT_STATUSES:
                raise ValueError("only terminal experiments may be archived")
            if self.ended_at is not None and self.archived_at < self.ended_at:
                raise ValueError("archived_at must not precede experiment end")
        return self
