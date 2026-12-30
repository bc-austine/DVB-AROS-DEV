"""Validated domain models for the Phase 1 Operations Plane foundation.

The models intentionally describe state and evidence only. They contain no live
provider clients, credentials or external side effects.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Annotated, Any

from pydantic import (
    BeforeValidator,
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    StrictBool,
    StringConstraints,
    field_validator,
    model_validator,
)

from dvbaros.domain.enums import (
    AcceleratorType,
    ApprovalDecision,
    ApprovalStatus,
    AuditActorType,
    AuditEventType,
    CheckpointStatus,
    ComputeJobStatus,
    DependencyKind,
    EnvironmentKind,
    EnvironmentStatus,
    EvidenceStatus,
    ExecutionStatus,
    ExperimentStatus,
    GatedActionType,
    HandoverStatus,
    HealthStatus,
    ModelAssignmentStatus,
    ProviderStatus,
    QuotaStatus,
    SpecialistRole,
    SpecialistStatus,
    TaskPriority,
    TaskStatus,
    VerificationStatus,
)

NonEmptyText = Annotated[str, StringConstraints(min_length=1, strip_whitespace=True)]
JsonObject = dict[str, Any]
NonNegativeFloat = Annotated[float, Field(ge=0)]


def _to_utc(value: datetime | str) -> datetime:
    """Normalise an ISO 8601 string or datetime to an aware UTC datetime."""
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("timestamp must not be empty")
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("timestamp must be an ISO 8601 datetime") from exc
    elif isinstance(value, datetime):
        parsed = value
    else:
        raise ValueError("timestamp must be a datetime or ISO 8601 string")
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include a timezone")
    return parsed.astimezone(timezone.utc)


UtcTimestamp = Annotated[datetime, BeforeValidator(_to_utc)]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


_SECRET_LIKE_KEY_MARKERS = (
    "secret",
    "token",
    "password",
    "passwd",
    "api_key",
    "apikey",
    "access_key",
    "accesskey",
    "credential",
    "private_key",
    "authorization",
    "access_token",
    "client_secret",
)

# Explicitly allowed typed/nested configuration keys that contain a marker word
# but only reference an environment variable or package/version mapping.
_ALLOWED_SECRET_LIKE_KEY_NAMES = {
    "credential_env_var",
}


def _normalise_secret_key(key: str) -> str:
    """Normalise key spellings (case, separators, camelCase) for matching."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", key)
    return re.sub(r"[^a-z0-9]+", "_", spaced.lower()).strip("_")


def _is_secret_like_key_name(key: str) -> bool:
    normalised = _normalise_secret_key(key)
    if not normalised:
        return False
    if normalised in _ALLOWED_SECRET_LIKE_KEY_NAMES:
        return False
    segments = [s for s in normalised.split("_") if s]
    compact = "".join(segments)
    for marker in _SECRET_LIKE_KEY_MARKERS:
        marker_norm = _normalise_secret_key(marker)
        marker_segments = [s for s in marker_norm.split("_") if s]
        marker_compact = "".join(marker_segments)
        if not marker_segments:
            continue
        if len(marker_segments) <= len(segments):
            for i in range(len(segments) - len(marker_segments) + 1):
                if segments[i : i + len(marker_segments)] == marker_segments:
                    return True
        if compact == marker_compact:
            return True
    return False


def _contains_secret_like_key(value: Any) -> bool:
    """Recursively detect secret-like key names in JSON-like structures."""
    if isinstance(value, dict):
        for key, nested in value.items():
            if isinstance(key, str) and _is_secret_like_key_name(key):
                return True
            if _contains_secret_like_key(nested):
                return True
        return False
    if isinstance(value, list):
        return any(_contains_secret_like_key(item) for item in value)
    return False


def _reject_secret_like_json_keys(value: dict[str, Any]) -> dict[str, Any]:
    if _contains_secret_like_key(value):
        # Do not echo the key/value; reject generically.
        raise ValueError("JSON object keys must not identify secret values")
    return value


class FoundationModel(BaseModel):
    """Common validation rules for every persisted domain record."""

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        str_strip_whitespace=True,
        hide_input_in_errors=True,
    )

    @field_validator("metadata", "configuration", "metrics", check_fields=False)
    @classmethod
    def reject_secret_like_json_keys(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _reject_secret_like_json_keys(value)

    def to_json(self) -> str:
        return self.model_dump_json()


class Specialist(FoundationModel):
    id: NonEmptyText
    role: SpecialistRole
    display_name: NonEmptyText
    instructions: NonEmptyText
    status: SpecialistStatus = SpecialistStatus.DRAFT
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    metadata: JsonObject = Field(default_factory=dict)


class ModelProviderConfig(FoundationModel):
    """Provider metadata only; credentials are referenced by environment name."""

    id: NonEmptyText
    name: NonEmptyText
    credential_env_var: NonEmptyText | None = None
    status: ProviderStatus = ProviderStatus.UNKNOWN
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    metadata: JsonObject = Field(default_factory=dict)

    @field_validator("credential_env_var")
    @classmethod
    def validate_env_var_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.isidentifier():
            raise ValueError("credential_env_var must be an environment variable name")
        return value


class ModelAssignment(FoundationModel):
    id: NonEmptyText
    specialist_id: NonEmptyText
    provider_id: NonEmptyText
    model_name: NonEmptyText
    status: ModelAssignmentStatus = ModelAssignmentStatus.DRAFT
    assigned_at: UtcTimestamp = Field(default_factory=utc_now)
    metadata: JsonObject = Field(default_factory=dict)


class Task(FoundationModel):
    id: NonEmptyText
    title: NonEmptyText
    description: NonEmptyText
    status: TaskStatus = TaskStatus.DRAFT
    priority: TaskPriority = TaskPriority.NORMAL
    owner_specialist_id: NonEmptyText | None = None
    acceptance_criteria: list[NonEmptyText] = Field(default_factory=list)
    code_commit: NonEmptyText | None = None
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    updated_at: UtcTimestamp = Field(default_factory=utc_now)
    metadata: JsonObject = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_timestamps(self) -> Task:
        if self.updated_at < self.created_at:
            raise ValueError("updated_at must not precede created_at")
        return self


class TaskDependency(FoundationModel):
    id: NonEmptyText
    task_id: NonEmptyText
    depends_on_task_id: NonEmptyText
    kind: DependencyKind = DependencyKind.HARD
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    metadata: JsonObject = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_not_self_dependency(self) -> TaskDependency:
        if self.task_id == self.depends_on_task_id:
            raise ValueError("a task cannot depend on itself")
        return self


class ApprovalRequest(FoundationModel):
    id: NonEmptyText
    action_type: GatedActionType
    action_reference: NonEmptyText
    requested_by: NonEmptyText
    reason: NonEmptyText
    status: ApprovalStatus = ApprovalStatus.PENDING
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    expires_at: UtcTimestamp | None = None
    metadata: JsonObject = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_expiry(self) -> ApprovalRequest:
        if self.expires_at is not None and self.expires_at <= self.created_at:
            raise ValueError("expires_at must be later than created_at")
        return self


class ApprovalDecisionRecord(FoundationModel):
    id: NonEmptyText
    request_id: NonEmptyText
    decision: ApprovalDecision
    decided_by: NonEmptyText
    reason: NonEmptyText
    decided_at: UtcTimestamp = Field(default_factory=utc_now)
    metadata: JsonObject = Field(default_factory=dict)


class ProviderHealthEvent(FoundationModel):
    id: NonEmptyText
    provider_id: NonEmptyText
    observed_at: UtcTimestamp = Field(default_factory=utc_now)
    health_status: HealthStatus = HealthStatus.UNKNOWN
    quota_status: QuotaStatus = QuotaStatus.UNAVAILABLE
    provider_reported_value: NonNegativeFloat | None = None
    evidence_reference: NonEmptyText | None = None
    message: NonEmptyText | None = None
    metadata: JsonObject = Field(default_factory=dict)


class HandoverPackage(FoundationModel):
    id: NonEmptyText
    task_id: NonEmptyText
    from_specialist_id: NonEmptyText
    to_specialist_id: NonEmptyText
    status: HandoverStatus = HandoverStatus.DRAFT
    summary: NonEmptyText
    context_reference: NonEmptyText | None = None
    checkpoint_ids: list[NonEmptyText] = Field(default_factory=list)
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    metadata: JsonObject = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_distinct_specialists(self) -> HandoverPackage:
        if self.from_specialist_id == self.to_specialist_id:
            raise ValueError("handover requires distinct source and target specialists")
        return self


class ExperimentSpecification(FoundationModel):
    id: NonEmptyText
    objective: NonEmptyText
    code_commit: NonEmptyText
    dataset_reference: NonEmptyText
    dataset_version_id: NonEmptyText | None = None
    dataset_version: NonEmptyText
    dataset_hash: NonEmptyText | None = None
    dependency_specification_reference: NonEmptyText
    environment_id: NonEmptyText
    seed: int | None = None
    configuration: JsonObject = Field(default_factory=dict)
    status: ExperimentStatus = ExperimentStatus.PLANNED
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    metadata: JsonObject = Field(default_factory=dict)


class ExperimentResult(FoundationModel):
    id: NonEmptyText
    experiment_id: NonEmptyText
    status: ExperimentStatus
    metrics: dict[str, int | float | str] = Field(default_factory=dict)
    evidence_locations: list[NonEmptyText] = Field(default_factory=list)
    started_at: UtcTimestamp
    ended_at: UtcTimestamp | None = None
    verification_status: VerificationStatus = VerificationStatus.NOT_REVIEWED
    verified_by: NonEmptyText | None = None
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    metadata: JsonObject = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_time_window(self) -> ExperimentResult:
        if self.ended_at is not None and self.ended_at < self.started_at:
            raise ValueError("ended_at must not precede started_at")
        if self.verification_status in {
            VerificationStatus.ACCEPTED,
            VerificationStatus.REVISION_REQUIRED,
            VerificationStatus.ESCALATED,
        } and not self.verified_by:
            raise ValueError("verified_by is required for a reviewed result")
        return self


class CapabilityProfile(FoundationModel):
    id: NonEmptyText
    python_version: NonEmptyText
    dependency_lock_reference: NonEmptyText | None = None
    accelerator: AcceleratorType = AcceleratorType.UNKNOWN
    memory_mb: PositiveInt | None = None
    system_libraries: list[NonEmptyText] = Field(default_factory=list)
    restrictions: list[NonEmptyText] = Field(default_factory=list)
    metadata: JsonObject = Field(default_factory=dict)


class OperationalEnvironment(FoundationModel):
    id: NonEmptyText
    name: NonEmptyText
    kind: EnvironmentKind
    status: EnvironmentStatus = EnvironmentStatus.UNKNOWN
    capability_profile: CapabilityProfile
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    metadata: JsonObject = Field(default_factory=dict)


class WorkloadDependencySpecification(FoundationModel):
    id: NonEmptyText
    name: NonEmptyText
    python_version_constraint: NonEmptyText
    packages: list[NonEmptyText] = Field(default_factory=list)
    system_libraries: list[NonEmptyText] = Field(default_factory=list)
    external_binaries: list[NonEmptyText] = Field(default_factory=list)
    model_artifacts: list[NonEmptyText] = Field(default_factory=list)
    hardware_requirements: list[NonEmptyText] = Field(default_factory=list)
    platform_restrictions: list[NonEmptyText] = Field(default_factory=list)
    setup_instructions_reference: NonEmptyText | None = None
    metadata: JsonObject = Field(default_factory=dict)


class ResolvedEnvironmentSnapshot(FoundationModel):
    id: NonEmptyText
    workload_dependency_id: NonEmptyText
    environment_id: NonEmptyText
    resolved_at: UtcTimestamp = Field(default_factory=utc_now)
    python_version: NonEmptyText
    installed_packages: dict[NonEmptyText, NonEmptyText] = Field(default_factory=dict)
    system_libraries: list[NonEmptyText] = Field(default_factory=list)
    external_binaries: list[NonEmptyText] = Field(default_factory=list)
    compatible: StrictBool
    notes: NonEmptyText | None = None
    metadata: JsonObject = Field(default_factory=dict)


class ComputeJob(FoundationModel):
    id: NonEmptyText
    task_id: NonEmptyText
    environment_id: NonEmptyText
    experiment_id: NonEmptyText | None = None
    status: ComputeJobStatus = ComputeJobStatus.QUEUED
    retry_count: int = Field(default=0, ge=0)
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    started_at: UtcTimestamp | None = None
    ended_at: UtcTimestamp | None = None
    command_reference: NonEmptyText | None = None
    metadata: JsonObject = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_time_window(self) -> ComputeJob:
        if self.started_at is not None and self.started_at < self.created_at:
            raise ValueError("started_at must not precede created_at")
        if self.ended_at is not None:
            if self.started_at is None:
                raise ValueError("ended_at requires started_at")
            if self.ended_at < self.started_at:
                raise ValueError("ended_at must not precede started_at")
        return self


class Checkpoint(FoundationModel):
    id: NonEmptyText
    job_id: NonEmptyText
    task_id: NonEmptyText
    status: CheckpointStatus = CheckpointStatus.CREATED
    location: NonEmptyText
    code_commit: NonEmptyText
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    metadata: JsonObject = Field(default_factory=dict)


class EvidenceRecord(FoundationModel):
    """Non-secret evidence about a locally executed check or dry-run decision.

    Raw command output is deliberately not stored. A digest and exit code are
    sufficient for verification without risking secret leakage through logs.
    """

    id: NonEmptyText
    task_id: NonEmptyText
    evidence_type: NonEmptyText
    status: EvidenceStatus
    command: NonEmptyText
    exit_code: int
    output_digest: NonEmptyText
    artefact_reference: NonEmptyText | None = None
    captured_at: UtcTimestamp = Field(default_factory=utc_now)
    metadata: JsonObject = Field(default_factory=dict)


class AuditEvent(FoundationModel):
    id: NonEmptyText
    occurred_at: UtcTimestamp = Field(default_factory=utc_now)
    event_type: AuditEventType
    actor_id: NonEmptyText
    actor_type: AuditActorType = AuditActorType.UNKNOWN
    entity_type: NonEmptyText
    entity_id: NonEmptyText
    metadata: JsonObject = Field(default_factory=dict)
    correlation_id: NonEmptyText | None = None


class ExecutionReport(FoundationModel):
    """Machine-readable, evidence-linked outcome of one coding-agent execution."""

    execution_id: NonEmptyText
    task_id: NonEmptyText
    status: ExecutionStatus
    started_at: UtcTimestamp
    finished_at: UtcTimestamp | None = None
    summary: NonEmptyText
    agent_exit_code: int | None = None
    opencode_session_id: NonEmptyText | None = None
    opencode_event_count: int = Field(default=0, ge=0)
    opencode_tool_call_count: int = Field(default=0, ge=0)
    changed_files: list[NonEmptyText] = Field(default_factory=list)
    tests_executed: list[NonEmptyText] = Field(default_factory=list)
    blockers: list[NonEmptyText] = Field(default_factory=list)
    failure_reason: NonEmptyText | None = None
    base_commit: NonEmptyText
    head_commit: NonEmptyText | None = None
    branch: NonEmptyText
    github_run_id: NonEmptyText | None = None
    github_run_attempt: PositiveInt | None = None
    checkpoint_id: NonEmptyText | None = None
    checkpoint_reference: NonEmptyText | None = None
    checkpoint_durable: StrictBool = False
    pull_request_url: NonEmptyText | None = None

    @model_validator(mode="after")
    def validate_execution_outcome(self) -> ExecutionReport:
        if self.finished_at is not None and self.finished_at < self.started_at:
            raise ValueError("finished_at must not precede started_at")
        if self.status is ExecutionStatus.COMPLETED:
            if self.finished_at is None:
                raise ValueError("completed execution requires finished_at")
            if self.agent_exit_code != 0:
                raise ValueError("completed execution requires agent_exit_code 0")
        if self.status is ExecutionStatus.BLOCKED and not self.blockers:
            raise ValueError("blocked execution requires at least one blocker")
        if self.checkpoint_reference is not None and self.checkpoint_id is None:
            raise ValueError("checkpoint_reference requires checkpoint_id")
        if self.checkpoint_durable and self.checkpoint_reference is None:
            raise ValueError("durable checkpoint requires a checkpoint reference")
        return self
