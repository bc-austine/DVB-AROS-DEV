"""Governed application service for research project lifecycle."""
from __future__ import annotations
import uuid
from datetime import datetime
from typing import Callable
from dvbaros.domain.enums import AuditActorType, AuditEventType, GatedActionType, ResearchProjectStatus
from dvbaros.domain.research_project import PROJECT_TRANSITIONS, ResearchProject, transition_allowed
from dvbaros.domain.models import AuditEvent, utc_now
from dvbaros.persistence.contracts import UnitOfWork
from dvbaros.persistence.ports import ResearchProjectRepositoryPort
from dvbaros.persistence.repositories import AuditEventRepository
from dvbaros.persistence.transaction_composition import SQLiteProjectAuditUnitOfWork
from dvbaros.services.approval_service import ApprovalService, ApprovalDeniedError
from dvbaros.services.audit_service import AuditService
from dvbaros.redaction import redact_sensitive_text

def _safe_reason(value: str) -> str:
    return redact_sensitive_text(value).strip()[:200] or "not provided"

class ResearchProjectService:
    def __init__(self,database:UnitOfWork,projects:ResearchProjectRepositoryPort,approvals:ApprovalService,audit:AuditService,*,id_factory:Callable[[],str]|None=None,clock:Callable[[],datetime]|None=None)->None:
        self._database=database;self._projects=projects;self._approvals=approvals;self._audit=audit
        self._id_factory=id_factory or (lambda:str(uuid.uuid4()));self._clock=clock or utc_now
        self._transactions = SQLiteProjectAuditUnitOfWork(
            database, projects, AuditEventRepository(database)
        )
    def create(self,*,title:str,summary:str,domain:str,owner_id:str,scope:str,actor_id:str,project_id:str|None=None,metadata:dict|None=None,correlation_id:str|None=None)->ResearchProject:
        project=ResearchProject(id=project_id or self._id_factory(),title=title,summary=summary,domain=domain,owner_id=owner_id,scope=scope,created_at=self._clock(),updated_at=self._clock(),metadata=metadata or {})
        with self._transactions.transaction() as tx:
            tx.projects.add(project)
            tx.audit_events.append(AuditEvent(
                id=self._id_factory(), occurred_at=self._clock(),
                event_type=AuditEventType.RESEARCH_PROJECT_CREATED,
                actor_id=actor_id, actor_type=AuditActorType.UNKNOWN,
                entity_type="research_project", entity_id=project.id,
                metadata={"status": project.status.value}, correlation_id=correlation_id,
            ))
        return project
    def get(self,project_id:str)->ResearchProject:return self._projects.get_or_raise(project_id)
    def list(self,*,status:ResearchProjectStatus|None=None,owner_id:str|None=None,domain:str|None=None,limit:int=100,offset:int=0)->list[ResearchProject]:
        return self._projects.list(status=status,owner_id=owner_id,domain=domain,limit=limit,offset=offset)
    def transition(self,project_id:str,target:ResearchProjectStatus,*,actor_id:str,reason:str,request_id:str|None=None,correlation_id:str|None=None)->ResearchProject:
        project=self.get(project_id)
        if not transition_allowed(PROJECT_TRANSITIONS,project.status,target):
            raise ValueError(f"invalid research project transition: {project.status.value} -> {target.value}")
        gate=None
        if target is ResearchProjectStatus.ACTIVE:gate=GatedActionType.RESEARCH_PROJECT_ACTIVATION
        elif target in {ResearchProjectStatus.COMPLETED,ResearchProjectStatus.ARCHIVED}:gate=GatedActionType.RESEARCH_PROJECT_COMPLETION
        if gate is not None:
            if not request_id or not self._approvals.authorize_gated_action(request_id=request_id,action_type=gate,action_reference=project_id,actor_id=actor_id,correlation_id=correlation_id):
                raise ApprovalDeniedError("research project transition requires a matching recorded approval")
        with self._transactions.transaction() as tx:
            project=tx.projects.get_or_raise(project_id)
            if not transition_allowed(PROJECT_TRANSITIONS,project.status,target):
                raise ValueError(f"invalid research project transition: {project.status.value} -> {target.value}")
            updated=ResearchProject.model_validate({**project.model_dump(),"status":target,"updated_at":self._clock()})
            tx.projects.update_lifecycle(updated)
            tx.audit_events.append(AuditEvent(
                id=self._id_factory(), occurred_at=self._clock(),
                event_type=AuditEventType.RESEARCH_PROJECT_TRANSITIONED,
                actor_id=actor_id, actor_type=AuditActorType.UNKNOWN,
                entity_type="research_project", entity_id=project_id,
                metadata={"from_status":project.status.value,"to_status":target.value,"reason":_safe_reason(reason)},
                correlation_id=correlation_id,
            ))
        return updated
    def change_scope(self,project_id:str,new_scope:str,*,actor_id:str,reason:str,request_id:str,correlation_id:str|None=None)->ResearchProject:
        if not self._approvals.authorize_gated_action(request_id=request_id,action_type=GatedActionType.RESEARCH_PROJECT_SCOPE_CHANGE,action_reference=project_id,actor_id=actor_id,correlation_id=correlation_id):
            raise ApprovalDeniedError("research project scope change requires a matching recorded approval")
        with self._transactions.transaction() as tx:
            project=tx.projects.get_or_raise(project_id)
            updated=ResearchProject.model_validate({**project.model_dump(),"scope":new_scope,"updated_at":self._clock()})
            tx.projects.update_governed(updated)
            tx.audit_events.append(AuditEvent(
                id=self._id_factory(), occurred_at=self._clock(),
                event_type=AuditEventType.RESEARCH_PROJECT_SCOPE_CHANGED,
                actor_id=actor_id, actor_type=AuditActorType.UNKNOWN,
                entity_type="research_project", entity_id=project_id,
                metadata={"reason":_safe_reason(reason),"previous_scope":redact_sensitive_text(project.scope)[:200],"new_scope":redact_sensitive_text(updated.scope)[:200]},
                correlation_id=correlation_id,
            ))
        return updated
