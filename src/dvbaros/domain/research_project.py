"""First-class research project domain contracts.

These records describe research intent and traceability. They do not replace
TaskOrchestrator or execute external research work.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from dvbaros.domain.enums import (
    DatasetIntegrityStatus, MethodologyReviewStatus, ResearchMilestoneStatus,
    ResearchObjectiveStatus, ResearchProjectStatus, ResearchQuestionPriority,
    ResearchQuestionStatus,
)
from dvbaros.domain.models import FoundationModel, JsonObject, NonEmptyText, UtcTimestamp, utc_now, _reject_secret_like_json_keys

PROJECT_TRANSITIONS = {
    ResearchProjectStatus.DRAFT: frozenset({ResearchProjectStatus.PLANNING, ResearchProjectStatus.CANCELLED}),
    ResearchProjectStatus.PLANNING: frozenset({ResearchProjectStatus.ACTIVE, ResearchProjectStatus.ON_HOLD, ResearchProjectStatus.CANCELLED}),
    ResearchProjectStatus.ACTIVE: frozenset({ResearchProjectStatus.ON_HOLD, ResearchProjectStatus.COMPLETED, ResearchProjectStatus.CANCELLED}),
    ResearchProjectStatus.ON_HOLD: frozenset({ResearchProjectStatus.PLANNING, ResearchProjectStatus.ACTIVE, ResearchProjectStatus.CANCELLED}),
    ResearchProjectStatus.COMPLETED: frozenset({ResearchProjectStatus.ARCHIVED}),
    ResearchProjectStatus.CANCELLED: frozenset({ResearchProjectStatus.ARCHIVED}),
    ResearchProjectStatus.ARCHIVED: frozenset(),
}
QUESTION_TRANSITIONS = {
    ResearchQuestionStatus.PROPOSED: frozenset({ResearchQuestionStatus.ACTIVE, ResearchQuestionStatus.DEFERRED, ResearchQuestionStatus.CLOSED}),
    ResearchQuestionStatus.ACTIVE: frozenset({ResearchQuestionStatus.ANSWERED, ResearchQuestionStatus.NEEDS_REVISION, ResearchQuestionStatus.DEFERRED}),
    ResearchQuestionStatus.NEEDS_REVISION: frozenset({ResearchQuestionStatus.ACTIVE, ResearchQuestionStatus.DEFERRED, ResearchQuestionStatus.CLOSED}),
    ResearchQuestionStatus.DEFERRED: frozenset({ResearchQuestionStatus.PROPOSED, ResearchQuestionStatus.ACTIVE, ResearchQuestionStatus.CLOSED}),
    ResearchQuestionStatus.ANSWERED: frozenset({ResearchQuestionStatus.ACTIVE, ResearchQuestionStatus.CLOSED}),
    ResearchQuestionStatus.CLOSED: frozenset(),
}
METHODOLOGY_TRANSITIONS = {
    MethodologyReviewStatus.DRAFT: frozenset({MethodologyReviewStatus.IN_REVIEW}),
    MethodologyReviewStatus.IN_REVIEW: frozenset({MethodologyReviewStatus.APPROVED, MethodologyReviewStatus.REVISION_REQUIRED}),
    MethodologyReviewStatus.REVISION_REQUIRED: frozenset({MethodologyReviewStatus.DRAFT}),
    MethodologyReviewStatus.APPROVED: frozenset({MethodologyReviewStatus.SUPERSEDED}),
    MethodologyReviewStatus.SUPERSEDED: frozenset(),
}
MILESTONE_TRANSITIONS = {
    ResearchMilestoneStatus.PLANNED: frozenset({ResearchMilestoneStatus.IN_PROGRESS, ResearchMilestoneStatus.BLOCKED, ResearchMilestoneStatus.CANCELLED}),
    ResearchMilestoneStatus.IN_PROGRESS: frozenset({ResearchMilestoneStatus.BLOCKED, ResearchMilestoneStatus.COMPLETED, ResearchMilestoneStatus.CANCELLED}),
    ResearchMilestoneStatus.BLOCKED: frozenset({ResearchMilestoneStatus.PLANNED, ResearchMilestoneStatus.IN_PROGRESS, ResearchMilestoneStatus.CANCELLED}),
    ResearchMilestoneStatus.COMPLETED: frozenset({ResearchMilestoneStatus.IN_PROGRESS}),
    ResearchMilestoneStatus.CANCELLED: frozenset(),
}


def transition_allowed(transitions: dict[Any, frozenset[Any]], current: Any, target: Any) -> bool:
    """Return whether a lifecycle transition is explicitly permitted."""
    return target in transitions.get(current, frozenset())


class ResearchProject(FoundationModel):
    id: NonEmptyText
    title: NonEmptyText
    summary: NonEmptyText
    domain: NonEmptyText
    status: ResearchProjectStatus = ResearchProjectStatus.DRAFT
    owner_id: NonEmptyText
    scope: NonEmptyText
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    updated_at: UtcTimestamp = Field(default_factory=utc_now)
    metadata: JsonObject = Field(default_factory=dict)

    @model_validator(mode="after")
    def timestamps_are_ordered(self) -> "ResearchProject":
        if self.updated_at < self.created_at:
            raise ValueError("updated_at must not precede created_at")
        return self


class ResearchObjective(FoundationModel):
    id: NonEmptyText
    project_id: NonEmptyText
    title: NonEmptyText
    description: NonEmptyText
    success_criteria: list[NonEmptyText] = Field(min_length=1)
    status: ResearchObjectiveStatus = ResearchObjectiveStatus.PLANNED
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    updated_at: UtcTimestamp = Field(default_factory=utc_now)
    metadata: JsonObject = Field(default_factory=dict)


class ResearchQuestion(FoundationModel):
    id: NonEmptyText
    project_id: NonEmptyText
    question: NonEmptyText
    rationale: NonEmptyText
    priority: ResearchQuestionPriority = ResearchQuestionPriority.NORMAL
    status: ResearchQuestionStatus = ResearchQuestionStatus.PROPOSED
    acceptance_criteria: list[NonEmptyText] = Field(default_factory=list)
    outcome_summary: str | None = None
    evidence_references: list[NonEmptyText] = Field(default_factory=list)
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    updated_at: UtcTimestamp = Field(default_factory=utc_now)
    metadata: JsonObject = Field(default_factory=dict)

    @model_validator(mode="after")
    def answered_question_has_outcome(self) -> "ResearchQuestion":
        if self.status is ResearchQuestionStatus.ANSWERED and not self.outcome_summary:
            raise ValueError("answered questions require an outcome summary")
        return self


class ResearchMethodologyVersion(FoundationModel):
    id: NonEmptyText
    project_id: NonEmptyText
    version: int = Field(gt=0)
    title: NonEmptyText
    approach: NonEmptyText
    assumptions: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    planned_methods: list[NonEmptyText] = Field(min_length=1)
    review_status: MethodologyReviewStatus = MethodologyReviewStatus.DRAFT
    extension_data: JsonObject = Field(default_factory=dict)
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    created_by: NonEmptyText
    reviewed_at: UtcTimestamp | None = None
    reviewed_by: NonEmptyText | None = None
    metadata: JsonObject = Field(default_factory=dict)

    @field_validator("extension_data")
    @classmethod
    def extension_is_secret_safe(cls, value: JsonObject) -> JsonObject:
        return _reject_secret_like_json_keys(value)

    @model_validator(mode="after")
    def review_metadata_is_consistent(self) -> "ResearchMethodologyVersion":
        reviewed = self.review_status in {MethodologyReviewStatus.APPROVED, MethodologyReviewStatus.REVISION_REQUIRED, MethodologyReviewStatus.SUPERSEDED}
        if reviewed and (self.reviewed_at is None or self.reviewed_by is None):
            raise ValueError("reviewed methodology versions require reviewer and timestamp")
        return self


class ResearchMilestone(FoundationModel):
    id: NonEmptyText
    project_id: NonEmptyText
    title: NonEmptyText
    description: NonEmptyText
    target_date: date | None = None
    status: ResearchMilestoneStatus = ResearchMilestoneStatus.PLANNED
    completed_at: UtcTimestamp | None = None
    completion_evidence_reference: NonEmptyText | None = None
    acceptance_criteria: list[NonEmptyText] = Field(default_factory=list)
    completion_evidence_required: bool = False
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    updated_at: UtcTimestamp = Field(default_factory=utc_now)
    metadata: JsonObject = Field(default_factory=dict)

    @model_validator(mode="after")
    def completion_fields_are_consistent(self) -> "ResearchMilestone":
        if self.status is ResearchMilestoneStatus.COMPLETED and self.completed_at is None:
            raise ValueError("completed milestones require completed_at")
        if self.completion_evidence_required and not self.acceptance_criteria:
            raise ValueError("evidence-required milestones need explicit acceptance criteria")
        return self


class ProjectTaskLink(FoundationModel):
    id: NonEmptyText
    project_id: NonEmptyText
    task_id: NonEmptyText
    relationship_type: NonEmptyText = "supports"
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    created_by: NonEmptyText
    provenance: JsonObject = Field(default_factory=dict)

    @field_validator("provenance")
    @classmethod
    def provenance_is_secret_safe(cls, value: JsonObject) -> JsonObject:
        return _reject_secret_like_json_keys(value)


class QuestionTaskLink(FoundationModel):
    id: NonEmptyText
    question_id: NonEmptyText
    task_id: NonEmptyText
    relationship_type: NonEmptyText = "investigates"
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    created_by: NonEmptyText
    provenance: JsonObject = Field(default_factory=dict)

    @field_validator("provenance")
    @classmethod
    def provenance_is_secret_safe(cls, value: JsonObject) -> JsonObject:
        return _reject_secret_like_json_keys(value)


class MilestoneTaskLink(FoundationModel):
    id: NonEmptyText
    milestone_id: NonEmptyText
    task_id: NonEmptyText
    is_required: bool = True
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    created_by: NonEmptyText
    provenance: JsonObject = Field(default_factory=dict)

    @field_validator("provenance")
    @classmethod
    def provenance_is_secret_safe(cls, value: JsonObject) -> JsonObject:
        return _reject_secret_like_json_keys(value)


class MilestoneDependency(FoundationModel):
    id: NonEmptyText
    milestone_id: NonEmptyText
    depends_on_milestone_id: NonEmptyText
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    created_by: NonEmptyText

    @model_validator(mode="after")
    def distinct_milestones(self) -> "MilestoneDependency":
        if self.milestone_id == self.depends_on_milestone_id:
            raise ValueError("a milestone cannot depend on itself")
        return self


class DatasetRecord(FoundationModel):
    id: NonEmptyText
    title: NonEmptyText
    description: NonEmptyText
    domain: NonEmptyText
    source_reference: NonEmptyText | None = None
    licence: NonEmptyText | None = None
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    created_by: NonEmptyText
    metadata: JsonObject = Field(default_factory=dict)


class DatasetVersion(FoundationModel):
    id: NonEmptyText
    dataset_id: NonEmptyText
    version: NonEmptyText
    manifest_schema_version: int = Field(gt=0)
    manifest_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    manifest_canonicalization: Literal["RFC8785"] = "RFC8785"
    manifest_json: NonEmptyText
    source_reference: NonEmptyText | None = None
    licence: NonEmptyText | None = None
    retrieved_at: UtcTimestamp | None = None
    integrity_status: DatasetIntegrityStatus = DatasetIntegrityStatus.REGISTERED
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    created_by: NonEmptyText
    metadata: JsonObject = Field(default_factory=dict)


class ProjectDatasetLink(FoundationModel):
    id: NonEmptyText
    project_id: NonEmptyText
    dataset_version_id: NonEmptyText
    purpose: NonEmptyText
    relationship_type: NonEmptyText = "input"
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    created_by: NonEmptyText
    provenance: JsonObject = Field(default_factory=dict)

    @field_validator("provenance")
    @classmethod
    def provenance_is_secret_safe(cls, value: JsonObject) -> JsonObject:
        return _reject_secret_like_json_keys(value)


class QuestionDatasetLink(FoundationModel):
    id: NonEmptyText
    question_id: NonEmptyText
    dataset_version_id: NonEmptyText
    purpose: NonEmptyText
    relationship_type: NonEmptyText = "input"
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    created_by: NonEmptyText
    provenance: JsonObject = Field(default_factory=dict)

    @field_validator("provenance")
    @classmethod
    def provenance_is_secret_safe(cls, value: JsonObject) -> JsonObject:
        return _reject_secret_like_json_keys(value)
