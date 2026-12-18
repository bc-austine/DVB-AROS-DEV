"""Domain validation tests: no provider calls, no network, no credentials."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from dvbaros.domain.enums import (
    AcceleratorType,
    ApprovalDecision,
    AuditActorType,
    AuditEventType,
    EnvironmentKind,
    GatedActionType,
    HealthStatus,
    VerificationStatus,
)
from dvbaros.domain.models import (
    ApprovalDecisionRecord,
    ApprovalRequest,
    AuditEvent,
    CapabilityProfile,
    Checkpoint,
    ComputeJob,
    ExperimentResult,
    ExperimentSpecification,
    HandoverPackage,
    ModelAssignment,
    ModelProviderConfig,
    OperationalEnvironment,
    ProviderHealthEvent,
    ResolvedEnvironmentSnapshot,
    Specialist,
    Task,
    TaskDependency,
    WorkloadDependencySpecification,
)

FIXED = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


def sample_models() -> list[object]:
    profile = CapabilityProfile(
        id="profile-1", python_version="3.11", accelerator=AcceleratorType.NONE
    )
    return [
        Specialist(id="sp-1", role="verification_engineer", display_name="Verifier", instructions="Verify work"),
        ModelProviderConfig(id="provider-1", name="Local mock", credential_env_var="MOCK_API_KEY"),
        ModelAssignment(id="assignment-1", specialist_id="sp-1", provider_id="provider-1", model_name="mock-model"),
        Task(id="task-1", title=" foundation ", description="Build local foundation"),
        TaskDependency(id="dep-1", task_id="task-1", depends_on_task_id="task-0"),
        ApprovalRequest(
            id="approval-1",
            action_type=GatedActionType.GITHUB_MERGE,
            action_reference="pr-1",
            requested_by="agent-1",
            reason="Review requested",
        ),
        ApprovalDecisionRecord(
            id="decision-1",
            request_id="approval-1",
            decision=ApprovalDecision.APPROVED,
            decided_by="director",
            reason="Approved after review",
        ),
        ProviderHealthEvent(
            id="health-1", provider_id="provider-1", health_status=HealthStatus.HEALTHY
        ),
        HandoverPackage(
            id="handover-1",
            task_id="task-1",
            from_specialist_id="sp-1",
            to_specialist_id="sp-2",
            summary="Context transferred",
        ),
        ExperimentSpecification(
            id="experiment-1",
            objective="Test local schema",
            code_commit="abc123",
            dataset_reference="local-fixture",
            dataset_version="v1",
            dependency_specification_reference="requirements.lock",
            environment_id="env-1",
        ),
        ExperimentResult(
            id="result-1",
            experiment_id="experiment-1",
            status="completed",
            started_at=FIXED,
            evidence_locations=["tests/unit/test_models.py"],
        ),
        OperationalEnvironment(
            id="env-1", name="Local", kind=EnvironmentKind.LOCAL, capability_profile=profile
        ),
        WorkloadDependencySpecification(
            id="workload-1", name="Local tests", python_version_constraint=">=3.11"
        ),
        ResolvedEnvironmentSnapshot(
            id="snapshot-1",
            workload_dependency_id="workload-1",
            environment_id="env-1",
            python_version="3.13",
            compatible=True,
        ),
        ComputeJob(id="job-1", task_id="task-1", environment_id="env-1"),
        Checkpoint(
            id="checkpoint-1",
            job_id="job-1",
            task_id="task-1",
            location="./checkpoints/job-1.json",
            code_commit="abc123",
        ),
        AuditEvent(
            id="audit-1",
            event_type=AuditEventType.SYSTEM_EVENT,
            actor_id="system",
            actor_type=AuditActorType.SYSTEM,
            entity_type="system",
            entity_id="startup",
        ),
    ]


@pytest.mark.parametrize("model", sample_models(), ids=lambda model: type(model).__name__)
def test_models_round_trip_through_json(model: object) -> None:
    model_type = type(model)
    encoded = model.to_json()  # type: ignore[attr-defined]
    decoded = model_type.model_validate_json(encoded)
    assert decoded == model


def test_invalid_enum_and_blank_identifier_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Task(id="", title="Invalid", description="Blank id")
    with pytest.raises(ValidationError):
        Task(id="task-2", title="Invalid", description="Bad status", status="not-a-status")


def test_naive_and_malformed_timestamps_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Task(
            id="task-3",
            title="Naive timestamp",
            description="No timezone",
            created_at=datetime(2026, 12, 17, 12, 0),
        )
    with pytest.raises(ValidationError):
        Task(
            id="task-4",
            title="Malformed timestamp",
            description="Not ISO 8601",
            created_at="17/12/2026",
        )


def test_iso_string_timestamps_are_normalised_to_utc() -> None:
    task = Task(
        id="task-5",
        title="String timestamp",
        description="Offset is normalised",
        created_at="2026-12-17T13:00:00+01:00",
        updated_at=FIXED,
    )
    assert task.created_at == FIXED


def test_secret_like_metadata_keys_are_rejected() -> None:
    with pytest.raises(ValidationError):
        AuditEvent(
            id="audit-secret",
            event_type=AuditEventType.SYSTEM_EVENT,
            actor_id="system",
            entity_type="system",
            entity_id="startup",
            metadata={"api_key": "placeholder-should-not-be-present"},
        )


@pytest.mark.parametrize(
    "bad_key",
    ["api_key", "API-Key", "apiKey", "access_key", "ACCESS-KEY", "accessKey", "access_token", "client_secret", "password", "private_key", "authorization", "credential"],
)
def test_secret_like_keys_are_rejected_recursively(bad_key: str) -> None:
    with pytest.raises(ValidationError):
        AuditEvent(
            id="audit-nested-secret",
            event_type=AuditEventType.SYSTEM_EVENT,
            actor_id="system",
            entity_type="system",
            entity_id="startup",
            metadata={"nested": {"level2": [{bad_key: "placeholder-value"}]}},
        )


def test_secret_like_keys_in_configuration_and_metrics_are_rejected() -> None:
    with pytest.raises(ValidationError):
        ExperimentSpecification(
            id="experiment-secret-config",
            objective="Test",
            code_commit="abc123",
            dataset_reference="local-fixture",
            dataset_version="v1",
            dependency_specification_reference="requirements.lock",
            environment_id="env-1",
            configuration={"outer": {"access_key": "placeholder-value"}},
        )
    with pytest.raises(ValidationError) as exc_info:
        ExperimentResult(
            id="result-secret-metrics",
            experiment_id="experiment-1",
            status="completed",
            started_at=FIXED,
            metrics={"client_secret": "placeholder-value"},
        )
    message = str(exc_info.value)
    assert "JSON object keys must not identify secret values" in message
    assert "client_secret" not in message
    assert "placeholder-value" not in message

    # access_key variant must also be rejected in metrics (scalar value isolates key validator)
    with pytest.raises(ValidationError):
        ExperimentResult(
            id="result-secret-metrics2",
            experiment_id="experiment-1",
            status="completed",
            started_at=FIXED,
            metrics={"accessKey": 1},
        )


def test_valid_metrics_are_preserved() -> None:
    result = ExperimentResult(
        id="result-valid-metrics",
        experiment_id="experiment-1",
        status="completed",
        started_at=FIXED,
        metrics={"accuracy": 0.91, "notes": "local deterministic fixture"},
    )
    assert result.metrics == {"accuracy": 0.91, "notes": "local deterministic fixture"}


def test_valid_nested_configuration_and_metadata_are_preserved() -> None:
    config = {
        "learning_rate": 0.01,
        "layers": [{"units": 64, "activation": "relu"}],
        "credential_env_var": "MOCK_API_KEY",
        "packages": {"numpy": "1.0"},
    }
    spec = ExperimentSpecification(
        id="experiment-valid-config",
        objective="Test",
        code_commit="abc123",
        dataset_reference="local-fixture",
        dataset_version="v1",
        dependency_specification_reference="requirements.lock",
        environment_id="env-1",
        configuration=config,
        metadata={"review": {"notes": ["ok"]}},
    )
    assert spec.configuration == config
    assert spec.metadata == {"review": {"notes": ["ok"]}}


def test_environment_and_dependency_metadata_are_validated_without_provisioning() -> None:
    with pytest.raises(ValidationError):
        CapabilityProfile(
            id="profile-2",
            python_version="3.11",
            accelerator=AcceleratorType.GPU,
            memory_mb=0,
        )

    with pytest.raises(ValidationError):
        WorkloadDependencySpecification(
            id="workload-2", name="Invalid", python_version_constraint=">=3.11", packages=[""]
        )
    with pytest.raises(ValidationError):
        ResolvedEnvironmentSnapshot(
            id="snapshot-2",
            workload_dependency_id="workload-1",
            environment_id="env-1",
            python_version="3.11",
            compatible="yes",
        )


def test_cross_field_validation() -> None:
    with pytest.raises(ValidationError):
        TaskDependency(id="dep-self", task_id="task-1", depends_on_task_id="task-1")
    with pytest.raises(ValidationError):
        HandoverPackage(
            id="handover-self",
            task_id="task-1",
            from_specialist_id="sp-1",
            to_specialist_id="sp-1",
            summary="Not a handover",
        )
    with pytest.raises(ValidationError):
        ApprovalRequest(
            id="approval-expired",
            action_type=GatedActionType.PAID_SPENDING,
            action_reference="purchase-1",
            requested_by="agent-1",
            reason="Invalid expiry",
            created_at=FIXED,
            expires_at=FIXED,
        )
    with pytest.raises(ValidationError):
        ExperimentResult(
            id="result-reviewed",
            experiment_id="experiment-1",
            status="completed",
            started_at=FIXED,
            verification_status=VerificationStatus.ACCEPTED,
        )
    with pytest.raises(ValidationError):
        ComputeJob(id="job-bad", task_id="task-1", environment_id="env-1", retry_count=-1)
