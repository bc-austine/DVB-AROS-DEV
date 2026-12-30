"""Research objective, question, methodology and milestone service tests."""
from datetime import datetime,timezone
import pytest
from dvbaros.domain.enums import GatedActionType,MethodologyReviewStatus,ResearchMilestoneStatus,ResearchQuestionStatus,TaskStatus,ApprovalDecision
from dvbaros.domain.models import Task
from dvbaros.persistence.research_project_repository import ResearchProjectRepository
from dvbaros.persistence.research_asset_repositories import ResearchObjectiveRepository,ResearchQuestionRepository,ResearchMethodologyRepository,ResearchMilestoneRepository,MilestoneDependencyRepository,MilestoneTaskLinkRepository,ProjectTaskLinkRepository,QuestionTaskLinkRepository
from dvbaros.persistence.repositories import TaskRepository
from dvbaros.persistence.evidence_repository import EvidenceRepository
from dvbaros.services.research_project_service import ResearchProjectService
from dvbaros.services.research_child_services import ResearchObjectiveService,ResearchQuestionService,ResearchMethodologyService,ResearchMilestoneService,ResearchTaskLinkService,MilestoneCompletionBlockedError
from dvbaros.services.approval_service import ApprovalDeniedError
from dvbaros.persistence.research_asset_repositories import ResearchMethodologyRepository
NOW=datetime(2026,12,29,12,0,tzinfo=timezone.utc)

def _project(h):
    return ResearchProjectService(h.database,ResearchProjectRepository(h.database),h.approvals,h.audit,id_factory=lambda:"p1",clock=lambda:NOW).create(title="Study",summary="Summary",domain="computing",owner_id="director",scope="Scope",actor_id="director")

def _milestones(h):
    return ResearchMilestoneService(h.database,ResearchProjectRepository(h.database),ResearchMilestoneRepository(h.database),MilestoneDependencyRepository(h.database),MilestoneTaskLinkRepository(h.database),TaskRepository(h.database),EvidenceRepository(h.database),h.approvals,h.audit,id_factory=iter(["m1","m2","dep1","link1"]).__next__,clock=lambda:NOW)

def test_objective_and_question_services_create_and_transition(mvp_harness):
    _project(mvp_harness)
    objectives=ResearchObjectiveService(mvp_harness.database,ResearchProjectRepository(mvp_harness.database),ResearchObjectiveRepository(mvp_harness.database),mvp_harness.audit,clock=lambda:NOW)
    questions=ResearchQuestionService(mvp_harness.database,ResearchProjectRepository(mvp_harness.database),ResearchQuestionRepository(mvp_harness.database),mvp_harness.audit,id_factory=lambda:"q1",clock=lambda:NOW)
    objective=objectives.create(project_id="p1",title="Objective",description="Describe",success_criteria=["criterion"],actor_id="director")
    question=questions.create(project_id="p1",question="Why?",rationale="Need answer",actor_id="director")
    active=questions.transition(question.id,ResearchQuestionStatus.ACTIVE,actor_id="director",reason="start")
    answered=questions.transition(active.id,ResearchQuestionStatus.ANSWERED,actor_id="director",reason="evidence reviewed",outcome_summary="Supported conclusion",evidence_references=["evidence-1"])
    assert objective.project_id=="p1" and answered.status is ResearchQuestionStatus.ANSWERED
    reopened=questions.transition(answered.id,ResearchQuestionStatus.ACTIVE,actor_id="director",reason="reopen")
    with pytest.raises(ValueError,match="new outcome summary"):
        questions.transition(reopened.id,ResearchQuestionStatus.ANSWERED,actor_id="director",reason="re-answer without new conclusion")
    questions.transition(reopened.id,ResearchQuestionStatus.ANSWERED,actor_id="director",reason="revised answer",outcome_summary="Second supported conclusion",evidence_references=["evidence-2"])
    events=mvp_harness.audit.list_recent(limit=100)
    revision_event=next(event for event in events if event.entity_id=="q1" and event.metadata.get("new_outcome_summary")=="Second supported conclusion")
    assert revision_event.metadata["previous_outcome_summary"]=="Supported conclusion"
    with pytest.raises(ValueError):
        ResearchQuestionRepository(mvp_harness.database).update(answered.model_copy(update={"outcome_summary":"Unaudited overwrite"}))

def test_methodology_versions_are_monotonic_and_approval_gated(mvp_harness,test_director_principal):
    _project(mvp_harness)
    service=ResearchMethodologyService(mvp_harness.database,ResearchProjectRepository(mvp_harness.database),ResearchMethodologyRepository(mvp_harness.database),mvp_harness.approvals,mvp_harness.audit,id_factory=iter(["method-1","method-2"]).__next__,clock=lambda:NOW)
    first=service.create_version(project_id="p1",title="Method 1",approach="Mixed",planned_methods=["survey"],created_by="director")
    in_review=service.review(first.id,MethodologyReviewStatus.IN_REVIEW,reviewer_id="reviewer",reason="submit")
    with pytest.raises(ApprovalDeniedError):
        service.review(in_review.id,MethodologyReviewStatus.APPROVED,reviewer_id="director",reason="approve")
    from dvbaros.domain.enums import AuditEventType
    assert any(event.event_type is AuditEventType.GATED_ACTION_DENIED and event.entity_id == first.id for event in mvp_harness.audit.list_recent(limit=20))
    request=mvp_harness.approvals.create_request(action_type=GatedActionType.RESEARCH_METHODOLOGY_APPROVAL,action_reference=first.id,requested_by="director",reason="approve method")
    mvp_harness.approvals.record_decision(request_id=request.id,decision=ApprovalDecision.APPROVED,principal=test_director_principal,reason="test")
    approved=service.review(in_review.id,MethodologyReviewStatus.APPROVED,reviewer_id="director",reason="approved",request_id=request.id)
    second=service.create_version(project_id="p1",title="Method 2",approach="Quantitative",planned_methods=["experiment"],created_by="director")
    assert approved.review_status is MethodologyReviewStatus.APPROVED and second.version==2
    with pytest.raises(ValueError):
        ResearchMethodologyRepository(mvp_harness.database).update(approved.model_copy(update={"title":"tampered"}))
    superseded=service.review(approved.id,MethodologyReviewStatus.SUPERSEDED,reviewer_id="director",reason="replace with new version")
    assert superseded.review_status is MethodologyReviewStatus.SUPERSEDED

def test_methodology_revision_creates_new_version_instead_of_mutating_reviewed_record(mvp_harness):
    _project(mvp_harness)
    service=ResearchMethodologyService(mvp_harness.database,ResearchProjectRepository(mvp_harness.database),ResearchMethodologyRepository(mvp_harness.database),mvp_harness.approvals,mvp_harness.audit,id_factory=iter(["method-1","method-2"]).__next__,clock=lambda:NOW)
    first=service.create_version(project_id="p1",title="Method",approach="Mixed",planned_methods=["survey"],created_by="director")
    revision=service.review(first.id,MethodologyReviewStatus.IN_REVIEW,reviewer_id="reviewer",reason="submit")
    rejected=service.review(revision.id,MethodologyReviewStatus.REVISION_REQUIRED,reviewer_id="reviewer",reason="revise")
    revised=service.review(rejected.id,MethodologyReviewStatus.DRAFT,reviewer_id="director",reason="create revision")
    assert rejected.review_status is MethodologyReviewStatus.REVISION_REQUIRED
    assert revised.version==2 and revised.review_status is MethodologyReviewStatus.DRAFT

def test_milestone_dependencies_cycle_and_required_task_completion(mvp_harness):
    _project(mvp_harness);service=_milestones(mvp_harness)
    first=service.create(project_id="p1",title="First",description="Step 1",actor_id="director")
    second=service.create(project_id="p1",title="Second",description="Step 2",actor_id="director")
    service.add_dependency(second.id,first.id,actor_id="director")
    with pytest.raises(ValueError):service.add_dependency(first.id,second.id,actor_id="director")
    task=Task(id="t1",title="Task",description="Required",status=TaskStatus.READY,created_at=NOW,updated_at=NOW)
    TaskRepository(mvp_harness.database).add(task);service.link_task(second.id,task.id,actor_id="director")
    service.transition(second.id,ResearchMilestoneStatus.IN_PROGRESS,actor_id="director",reason="start")
    with pytest.raises(MilestoneCompletionBlockedError):service.transition(second.id,ResearchMilestoneStatus.COMPLETED,actor_id="director",reason="premature")
    completed_task=Task.model_validate({**task.model_dump(),"status":TaskStatus.COMPLETED,"updated_at":NOW})
    TaskRepository(mvp_harness.database).update(completed_task)
    with pytest.raises(MilestoneCompletionBlockedError):service.transition(second.id,ResearchMilestoneStatus.COMPLETED,actor_id="director",reason="predecessor still open")
    service.transition(first.id,ResearchMilestoneStatus.IN_PROGRESS,actor_id="director",reason="start")
    service.transition(first.id,ResearchMilestoneStatus.COMPLETED,actor_id="director",reason="done")
    completed=service.transition(second.id,ResearchMilestoneStatus.COMPLETED,actor_id="director",reason="all conditions met",evidence_reference="evidence-verified")
    assert completed.status is ResearchMilestoneStatus.COMPLETED
    reopened=service.transition(second.id,ResearchMilestoneStatus.IN_PROGRESS,actor_id="director",reason="reopen for correction")
    event=next(event for event in mvp_harness.audit.list_recent(limit=100) if event.entity_id==second.id and event.event_type.value=="research_milestone.transitioned" and event.metadata.get("to_status")=="in_progress" and event.metadata.get("previous_completed_at"))
    assert event.metadata["previous_completed_at"]==completed.completed_at.isoformat()
    assert event.metadata["previous_completion_evidence_reference"]=="evidence-verified"
    assert reopened.completed_at is None
    with pytest.raises(ValueError,match="completion history"):
        ResearchMilestoneRepository(mvp_harness.database).update(reopened.model_copy(update={"completion_evidence_reference":"tampered"}))
    with pytest.raises(ValueError,match="completion history"):
        ResearchMilestoneRepository(mvp_harness.database).update(reopened.model_copy(update={"completed_at":completed.completed_at}))

def test_optional_tasks_do_not_block_but_required_evidence_does(mvp_harness):
    _project(mvp_harness);service=_milestones(mvp_harness)
    milestone=service.create(project_id="p1",title="Evidence milestone",description="Needs evidence",actor_id="director",acceptance_criteria=["passed evidence"],completion_evidence_required=True)
    optional=Task(id="optional",title="Optional",description="Not required",status=TaskStatus.READY,created_at=NOW,updated_at=NOW)
    TaskRepository(mvp_harness.database).add(optional);service.link_task(milestone.id,optional.id,actor_id="director",is_required=False)
    service.transition(milestone.id,ResearchMilestoneStatus.IN_PROGRESS,actor_id="director",reason="start")
    with pytest.raises(MilestoneCompletionBlockedError):service.transition(milestone.id,ResearchMilestoneStatus.COMPLETED,actor_id="director",reason="evidence missing")

    
def test_milestone_completion_exception_requires_approval_and_records_blockers(mvp_harness,test_director_principal):
    _project(mvp_harness);service=_milestones(mvp_harness)
    milestone=service.create(project_id="p1",title="Exception",description="Blocked task",actor_id="director")
    task=Task(id="blocked",title="Blocked",description="Required",status=TaskStatus.READY,created_at=NOW,updated_at=NOW)
    TaskRepository(mvp_harness.database).add(task);service.link_task(milestone.id,task.id,actor_id="director")
    service.transition(milestone.id,ResearchMilestoneStatus.IN_PROGRESS,actor_id="director",reason="start")
    with pytest.raises(MilestoneCompletionBlockedError):
        service.transition(milestone.id,ResearchMilestoneStatus.COMPLETED,actor_id="director",reason="blocked")
    request=mvp_harness.approvals.create_request(action_type=GatedActionType.MILESTONE_COMPLETION_EXCEPTION,action_reference=milestone.id,requested_by="director",reason="authorised exception")
    mvp_harness.approvals.record_decision(request_id=request.id,decision=ApprovalDecision.APPROVED,principal=test_director_principal,reason="approved exception")
    completed=service.transition(milestone.id,ResearchMilestoneStatus.COMPLETED,actor_id="director",reason="exception authorised",exception_reason="Project Director accepted residual risk",request_id=request.id)
    assert completed.status is ResearchMilestoneStatus.COMPLETED
    event=next(event for event in mvp_harness.audit.list_recent(limit=100) if event.entity_id==milestone.id and event.event_type.value=="research_milestone.transitioned" and event.metadata.get("to_status")=="completed")
    assert event.metadata["blockers"]==["task:blocked"]

    
def test_research_project_and_question_task_links_are_explicit_and_audited(mvp_harness):
    _project(mvp_harness)
    question=ResearchQuestionService(mvp_harness.database,ResearchProjectRepository(mvp_harness.database),ResearchQuestionRepository(mvp_harness.database),mvp_harness.audit,id_factory=lambda:"q1",clock=lambda:NOW).create(project_id="p1",question="Why?",rationale="Need answer",actor_id="director")
    task=Task(id="t-link",title="Investigation",description="Investigate",status=TaskStatus.READY,created_at=NOW,updated_at=NOW)
    TaskRepository(mvp_harness.database).add(task)
    service=ResearchTaskLinkService(mvp_harness.database,ResearchProjectRepository(mvp_harness.database),ResearchQuestionRepository(mvp_harness.database),TaskRepository(mvp_harness.database),ProjectTaskLinkRepository(mvp_harness.database),QuestionTaskLinkRepository(mvp_harness.database),mvp_harness.audit,id_factory=iter(["project-link","question-link"]).__next__,clock=lambda:NOW)
    project_link=service.link_task_to_project(project_id="p1",task_id=task.id,actor_id="director")
    question_link=service.link_task_to_question(question_id=question.id,task_id=task.id,actor_id="director")
    assert ProjectTaskLinkRepository(mvp_harness.database).list_for_parent("p1")==[project_link]
    assert QuestionTaskLinkRepository(mvp_harness.database).list_for_parent("q1")==[question_link]


def test_research_child_service_uses_injected_audit_repository_and_providers(mvp_harness):
    from dvbaros.persistence.repositories import AuditEventRepository
    from dvbaros.services.audit_service import AuditService

    _project(mvp_harness)
    audit_repository = AuditEventRepository(mvp_harness.database)
    audit = AuditService(mvp_harness.database, repository=audit_repository,
        id_factory=lambda: "deterministic-objective-audit", clock=lambda: NOW)
    service = ResearchObjectiveService(mvp_harness.database,
        ResearchProjectRepository(mvp_harness.database),
        ResearchObjectiveRepository(mvp_harness.database), audit,
        id_factory=lambda: "objective-audit-test", clock=lambda: NOW)
    objective = service.create(project_id="p1", title="Audit provider check",
        description="Check configured audit service", success_criteria=["provider honoured"],
        actor_id="director")
    events = audit_repository.list(entity_type="research_objective", entity_id=objective.id)
    assert len(events) == 1
    assert events[0].id == "deterministic-objective-audit"
    assert events[0].occurred_at == NOW

def test_methodology_approval_is_checked_inside_mutation_transaction(mvp_harness,test_director_principal,monkeypatch):
    _project(mvp_harness)
    service=ResearchMethodologyService(mvp_harness.database,ResearchProjectRepository(mvp_harness.database),ResearchMethodologyRepository(mvp_harness.database),mvp_harness.approvals,mvp_harness.audit,id_factory=lambda:"method-tx",clock=lambda:NOW)
    draft=service.create_version(project_id="p1",title="Method",approach="Mixed",planned_methods=["survey"],created_by="director")
    review=service.review(draft.id,MethodologyReviewStatus.IN_REVIEW,reviewer_id="reviewer",reason="submit")
    request=mvp_harness.approvals.create_request(action_type=GatedActionType.RESEARCH_METHODOLOGY_APPROVAL,action_reference=review.id,requested_by="director",reason="approve")
    mvp_harness.approvals.record_decision(request_id=request.id,decision=ApprovalDecision.APPROVED,principal=test_director_principal,reason="approved")
    original=mvp_harness.approvals.authorize_gated_action
    observed=[]
    def tracked(**kwargs):
        observed.append(mvp_harness.database.current_connection)
        return original(**kwargs)
    monkeypatch.setattr(mvp_harness.approvals,"authorize_gated_action",tracked)
    approved=service.review(review.id,MethodologyReviewStatus.APPROVED,reviewer_id="director",reason="approve",request_id=request.id)
    assert approved.review_status is MethodologyReviewStatus.APPROVED
    assert len(observed)==1 and observed[0] is not None


def test_milestone_exception_approval_is_checked_inside_mutation_transaction(mvp_harness,test_director_principal,monkeypatch):
    _project(mvp_harness);service=_milestones(mvp_harness)
    milestone=service.create(project_id="p1",title="Exception",description="Blocked",actor_id="director")
    task=Task(id="blocked-tx",title="Blocked",description="Required",status=TaskStatus.READY,created_at=NOW,updated_at=NOW)
    TaskRepository(mvp_harness.database).add(task)
    service.link_task(milestone.id,task.id,actor_id="director")
    service.transition(milestone.id,ResearchMilestoneStatus.IN_PROGRESS,actor_id="director",reason="start")
    request=mvp_harness.approvals.create_request(action_type=GatedActionType.MILESTONE_COMPLETION_EXCEPTION,action_reference=milestone.id,requested_by="director",reason="exception")
    mvp_harness.approvals.record_decision(request_id=request.id,decision=ApprovalDecision.APPROVED,principal=test_director_principal,reason="approved")
    original=mvp_harness.approvals.authorize_gated_action
    observed=[]
    def tracked(**kwargs):
        observed.append(mvp_harness.database.current_connection)
        return original(**kwargs)
    monkeypatch.setattr(mvp_harness.approvals,"authorize_gated_action",tracked)
    completed=service.transition(milestone.id,ResearchMilestoneStatus.COMPLETED,actor_id="director",reason="exception",exception_reason="accepted risk",request_id=request.id)
    assert completed.status is ResearchMilestoneStatus.COMPLETED
    assert len(observed)==1 and observed[0] is not None


def test_milestone_exception_without_request_is_denied_and_audited(mvp_harness):
    from dvbaros.domain.enums import AuditEventType

    _project(mvp_harness)
    service = _milestones(mvp_harness)
    milestone = service.create(
        project_id="p1", title="Missing approval", description="Blocked", actor_id="director"
    )
    task = Task(
        id="missing-approval-task", title="Blocked", description="Required",
        status=TaskStatus.READY, created_at=NOW, updated_at=NOW,
    )
    TaskRepository(mvp_harness.database).add(task)
    service.link_task(milestone.id, task.id, actor_id="director")
    service.transition(
        milestone.id, ResearchMilestoneStatus.IN_PROGRESS,
        actor_id="director", reason="start",
    )

    with pytest.raises(MilestoneCompletionBlockedError):
        service.transition(
            milestone.id, ResearchMilestoneStatus.COMPLETED,
            actor_id="director", reason="exception requested",
            exception_reason="Project Director accepted residual risk",
        )

    assert any(
        event.event_type is AuditEventType.GATED_ACTION_DENIED
        and event.entity_id == milestone.id
        for event in mvp_harness.audit.list_recent(limit=30)
    )
    assert service._milestones.get_or_raise(milestone.id).status is ResearchMilestoneStatus.IN_PROGRESS
