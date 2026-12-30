"""Approval-gated experiment lifecycle and dataset binding tests."""
from datetime import datetime,timezone
import pytest
from dvbaros.domain.enums import ApprovalDecision,ExperimentStatus,GatedActionType,VerificationStatus
from dvbaros.domain.models import ExperimentSpecification
from dvbaros.domain.research_project import DatasetRecord,DatasetVersion
from dvbaros.domain.experiment import ExperimentLifecycleError
from dvbaros.persistence.research_asset_repositories import DatasetRecordRepository,DatasetVersionRepository
from dvbaros.persistence.experiment_repository import ExperimentRepository
from dvbaros.persistence.errors import ImmutableExperimentFieldError
from dvbaros.services.approval_service import ApprovalDeniedError
from dvbaros.services.experiment_registry import ExperimentRegistryService
NOW=datetime(2026,12,29,12,0,tzinfo=timezone.utc)
DIGEST="a"*64

def _service(h):
    records=DatasetRecordRepository(h.database);versions=DatasetVersionRepository(h.database)
    records.add(DatasetRecord(id="dataset-1",title="Dataset",description="Offline test",domain="computing",created_by="director",created_at=NOW))
    versions.add(DatasetVersion(id="dv-1",dataset_id="dataset-1",version="1",manifest_schema_version=1,manifest_digest=DIGEST,manifest_json='{"schema_version":1}',created_by="director",created_at=NOW))
    return ExperimentRegistryService(h.database,dataset_versions=versions,approvals=h.approvals,audit=h.audit,clock=lambda:NOW)

def _spec():
    return ExperimentSpecification(id="exp-1",objective="Evaluate baseline",code_commit="abc123",dataset_reference="dataset-1",dataset_version_id="dv-1",dataset_version="1",dataset_hash=DIGEST,dependency_specification_reference="requirements.lock",environment_id="local-cpu",created_at=NOW)

def test_experiment_execution_requires_approval_and_history_is_archived_not_deleted(mvp_harness,test_director_principal):
    service=_service(mvp_harness);created=service.create(_spec(),actor_id="director")
    with pytest.raises(ApprovalDeniedError):
        service.transition(created.specification.id,ExperimentStatus.RUNNING,actor_id="director",reason="start")
    from dvbaros.domain.enums import AuditEventType
    assert any(event.event_type is AuditEventType.GATED_ACTION_DENIED and event.entity_id == "exp-1" for event in mvp_harness.audit.list_recent(limit=20))
    request=mvp_harness.approvals.create_request(action_type=GatedActionType.EXPERIMENT_EXECUTION,action_reference="exp-1",requested_by="director",reason="approved local experiment")
    mvp_harness.approvals.record_decision(request_id=request.id,decision=ApprovalDecision.APPROVED,principal=test_director_principal,reason="test-only approval")
    running=service.transition("exp-1",ExperimentStatus.RUNNING,actor_id="director",reason="approved start",request_id=request.id)
    assert running.started_at==NOW
    service.record_evidence("exp-1",actor_id="director",metrics={"accuracy":0.9},evidence_locations=["evidence://local/result"],metadata={"review_note":"offline"})
    completed=service.transition("exp-1",ExperimentStatus.COMPLETED,actor_id="director",reason="run completed")
    assert completed.specification.status is ExperimentStatus.COMPLETED
    with pytest.raises(ApprovalDeniedError):
        service.archive("exp-1",actor_id="director",reason="retained for audit",request_id="missing-approval")
    archive_request=mvp_harness.approvals.create_request(action_type=GatedActionType.EXPERIMENT_ARCHIVAL,action_reference="exp-1",requested_by="director",reason="archive terminal experiment")
    mvp_harness.approvals.record_decision(request_id=archive_request.id,decision=ApprovalDecision.APPROVED,principal=test_director_principal,reason="test-only archival approval")
    archived=service.archive("exp-1",actor_id="director",reason="retained for audit",request_id=archive_request.id)
    assert archived.archived_by=="director"
    assert service.get_or_raise("exp-1").archived_at is not None
    assert service.repository.get_result("exp-1") is not None
    with pytest.raises(ImmutableExperimentFieldError):
        service.record_evidence("exp-1",actor_id="director",metrics={"accuracy":0.91})

def test_experiment_requires_registered_dataset_version_and_matching_digest(mvp_harness):
    service=_service(mvp_harness)
    with pytest.raises(ExperimentLifecycleError):
        service.create(_spec().model_copy(update={"dataset_hash":"b"*64}),actor_id="director")
    with pytest.raises(ExperimentLifecycleError):
        service.create(_spec().model_copy(update={"dataset_version_id":None}),actor_id="director")

def test_pre_run_evidence_is_rejected_and_planned_cancellation_has_no_fake_result(mvp_harness):
    service=_service(mvp_harness);service.create(_spec(),actor_id="director")
    with pytest.raises(ExperimentLifecycleError):
        service.record_evidence("exp-1",actor_id="director",metrics={"score":1})
    cancelled=service.transition("exp-1",ExperimentStatus.CANCELLED,actor_id="director",reason="cancelled before start")
    assert cancelled.started_at is None and cancelled.ended_at==NOW
    assert service.repository.get_result("exp-1") is None

def test_repository_cannot_bypass_lifecycle_and_secret_metadata_validation(mvp_harness):
    service=_service(mvp_harness);record=service.create(_spec(),actor_id="director")
    tampered=record.model_copy(update={"specification":record.specification.model_copy(update={"status":ExperimentStatus.CANCELLED})})
    with pytest.raises(ImmutableExperimentFieldError):service.repository.update(tampered)
    with pytest.raises(Exception):
        service.repository.update_evidence_metadata("exp-1",{"api_key":"test-secret"})
    assert service.get_or_raise("exp-1").specification.status is ExperimentStatus.PLANNED


def test_experiment_audit_uses_injected_audit_service_providers(mvp_harness):
    from dvbaros.persistence.repositories import AuditEventRepository
    from dvbaros.services.audit_service import AuditService

    _service(mvp_harness)  # seed the registered dataset/version fixtures
    from dvbaros.persistence.research_asset_repositories import DatasetVersionRepository

    versions = DatasetVersionRepository(mvp_harness.database)
    audit_repository = AuditEventRepository(mvp_harness.database)
    audit = AuditService(
        mvp_harness.database,
        repository=audit_repository,
        id_factory=lambda: "deterministic-experiment-audit",
        clock=lambda: NOW,
    )
    service = ExperimentRegistryService(
        mvp_harness.database,
        dataset_versions=versions,
        approvals=mvp_harness.approvals,
        audit=audit,
        clock=lambda: NOW,
    )

    service.create(_spec(), actor_id="director")

    events = audit_repository.list(entity_type="experiment", entity_id="exp-1")
    assert len(events) == 1
    assert events[0].id == "deterministic-experiment-audit"
    assert events[0].occurred_at == NOW


def test_experiment_approval_is_checked_inside_mutation_transaction(mvp_harness,test_director_principal,monkeypatch):
    service=_service(mvp_harness)
    service.create(_spec(),actor_id="director")
    request=mvp_harness.approvals.create_request(action_type=GatedActionType.EXPERIMENT_EXECUTION,action_reference="exp-1",requested_by="director",reason="transaction-bound test")
    mvp_harness.approvals.record_decision(request_id=request.id,decision=ApprovalDecision.APPROVED,principal=test_director_principal,reason="approved")
    original=mvp_harness.approvals.authorize_gated_action
    observed=[]
    def tracked(**kwargs):
        observed.append(mvp_harness.database.current_connection)
        return original(**kwargs)
    monkeypatch.setattr(mvp_harness.approvals,"authorize_gated_action",tracked)
    running=service.transition("exp-1",ExperimentStatus.RUNNING,actor_id="director",reason="start",request_id=request.id)
    assert running.started_at==NOW
    assert len(observed)==1 and observed[0] is not None
