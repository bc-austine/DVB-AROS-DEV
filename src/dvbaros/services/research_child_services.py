"""Application services for research objectives, questions, methodology and milestones."""
from __future__ import annotations
import uuid
from datetime import datetime
from typing import Callable
from dvbaros.domain.enums import (
    AuditEventType,ApprovalDecision,EvidenceStatus,GatedActionType,
    MethodologyReviewStatus,ResearchMilestoneStatus,ResearchObjectiveStatus,
    ResearchQuestionStatus,TaskStatus,
)
from dvbaros.domain.research_project import (
    METHODOLOGY_TRANSITIONS,MILESTONE_TRANSITIONS,QUESTION_TRANSITIONS,
    DatasetRecord,MilestoneDependency,MilestoneTaskLink,ProjectDatasetLink,
    ProjectTaskLink,QuestionDatasetLink,QuestionTaskLink,ResearchMethodologyVersion,
    ResearchMilestone,ResearchObjective,ResearchQuestion,transition_allowed,
)
from dvbaros.domain.models import utc_now
from dvbaros.persistence.contracts import UnitOfWork
from dvbaros.persistence.research_transaction_composition import SQLiteResearchDomainUnitOfWork
from dvbaros.persistence.ports import (
    DatasetRecordRepositoryPort, EvidenceRepositoryPort, MilestoneDependencyRepositoryPort,
    MilestoneTaskLinkRepositoryPort, ProjectDatasetLinkRepositoryPort,
    ProjectTaskLinkRepositoryPort, QuestionDatasetLinkRepositoryPort,
    QuestionTaskLinkRepositoryPort, ResearchMethodologyRepositoryPort,
    ResearchMilestoneRepositoryPort, ResearchObjectiveRepositoryPort,
    ResearchProjectRepositoryPort, ResearchQuestionRepositoryPort, TaskRepositoryPort,
)
from dvbaros.services.approval_service import ApprovalService,ApprovalDeniedError
from dvbaros.services.audit_service import AuditService
from dvbaros.redaction import SafeMessageError,redact_sensitive_text

def _reason(value:str)->str:return redact_sensitive_text(value).strip()[:200] or "not provided"

def _record_event(tx, audit:AuditService, *, event_type:AuditEventType, actor_id:str, entity_type:str, entity_id:str, metadata:dict, occurred_at:datetime)->None:
    tx.audit_events.append(audit.create_event(
        event_type=event_type, actor_id=actor_id, entity_type=entity_type,
        entity_id=entity_id, metadata=metadata, occurred_at=occurred_at,
    ))

class MilestoneCompletionBlockedError(SafeMessageError):
    """Raised when evidence, required tasks or predecessor milestones are incomplete."""

class ResearchObjectiveService:
    def __init__(self,database:UnitOfWork,projects:ResearchProjectRepositoryPort,objectives:ResearchObjectiveRepositoryPort,audit:AuditService,*,id_factory:Callable[[],str]|None=None,clock:Callable[[],datetime]|None=None):
        self._database=database;self._projects=projects;self._objectives=objectives;self._audit=audit
        self._id=id_factory or (lambda:str(uuid.uuid4()));self._clock=clock or utc_now
        self._transactions=SQLiteResearchDomainUnitOfWork(database,projects=projects,objectives=objectives,audit_events=audit.repository)
    def create(self,*,project_id:str,title:str,description:str,success_criteria:list[str],actor_id:str)->ResearchObjective:
        item=ResearchObjective(id=self._id(),project_id=project_id,title=title,description=description,success_criteria=success_criteria,created_at=self._clock(),updated_at=self._clock())
        with self._transactions.transaction() as tx:
            tx.projects.get_or_raise(project_id)
            tx.objectives.add(item)
            _record_event(tx,self._audit,event_type=AuditEventType.RESEARCH_OBJECTIVE_CREATED,actor_id=actor_id,entity_type="research_objective",entity_id=item.id,metadata={"project_id":project_id},occurred_at=self._clock())
        return item

class ResearchQuestionService:
    def __init__(self,database:UnitOfWork,projects:ResearchProjectRepositoryPort,questions:ResearchQuestionRepositoryPort,audit:AuditService,*,id_factory:Callable[[],str]|None=None,clock:Callable[[],datetime]|None=None):
        self._database=database;self._projects=projects;self._questions=questions;self._audit=audit
        self._id=id_factory or (lambda:str(uuid.uuid4()));self._clock=clock or utc_now
        self._transactions=SQLiteResearchDomainUnitOfWork(database,projects=projects,questions=questions,audit_events=audit.repository)
    def create(self,*,project_id:str,question:str,rationale:str,actor_id:str,acceptance_criteria:list[str]|None=None)->ResearchQuestion:
        item=ResearchQuestion(id=self._id(),project_id=project_id,question=question,rationale=rationale,acceptance_criteria=acceptance_criteria or [],created_at=self._clock(),updated_at=self._clock())
        with self._transactions.transaction() as tx:
            tx.projects.get_or_raise(project_id)
            tx.questions.add(item)
            _record_event(tx,self._audit,event_type=AuditEventType.RESEARCH_QUESTION_CREATED,actor_id=actor_id,entity_type="research_question",entity_id=item.id,metadata={"project_id":project_id},occurred_at=self._clock())
        return item
    def transition(self,question_id:str,target:ResearchQuestionStatus,*,actor_id:str,reason:str,outcome_summary:str|None=None,evidence_references:list[str]|None=None)->ResearchQuestion:
        with self._transactions.transaction() as tx:
            current=tx.questions.get_or_raise(question_id)
            if not transition_allowed(QUESTION_TRANSITIONS,current.status,target):raise ValueError("invalid research question transition")
            if target is ResearchQuestionStatus.ANSWERED and (outcome_summary is None or not outcome_summary.strip()):
                raise ValueError("answering or re-answering a research question requires a new outcome summary")
            updated=ResearchQuestion.model_validate({**current.model_dump(),"status":target,"outcome_summary":outcome_summary if outcome_summary is not None else current.outcome_summary,"evidence_references":evidence_references if evidence_references is not None else current.evidence_references,"updated_at":self._clock()})
            tx.questions.update_governed(updated)
            _record_event(tx,self._audit,event_type=AuditEventType.RESEARCH_QUESTION_TRANSITIONED,actor_id=actor_id,entity_type="research_question",entity_id=question_id,metadata={"from_status":current.status.value,"to_status":target.value,"reason":_reason(reason),"previous_outcome_summary":current.outcome_summary,"previous_evidence_references":current.evidence_references,"new_outcome_summary":updated.outcome_summary,"new_evidence_references":updated.evidence_references},occurred_at=self._clock())
        return updated

class ResearchMethodologyService:
    def __init__(self,database:UnitOfWork,projects:ResearchProjectRepositoryPort,methods:ResearchMethodologyRepositoryPort,approvals:ApprovalService,audit:AuditService,*,id_factory:Callable[[],str]|None=None,clock:Callable[[],datetime]|None=None):
        self._database=database;self._projects=projects;self._methods=methods;self._approvals=approvals;self._audit=audit
        self._id=id_factory or (lambda:str(uuid.uuid4()));self._clock=clock or utc_now
        self._transactions=SQLiteResearchDomainUnitOfWork(database,projects=projects,methodologies=methods,audit_events=audit.repository)
    def create_version(self,*,project_id:str,title:str,approach:str,planned_methods:list[str],created_by:str,assumptions:list[str]|None=None,constraints:list[str]|None=None,extension_data:dict|None=None)->ResearchMethodologyVersion:
        with self._transactions.transaction() as tx:
            tx.projects.get_or_raise(project_id)
            versions=tx.methodologies.list_for_parent(project_id)
            version=max((item.version for item in versions),default=0)+1
            item=ResearchMethodologyVersion(id=self._id(),project_id=project_id,version=version,title=title,approach=approach,planned_methods=planned_methods,assumptions=assumptions or [],constraints=constraints or [],extension_data=extension_data or {},created_by=created_by,created_at=self._clock())
            tx.methodologies.add(item)
            _record_event(tx,self._audit,event_type=AuditEventType.RESEARCH_METHODOLOGY_CREATED,actor_id=created_by,entity_type="research_methodology_version",entity_id=item.id,metadata={"project_id":project_id,"version":version},occurred_at=self._clock())
        return item
    def review(self,methodology_id:str,target:MethodologyReviewStatus,*,reviewer_id:str,reason:str,request_id:str|None=None)->ResearchMethodologyVersion:
        authorised=True
        result=None
        with self._transactions.transaction() as tx:
            current=tx.methodologies.get_or_raise(methodology_id)
            if not transition_allowed(METHODOLOGY_TRANSITIONS,current.review_status,target):raise ValueError("invalid methodology review transition")
            if current.review_status is MethodologyReviewStatus.REVISION_REQUIRED and target is MethodologyReviewStatus.DRAFT:
                versions=tx.methodologies.list_for_parent(current.project_id)
                version=max((item.version for item in versions),default=0)+1
                result=ResearchMethodologyVersion(id=self._id(),project_id=current.project_id,version=version,title=current.title,approach=current.approach,planned_methods=current.planned_methods,assumptions=current.assumptions,constraints=current.constraints,extension_data=current.extension_data,created_by=reviewer_id,created_at=self._clock())
                tx.methodologies.add(result)
                _record_event(tx,self._audit,event_type=AuditEventType.RESEARCH_METHODOLOGY_CREATED,actor_id=reviewer_id,entity_type="research_methodology_version",entity_id=result.id,metadata={"project_id":current.project_id,"version":version,"revision_of":current.id},occurred_at=self._clock())
            else:
                if target is MethodologyReviewStatus.APPROVED:
                    authorised=bool(request_id) and self._approvals.authorize_gated_action(request_id=request_id,action_type=GatedActionType.RESEARCH_METHODOLOGY_APPROVAL,action_reference=methodology_id,actor_id=reviewer_id)
                if authorised:
                    reviewed=target in {MethodologyReviewStatus.APPROVED,MethodologyReviewStatus.REVISION_REQUIRED,MethodologyReviewStatus.SUPERSEDED}
                    updated=ResearchMethodologyVersion.model_validate({**current.model_dump(),"review_status":target,"reviewed_at":self._clock() if reviewed else current.reviewed_at,"reviewed_by":reviewer_id if reviewed else current.reviewed_by,"created_at":current.created_at})
                    tx.methodologies.update(updated)
                    _record_event(tx,self._audit,event_type=AuditEventType.RESEARCH_METHODOLOGY_REVIEWED,actor_id=reviewer_id,entity_type="research_methodology_version",entity_id=methodology_id,metadata={"from_status":current.review_status.value,"to_status":target.value,"reason":_reason(reason)},occurred_at=self._clock())
                    result=updated
        if not authorised:
            raise ApprovalDeniedError("methodology approval requires a matching recorded approval")
        assert result is not None
        return result


class ResearchMilestoneService:
    def __init__(self,database:UnitOfWork,projects:ResearchProjectRepositoryPort,milestones:ResearchMilestoneRepositoryPort,dependencies:MilestoneDependencyRepositoryPort,links:MilestoneTaskLinkRepositoryPort,tasks:TaskRepositoryPort,evidence:EvidenceRepositoryPort,approvals:ApprovalService,audit:AuditService,*,id_factory:Callable[[],str]|None=None,clock:Callable[[],datetime]|None=None):
        self._database=database;self._projects=projects;self._milestones=milestones;self._dependencies=dependencies;self._links=links;self._tasks=tasks;self._evidence=evidence;self._approvals=approvals;self._audit=audit
        self._id=id_factory or (lambda:str(uuid.uuid4()));self._clock=clock or utc_now
        self._transactions=SQLiteResearchDomainUnitOfWork(database,projects=projects,milestones=milestones,milestone_dependencies=dependencies,milestone_task_links=links,tasks=tasks,evidence=evidence,audit_events=audit.repository)
    def create(self,*,project_id:str,title:str,description:str,actor_id:str,target_date=None,acceptance_criteria:list[str]|None=None,completion_evidence_required:bool=False)->ResearchMilestone:
        item=ResearchMilestone(id=self._id(),project_id=project_id,title=title,description=description,target_date=target_date,acceptance_criteria=acceptance_criteria or [],completion_evidence_required=completion_evidence_required,created_at=self._clock(),updated_at=self._clock())
        with self._transactions.transaction() as tx:
            tx.projects.get_or_raise(project_id)
            tx.milestones.add(item)
            _record_event(tx,self._audit,event_type=AuditEventType.RESEARCH_MILESTONE_CREATED,actor_id=actor_id,entity_type="research_milestone",entity_id=item.id,metadata={"project_id":project_id},occurred_at=self._clock())
        return item
    def _has_path(self,start_id:str,target_id:str,dependencies)->bool:
        pending=[start_id];seen=set()
        while pending:
            current=pending.pop()
            if current==target_id:return True
            if current in seen:continue
            seen.add(current)
            pending.extend(link.depends_on_milestone_id for link in dependencies.list_for_parent(current))
        return False
    def add_dependency(self,milestone_id:str,predecessor_id:str,*,actor_id:str)->MilestoneDependency:
        with self._transactions.transaction() as tx:
            milestone=tx.milestones.get_or_raise(milestone_id);predecessor=tx.milestones.get_or_raise(predecessor_id)
            if milestone.project_id!=predecessor.project_id:raise ValueError("milestone dependencies must remain within one project")
            if self._has_path(predecessor_id,milestone_id,tx.milestone_dependencies):raise ValueError("milestone dependency would create a cycle")
            item=MilestoneDependency(id=self._id(),milestone_id=milestone_id,depends_on_milestone_id=predecessor_id,created_at=self._clock(),created_by=actor_id)
            tx.milestone_dependencies.add(item)
            _record_event(tx,self._audit,event_type=AuditEventType.RESEARCH_MILESTONE_DEPENDENCY_ADDED,actor_id=actor_id,entity_type="research_milestone",entity_id=milestone_id,metadata={"predecessor_id":predecessor_id},occurred_at=self._clock())
        return item
    def link_task(self,milestone_id:str,task_id:str,*,actor_id:str,is_required:bool=True)->MilestoneTaskLink:
        item=MilestoneTaskLink(id=self._id(),milestone_id=milestone_id,task_id=task_id,is_required=is_required,created_at=self._clock(),created_by=actor_id)
        with self._transactions.transaction() as tx:
            tx.milestones.get_or_raise(milestone_id);tx.tasks.get_or_raise(task_id)
            tx.milestone_task_links.add(item)
            _record_event(tx,self._audit,event_type=AuditEventType.RESEARCH_MILESTONE_TASK_LINKED,actor_id=actor_id,entity_type="research_milestone",entity_id=milestone_id,metadata={"task_id":task_id,"is_required":is_required},occurred_at=self._clock())
        return item
    def _completion_blockers(self,milestone:ResearchMilestone,evidence_reference:str|None,transaction=None)->list[str]:
        dependencies=transaction.milestone_dependencies if transaction else self._dependencies
        milestones=transaction.milestones if transaction else self._milestones
        links=transaction.milestone_task_links if transaction else self._links
        tasks=transaction.tasks if transaction else self._tasks
        evidence=transaction.evidence if transaction else self._evidence
        blockers=[]
        for dep in dependencies.list_for_parent(milestone.id):
            predecessor=milestones.get_or_raise(dep.depends_on_milestone_id)
            if predecessor.status is not ResearchMilestoneStatus.COMPLETED:blockers.append(f"predecessor:{predecessor.id}")
        required=[link for link in links.list_for_parent(milestone.id) if link.is_required]
        for link in required:
            if tasks.get_or_raise(link.task_id).status is not TaskStatus.COMPLETED:blockers.append(f"task:{link.task_id}")
        if milestone.completion_evidence_required:
            if not evidence_reference:blockers.append("completion_evidence:missing_reference")
            elif not any(record.id==evidence_reference and record.status is EvidenceStatus.PASSED for link in required for record in evidence.list_for_task(link.task_id)):
                blockers.append("completion_evidence:not_validated")
        return blockers
    def transition(self,milestone_id:str,target:ResearchMilestoneStatus,*,actor_id:str,reason:str,evidence_reference:str|None=None,exception_reason:str|None=None,request_id:str|None=None)->ResearchMilestone:
        authorised=True
        updated=None
        with self._transactions.transaction() as tx:
            current=tx.milestones.get_or_raise(milestone_id)
            if not transition_allowed(MILESTONE_TRANSITIONS,current.status,target):raise ValueError("invalid milestone transition")
            blockers=self._completion_blockers(current,evidence_reference,transaction=tx) if target is ResearchMilestoneStatus.COMPLETED else []
            if blockers:
                if not exception_reason or _reason(exception_reason)=="not provided" or not request_id:
                    raise MilestoneCompletionBlockedError("milestone completion conditions are not satisfied")
                authorised=self._approvals.authorize_gated_action(request_id=request_id,action_type=GatedActionType.MILESTONE_COMPLETION_EXCEPTION,action_reference=milestone_id,actor_id=actor_id)
            if authorised:
                completed_at=self._clock() if target is ResearchMilestoneStatus.COMPLETED else None
                updated=ResearchMilestone.model_validate({**current.model_dump(),"status":target,"completed_at":completed_at,"completion_evidence_reference":evidence_reference if target is ResearchMilestoneStatus.COMPLETED else None,"updated_at":self._clock()})
                tx.milestones.update_lifecycle(updated)
                reopening=current.status is ResearchMilestoneStatus.COMPLETED and target is not ResearchMilestoneStatus.COMPLETED
                _record_event(tx,self._audit,event_type=AuditEventType.RESEARCH_MILESTONE_TRANSITIONED,actor_id=actor_id,entity_type="research_milestone",entity_id=milestone_id,metadata={"from_status":current.status.value,"to_status":target.value,"reason":_reason(reason),"blockers":blockers,"exception_reason":_reason(exception_reason) if blockers and exception_reason else None,"approval_request_id":request_id if blockers else None,"previous_completed_at":current.completed_at.isoformat() if reopening and current.completed_at else None,"previous_completion_evidence_reference":current.completion_evidence_reference if reopening else None},occurred_at=self._clock())
        if not authorised:
            raise MilestoneCompletionBlockedError("milestone completion exception approval was denied")
        assert updated is not None
        return updated


class ResearchTaskLinkService:
    """Create explicit, auditable links between research questions/projects and tasks."""
    def __init__(self,database:UnitOfWork,projects:ResearchProjectRepositoryPort,questions:ResearchQuestionRepositoryPort,tasks:TaskRepositoryPort,project_links:ProjectTaskLinkRepositoryPort,question_links:QuestionTaskLinkRepositoryPort,audit:AuditService,*,id_factory:Callable[[],str]|None=None,clock:Callable[[],datetime]|None=None):
        self._database=database;self._projects=projects;self._questions=questions;self._tasks=tasks;self._project_links=project_links;self._question_links=question_links;self._audit=audit
        self._id=id_factory or (lambda:str(uuid.uuid4()));self._clock=clock or utc_now
        self._transactions=SQLiteResearchDomainUnitOfWork(database,projects=projects,questions=questions,tasks=tasks,project_task_links=project_links,question_task_links=question_links,audit_events=audit.repository)
    def link_task_to_project(self,*,project_id:str,task_id:str,actor_id:str,relationship_type:str="supports",provenance:dict|None=None):
        from dvbaros.domain.research_project import ProjectTaskLink
        link=ProjectTaskLink(id=self._id(),project_id=project_id,task_id=task_id,relationship_type=relationship_type,created_at=self._clock(),created_by=actor_id,provenance=provenance or {})
        with self._transactions.transaction() as tx:
            tx.projects.get_or_raise(project_id);tx.tasks.get_or_raise(task_id)
            tx.project_task_links.add(link)
            _record_event(tx,self._audit,event_type=AuditEventType.RESEARCH_PROJECT_TASK_LINKED,actor_id=actor_id,entity_type="research_project",entity_id=project_id,metadata={"task_id":task_id,"relationship_type":relationship_type},occurred_at=self._clock())
        return link
    def link_task_to_question(self,*,question_id:str,task_id:str,actor_id:str,relationship_type:str="investigates",provenance:dict|None=None):
        from dvbaros.domain.research_project import QuestionTaskLink
        link=QuestionTaskLink(id=self._id(),question_id=question_id,task_id=task_id,relationship_type=relationship_type,created_at=self._clock(),created_by=actor_id,provenance=provenance or {})
        with self._transactions.transaction() as tx:
            tx.questions.get_or_raise(question_id);tx.tasks.get_or_raise(task_id)
            tx.question_task_links.add(link)
            _record_event(tx,self._audit,event_type=AuditEventType.RESEARCH_QUESTION_TASK_LINKED,actor_id=actor_id,entity_type="research_question",entity_id=question_id,metadata={"task_id":task_id,"relationship_type":relationship_type},occurred_at=self._clock())
        return link
