"""Governed persistent experiment registry.

Experiment execution is an approval-gated action. Every experiment binds to an
immutable registered dataset version. Records are archived, never physically
deleted, and evidence cannot be attached before an execution has started.
"""
from __future__ import annotations
from collections.abc import Sequence
from datetime import datetime
from typing import Any
import uuid
from dvbaros.domain.enums import AuditActorType,AuditEventType,ExperimentStatus,GatedActionType,VerificationStatus
from dvbaros.domain.experiment import TERMINAL_EXPERIMENT_STATUSES,ExperimentLifecycleError,ExperimentRecord,validate_transition
from dvbaros.domain.models import AuditEvent,ExperimentResult,ExperimentSpecification,_to_utc,utc_now
from dvbaros.persistence.database import Database
from dvbaros.persistence.experiment_repository import ExperimentRepository
from dvbaros.persistence.experiment_transaction_composition import SQLiteExperimentDomainUnitOfWork
from dvbaros.persistence.repositories import AuditEventRepository
from dvbaros.persistence.errors import ImmutableExperimentFieldError
from dvbaros.persistence.ports import DatasetVersionRepositoryPort, ExperimentRepositoryPort
from dvbaros.services.approval_service import ApprovalService,ApprovalDeniedError
from dvbaros.services.audit_service import AuditService
from dvbaros.redaction import redact_sensitive_text

def _safe_reason(value:str)->str:
    return redact_sensitive_text(value).strip()[:200] or "not provided"

class ExperimentRegistryService:
    """Create, retrieve, update, execute, evidence and archive experiment records."""
    def __init__(self,database:Database,*,dataset_versions:DatasetVersionRepositoryPort,approvals:ApprovalService,audit:AuditService,repository:ExperimentRepositoryPort|None=None,clock=utc_now):
        self._database=database;self._dataset_versions=dataset_versions;self._approvals=approvals;self._audit=audit;self._clock=clock
        self._repository=repository or ExperimentRepository(database)
        if repository is None:
            ExperimentRepository.ensure_schema(database)
        self._unit_of_work = SQLiteExperimentDomainUnitOfWork(database, experiments=self._repository, dataset_versions=dataset_versions, audit_events=AuditEventRepository(database))
    @property
    def repository(self)->ExperimentRepositoryPort:return self._repository
    def _now(self)->datetime:return _to_utc(self._clock())
    def _validate_dataset_binding(self,specification:ExperimentSpecification,dataset_versions=None)->None:
        if not specification.dataset_version_id:
            raise ExperimentLifecycleError("experiment must bind to a registered immutable dataset version")
        dataset=(dataset_versions or self._dataset_versions).get_or_raise(specification.dataset_version_id)
        if specification.dataset_reference!=dataset.dataset_id or specification.dataset_version!=dataset.version or specification.dataset_hash!=dataset.manifest_digest:
            raise ExperimentLifecycleError("experiment dataset reference, version and digest must match its registered dataset version")
    def _record_tx_audit(self, tx, *, event_type, actor_id: str, entity_id: str, metadata: dict[str, Any]) -> None:
        tx.audit_events.append(AuditEvent(
            id=str(uuid.uuid4()), occurred_at=self._now(), event_type=event_type,
            actor_id=actor_id, actor_type=AuditActorType.UNKNOWN,
            entity_type="experiment", entity_id=entity_id, metadata=metadata,
        ))

    def create(self,specification:ExperimentSpecification,*,actor_id:str)->ExperimentRecord:
        if specification.status is not ExperimentStatus.PLANNED:
            raise ExperimentLifecycleError("a new experiment must start in the planned state")
        record=ExperimentRecord(specification=specification,updated_at=specification.created_at)
        with self._unit_of_work.transaction() as tx:
            self._validate_dataset_binding(specification, tx.dataset_versions)
            tx.experiments.add(record)
            self._record_tx_audit(tx,event_type=AuditEventType.EXPERIMENT_CREATED,actor_id=actor_id,entity_id=specification.id,metadata={"dataset_version_id":specification.dataset_version_id})
        return record
    def get(self,experiment_id:str)->ExperimentRecord|None:return self._repository.get(experiment_id)
    def get_or_raise(self,experiment_id:str)->ExperimentRecord:return self._repository.get_or_raise(experiment_id)
    def list(self,*,status:ExperimentStatus|str|None=None,dataset_reference:str|None=None,dataset_version:str|None=None,environment_id:str|None=None,limit:int=100,offset:int=0)->list[ExperimentRecord]:
        return self._repository.list(status=status,dataset_reference=dataset_reference,dataset_version=dataset_version,environment_id=environment_id,limit=limit,offset=offset)
    def update(self,record:ExperimentRecord,*,actor_id:str,reason:str)->ExperimentRecord:
        self._validate_dataset_binding(record.specification)
        with self._database.transaction() as connection:
            updated=self._repository.update(record,connection=connection)
            self._audit.record(event_type=AuditEventType.EXPERIMENT_UPDATED,actor_id=actor_id,actor_type=AuditActorType.UNKNOWN,entity_type="experiment",entity_id=record.specification.id,metadata={"reason":_safe_reason(reason)},connection=connection)
        return updated
    def _upsert_result(self,record:ExperimentRecord,*,metrics:dict[str,int|float|str]|None,evidence_locations:Sequence[str]|None,metadata:dict[str,Any]|None,verification_status:VerificationStatus,verified_by:str|None,created_at:datetime,connection)->ExperimentResult:
        if record.started_at is None:raise ExperimentLifecycleError("an experiment result requires an actual execution start")
        existing=self._repository.get_result(record.specification.id,connection=connection)
        if existing is None:
            result=ExperimentResult(id=f"{record.specification.id}-result",experiment_id=record.specification.id,status=record.specification.status,metrics=metrics or {},evidence_locations=list(evidence_locations or []),started_at=record.started_at,ended_at=record.ended_at,verification_status=verification_status,verified_by=verified_by,created_at=created_at,metadata=metadata or {})
            return self._repository.add_result(result,connection=connection)
        updated=existing.model_copy(update={"status":record.specification.status,"metrics":existing.metrics if metrics is None else metrics,"evidence_locations":existing.evidence_locations if evidence_locations is None else list(evidence_locations),"ended_at":record.ended_at,"verification_status":verification_status,"verified_by":verified_by,"metadata":existing.metadata if metadata is None else metadata})
        self._repository.update_result(updated,connection=connection)
        return updated
    def transition(self,experiment_id:str,target:ExperimentStatus,*,actor_id:str,reason:str,request_id:str|None=None,metrics:dict[str,int|float|str]|None=None,evidence_locations:Sequence[str]|None=None,metadata:dict[str,Any]|None=None,verification_status:VerificationStatus=VerificationStatus.NOT_REVIEWED,verified_by:str|None=None)->ExperimentRecord:
        if target is ExperimentStatus.RUNNING:
            if not request_id or not self._approvals.authorize_gated_action(request_id=request_id,action_type=GatedActionType.EXPERIMENT_EXECUTION,action_reference=experiment_id,actor_id=actor_id):
                raise ApprovalDeniedError("experiment execution requires a matching recorded approval")
        with self._repository.transaction() as connection:
            current=self._repository.get_or_raise(experiment_id,connection=connection)
            validate_transition(current.specification.status,target)
            now=self._now();started=current.started_at;ended=current.ended_at
            if target is ExperimentStatus.RUNNING and started is None:started=now
            if target in TERMINAL_EXPERIMENT_STATUSES and ended is None:ended=now
            self._repository.update_status(experiment_id,target,updated_at=now,started_at=started,ended_at=ended,connection=connection)
            updated=self._repository.get_or_raise(experiment_id,connection=connection)
            if updated.started_at is not None:
                self._upsert_result(updated,metrics=metrics,evidence_locations=evidence_locations,metadata=metadata,verification_status=verification_status,verified_by=verified_by,created_at=now,connection=connection)
            self._audit.record(event_type=AuditEventType.EXPERIMENT_TRANSITIONED,actor_id=actor_id,actor_type=AuditActorType.UNKNOWN,entity_type="experiment",entity_id=experiment_id,metadata={"from_status":current.specification.status.value,"to_status":target.value,"reason":_safe_reason(reason),"approval_request_id":request_id if target is ExperimentStatus.RUNNING else None},connection=connection)
            return self._repository.get_or_raise(experiment_id,connection=connection)
    def record_evidence(self,experiment_id:str,*,actor_id:str,metrics:dict[str,int|float|str],evidence_locations:Sequence[str]=(),metadata:dict[str,Any]|None=None,verification_status:VerificationStatus=VerificationStatus.NOT_REVIEWED,verified_by:str|None=None)->ExperimentResult:
        with self._repository.transaction() as connection:
            record=self._repository.get_or_raise(experiment_id,connection=connection)
            if record.archived_at is not None:raise ImmutableExperimentFieldError("archived experiments are immutable")
            if record.specification.status is ExperimentStatus.PLANNED or record.started_at is None:
                raise ExperimentLifecycleError("pre-run evidence must be recorded separately; experiment execution has not started")
            existing=self._repository.get_result(experiment_id,connection=connection)
            if existing is None:raise ExperimentLifecycleError("experiment result record is missing")
            result=self._upsert_result(record,metrics=metrics,evidence_locations=evidence_locations,metadata=metadata,verification_status=verification_status,verified_by=verified_by,created_at=existing.created_at,connection=connection)
            if metadata:
                evidence_metadata=dict(record.evidence_metadata);evidence_metadata.update(metadata)
                self._repository.update_evidence_metadata(experiment_id,evidence_metadata,connection=connection)
            self._audit.record(event_type=AuditEventType.EXPERIMENT_EVIDENCE_RECORDED,actor_id=actor_id,actor_type=AuditActorType.UNKNOWN,entity_type="experiment",entity_id=experiment_id,metadata={"metric_keys":sorted(metrics),"evidence_location_count":len(evidence_locations),"verification_status":verification_status.value},connection=connection)
            return result
    def archive(self,experiment_id:str,*,actor_id:str,reason:str,request_id:str)->ExperimentRecord:
        now=self._now();safe_reason=_safe_reason(reason)
        if safe_reason=="not provided":raise ValueError("archiving an experiment requires a reason")
        if not request_id or not self._approvals.authorize_gated_action(request_id=request_id,action_type=GatedActionType.EXPERIMENT_ARCHIVAL,action_reference=experiment_id,actor_id=actor_id):
            raise ApprovalDeniedError("experiment archival requires a matching recorded approval")
        with self._database.transaction() as connection:
            record=self._repository.archive(experiment_id,archived_at=now,archived_by=actor_id,archive_reason=safe_reason,connection=connection)
            self._audit.record(event_type=AuditEventType.EXPERIMENT_ARCHIVED,actor_id=actor_id,actor_type=AuditActorType.UNKNOWN,entity_type="experiment",entity_id=experiment_id,metadata={"reason":safe_reason,"approval_request_id":request_id},connection=connection)
            return self._repository.get_or_raise(experiment_id,connection=connection)
