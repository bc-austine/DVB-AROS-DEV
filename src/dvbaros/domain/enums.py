"""Constrained enumerations for the Phase 1 Operations Plane foundation."""

from __future__ import annotations

from enum import StrEnum


class SpecialistRole(StrEnum):
    ALGORITHM_RESEARCHER = "algorithm_researcher"
    COMPILER_ENGINEER = "compiler_engineer"
    DATA_SCIENTIST = "data_scientist"
    VERIFICATION_ENGINEER = "verification_engineer"
    RESEARCH_ANALYST = "research_analyst"
    PERFORMANCE_ENGINEER = "performance_engineer"


class SpecialistStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    PAUSED = "paused"
    RETIRED = "retired"


class ProviderStatus(StrEnum):
    UNKNOWN = "unknown"
    ACTIVE = "active"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"


class ModelAssignmentStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    RETIRED = "retired"


class TaskStatus(StrEnum):
    DRAFT = "draft"
    READY = "ready"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    VALIDATING = "validating"
    READY_FOR_REVIEW = "ready_for_review"
    REVISION_REQUIRED = "revision_required"
    APPROVED = "approved"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ExecutionStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    BLOCKED = "blocked"
    FAILED = "failed"
    INTERRUPTED = "interrupted"
    CANCELLED = "cancelled"


class TaskPriority(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class DependencyKind(StrEnum):
    HARD = "hard"
    SOFT = "soft"
    INFORMATIONAL = "informational"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class ApprovalDecision(StrEnum):
    APPROVED = "approved"
    DENIED = "denied"


class GatedActionType(StrEnum):
    COMPETITION_SUBMISSION = "competition_submission"
    PAID_SPENDING = "paid_spending"
    EXTERNAL_PUBLICATION = "external_publication"
    PROTECTED_BASELINE_CHANGE = "protected_baseline_change"
    PRODUCTION_DEPLOYMENT = "production_deployment"
    DESTRUCTIVE_DATA_OPERATION = "destructive_data_operation"
    GITHUB_MERGE = "github_merge"
    PROVIDER_POLICY_CHANGE = "provider_policy_change"
    # Additive for the Phases 2-8 local MVP: running an operational task requires
    # a recorded Project Director decision. This is not an external side effect.
    OPERATIONAL_TASK_EXECUTION = "operational_task_execution"
    RESEARCH_PROJECT_ACTIVATION = "research_project_activation"
    RESEARCH_PROJECT_SCOPE_CHANGE = "research_project_scope_change"
    RESEARCH_PROJECT_COMPLETION = "research_project_completion"
    RESEARCH_METHODOLOGY_APPROVAL = "research_methodology_approval"
    MILESTONE_COMPLETION_EXCEPTION = "milestone_completion_exception"
    EXPERIMENT_EXECUTION = "experiment_execution"
    EXPERIMENT_ARCHIVAL = "experiment_archival"


class EvidenceStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"


class RetryAction(StrEnum):
    RETRY = "retry"
    FALLBACK = "fallback"
    TERMINAL = "terminal"


class HealthStatus(StrEnum):
    UNKNOWN = "unknown"
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"


class QuotaStatus(StrEnum):
    UNAVAILABLE = "unavailable"
    AVAILABLE = "available"
    ESTIMATED = "estimated"
    WARNING = "warning"
    EXHAUSTED = "exhausted"


class HandoverStatus(StrEnum):
    DRAFT = "draft"
    VALID = "valid"
    INVALID = "invalid"
    SUPERSEDED = "superseded"


class ExperimentStatus(StrEnum):
    PLANNED = "planned"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class VerificationStatus(StrEnum):
    NOT_REVIEWED = "not_reviewed"
    PENDING_REVIEW = "pending_review"
    ACCEPTED = "accepted"
    REVISION_REQUIRED = "revision_required"
    ESCALATED = "escalated"


class EnvironmentKind(StrEnum):
    LOCAL = "local"
    KAGGLE = "kaggle"
    COLAB = "colab"
    GITHUB_ACTIONS = "github_actions"
    OTHER = "other"


class EnvironmentStatus(StrEnum):
    UNKNOWN = "unknown"
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    RESERVED = "reserved"


class AcceleratorType(StrEnum):
    NONE = "none"
    CPU = "cpu"
    GPU = "gpu"
    TPU = "tpu"
    UNKNOWN = "unknown"


class ComputeJobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class CheckpointStatus(StrEnum):
    CREATED = "created"
    RESTORED = "restored"
    INVALID = "invalid"
    EXPIRED = "expired"


class AuditActorType(StrEnum):
    PROJECT_DIRECTOR = "project_director"
    TECHNICAL_LEAD = "technical_lead"
    CODING_AGENT = "coding_agent"
    SYSTEM = "system"
    PROVIDER = "provider"
    UNKNOWN = "unknown"


class AuditEventType(StrEnum):
    TASK_CREATED = "task.created"
    TASK_UPDATED = "task.updated"
    APPROVAL_REQUEST_CREATED = "approval.request_created"
    APPROVAL_DECISION_RECORDED = "approval.decision_recorded"
    APPROVAL_DECISION_REJECTED = "approval.decision_rejected"
    GATED_ACTION_ALLOWED = "gated_action.allowed"
    GATED_ACTION_DENIED = "gated_action.denied"
    CONFIGURATION_CHANGED = "configuration.changed"
    SYSTEM_EVENT = "system.event"
    # Additive for the Phases 2-8 local MVP.
    TASK_TRANSITIONED = "task.transitioned"
    TASK_DISPATCHED = "task.dispatched"
    DEPENDENCIES_CHECKED = "task.dependencies_checked"
    EVIDENCE_RECORDED = "evidence.recorded"
    COMPUTE_TARGET_SELECTED = "compute.target_selected"
    CHECKPOINT_RECORDED = "checkpoint.recorded"
    CHECKPOINT_RESTORED = "checkpoint.restored"
    HANDOVER_RECORDED = "handover.recorded"
    RESEARCH_PROJECT_CREATED = "research_project.created"
    RESEARCH_PROJECT_TRANSITIONED = "research_project.transitioned"
    RESEARCH_PROJECT_SCOPE_CHANGED = "research_project.scope_changed"
    RESEARCH_OBJECTIVE_CREATED = "research_objective.created"
    RESEARCH_QUESTION_CREATED = "research_question.created"
    RESEARCH_QUESTION_TRANSITIONED = "research_question.transitioned"
    RESEARCH_METHODOLOGY_CREATED = "research_methodology.created"
    RESEARCH_METHODOLOGY_REVIEWED = "research_methodology.reviewed"
    RESEARCH_MILESTONE_CREATED = "research_milestone.created"
    RESEARCH_MILESTONE_TRANSITIONED = "research_milestone.transitioned"
    RESEARCH_MILESTONE_DEPENDENCY_ADDED = "research_milestone.dependency_added"
    RESEARCH_MILESTONE_TASK_LINKED = "research_milestone.task_linked"
    RESEARCH_PROJECT_TASK_LINKED = "research_project.task_linked"
    RESEARCH_QUESTION_TASK_LINKED = "research_question.task_linked"
    PROJECT_DATASET_LINKED = "research_project.dataset_linked"
    QUESTION_DATASET_LINKED = "research_question.dataset_linked"
    DATASET_RECORD_CREATED = "dataset.record_created"
    DATASET_VERSION_REGISTERED = "dataset.version_registered"
    DATASET_INTEGRITY_CHECKED = "dataset.integrity_checked"
    EXPERIMENT_CREATED = "experiment.created"
    EXPERIMENT_TRANSITIONED = "experiment.transitioned"
    EXPERIMENT_ARCHIVED = "experiment.archived"
    EXPERIMENT_UPDATED = "experiment.updated"
    EXPERIMENT_EVIDENCE_RECORDED = "experiment.evidence_recorded"


class ResearchProjectStatus(StrEnum):
    DRAFT = "draft"
    PLANNING = "planning"
    ACTIVE = "active"
    ON_HOLD = "on_hold"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    ARCHIVED = "archived"


class ResearchObjectiveStatus(StrEnum):
    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    DEFERRED = "deferred"
    CANCELLED = "cancelled"


class ResearchQuestionStatus(StrEnum):
    PROPOSED = "proposed"
    ACTIVE = "active"
    ANSWERED = "answered"
    NEEDS_REVISION = "needs_revision"
    DEFERRED = "deferred"
    CLOSED = "closed"


class ResearchQuestionPriority(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


class MethodologyReviewStatus(StrEnum):
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    REVISION_REQUIRED = "revision_required"
    SUPERSEDED = "superseded"


class ResearchMilestoneStatus(StrEnum):
    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class DatasetIntegrityStatus(StrEnum):
    REGISTERED = "registered"
    LOCALLY_PRESENT = "locally_present"
    INTEGRITY_VERIFIED = "integrity_verified"
    SOURCE_AUTHENTICATED = "source_authenticated"
