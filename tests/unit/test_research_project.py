"""Research project domain invariants and lifecycle contract tests."""
from datetime import datetime, timezone
import pytest
from pydantic import ValidationError
from dvbaros.domain.enums import ResearchProjectStatus, ResearchQuestionStatus, MethodologyReviewStatus, ResearchMilestoneStatus
from dvbaros.domain.research_project import (
    DatasetVersion, MilestoneDependency, ResearchMethodologyVersion, ResearchMilestone,
    ResearchProject, ResearchQuestion, PROJECT_TRANSITIONS, QUESTION_TRANSITIONS,
    METHODOLOGY_TRANSITIONS, MILESTONE_TRANSITIONS, transition_allowed,
)
NOW=datetime(2026,12,29,12,0,tzinfo=timezone.utc)

def test_project_contract_and_timestamp_validation():
    project=ResearchProject(id="p1",title="Study",summary="A study",domain="computing",owner_id="director",scope="Bounded scope",created_at=NOW,updated_at=NOW)
    assert project.status is ResearchProjectStatus.DRAFT
    with pytest.raises(ValidationError):
        ResearchProject(id="p2",title="Study",summary="A study",domain="computing",owner_id="director",scope="Scope",created_at=NOW,updated_at=datetime(2026,12,28,tzinfo=timezone.utc))

@pytest.mark.parametrize("transitions,current,target",[
    (PROJECT_TRANSITIONS,ResearchProjectStatus.DRAFT,ResearchProjectStatus.PLANNING),
    (PROJECT_TRANSITIONS,ResearchProjectStatus.ACTIVE,ResearchProjectStatus.COMPLETED),
    (QUESTION_TRANSITIONS,ResearchQuestionStatus.ACTIVE,ResearchQuestionStatus.ANSWERED),
    (METHODOLOGY_TRANSITIONS,MethodologyReviewStatus.IN_REVIEW,MethodologyReviewStatus.APPROVED),
    (MILESTONE_TRANSITIONS,ResearchMilestoneStatus.COMPLETED,ResearchMilestoneStatus.IN_PROGRESS),
])
def test_approved_lifecycle_edges(transitions,current,target):
    assert transition_allowed(transitions,current,target)

@pytest.mark.parametrize("transitions,current,target",[
    (PROJECT_TRANSITIONS,ResearchProjectStatus.ARCHIVED,ResearchProjectStatus.ACTIVE),
    (QUESTION_TRANSITIONS,ResearchQuestionStatus.CLOSED,ResearchQuestionStatus.ACTIVE),
    (METHODOLOGY_TRANSITIONS,MethodologyReviewStatus.APPROVED,MethodologyReviewStatus.DRAFT),
    (MILESTONE_TRANSITIONS,ResearchMilestoneStatus.CANCELLED,ResearchMilestoneStatus.COMPLETED),
])
def test_forbidden_lifecycle_edges(transitions,current,target):
    assert not transition_allowed(transitions,current,target)

def test_answered_question_requires_outcome_summary():
    with pytest.raises(ValidationError):
        ResearchQuestion(id="q1",project_id="p1",question="Why?",rationale="Important",status="answered")
    q=ResearchQuestion(id="q2",project_id="p1",question="Why?",rationale="Important",status="answered",outcome_summary="Evidence supports answer")
    assert q.outcome_summary

def test_methodology_review_requires_auditable_reviewer():
    with pytest.raises(ValidationError):
        ResearchMethodologyVersion(id="m1",project_id="p1",version=1,title="Methods",approach="Mixed",planned_methods=["survey"],created_by="director",review_status="approved")
    approved=ResearchMethodologyVersion(id="m2",project_id="p1",version=1,title="Methods",approach="Mixed",planned_methods=["survey"],created_by="director",review_status="approved",reviewed_at=NOW,reviewed_by="director")
    assert approved.review_status is MethodologyReviewStatus.APPROVED

def test_milestone_completion_requires_timestamp_and_evidence_criteria():
    with pytest.raises(ValidationError):
        ResearchMilestone(id="ms1",project_id="p1",title="Milestone",description="Deliver",status="completed")
    with pytest.raises(ValidationError):
        ResearchMilestone(id="ms2",project_id="p1",title="Milestone",description="Deliver",completion_evidence_required=True)
    milestone=ResearchMilestone(id="ms3",project_id="p1",title="Milestone",description="Deliver",completion_evidence_required=True,acceptance_criteria=["reviewed report"])
    assert milestone.completion_evidence_required

def test_milestone_self_dependency_is_rejected():
    with pytest.raises(ValidationError):
        MilestoneDependency(id="d1",milestone_id="m1",depends_on_milestone_id="m1",created_by="director")

def test_dataset_version_requires_sha256_digest_shape():
    with pytest.raises(ValidationError):
        DatasetVersion(id="dv1",dataset_id="d1",version="1",manifest_schema_version=1,manifest_digest="bad",manifest_json="{}",created_by="director")
    record=DatasetVersion(id="dv2",dataset_id="d1",version="1",manifest_schema_version=1,manifest_digest="a"*64,manifest_json="{}",created_by="director")
    assert len(record.manifest_digest)==64
