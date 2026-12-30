"""Research project repository and governance service tests."""
from datetime import datetime,timezone
import pytest
from dvbaros.domain.enums import ApprovalDecision,GatedActionType,ResearchProjectStatus,AuditEventType
from dvbaros.persistence.research_project_repository import ResearchProjectRepository
from dvbaros.services.research_project_service import ResearchProjectService
from dvbaros.services.approval_service import ApprovalDeniedError
NOW=datetime(2026,12,29,12,0,tzinfo=timezone.utc)

def _service(h):
    return ResearchProjectService(h.database,ResearchProjectRepository(h.database),h.approvals,h.audit,id_factory=lambda:"project-1",clock=lambda:NOW)

def _approved_request(h,action,ref,principal):
    request=h.approvals.create_request(action_type=action,action_reference=ref,requested_by="director",reason="approved test action")
    h.approvals.record_decision(request_id=request.id,decision=ApprovalDecision.APPROVED,principal=principal,reason="test-only approval")
    return request.id

def test_project_creation_persists_and_audits(mvp_harness):
    service=_service(mvp_harness)
    project=service.create(title="Study",summary="Summary",domain="computing",owner_id="director",scope="Bounded",actor_id="director")
    assert service.get(project.id)==project
    assert mvp_harness.audit.list_recent(limit=1)[0].event_type is AuditEventType.RESEARCH_PROJECT_CREATED

def test_activation_requires_matching_project_director_approval(mvp_harness,test_director_principal):
    service=_service(mvp_harness)
    service.create(title="Study",summary="Summary",domain="computing",owner_id="director",scope="Bounded",actor_id="director")
    service.transition("project-1",ResearchProjectStatus.PLANNING,actor_id="director",reason="plan")
    with pytest.raises(ApprovalDeniedError):
        service.transition("project-1",ResearchProjectStatus.ACTIVE,actor_id="director",reason="activate")
    assert any(event.event_type is AuditEventType.GATED_ACTION_DENIED and event.entity_id == "project-1" for event in mvp_harness.audit.list_recent(limit=20))
    request=_approved_request(mvp_harness,GatedActionType.RESEARCH_PROJECT_ACTIVATION,"project-1",test_director_principal)
    active=service.transition("project-1",ResearchProjectStatus.ACTIVE,actor_id="director",reason="activate",request_id=request)
    assert active.status is ResearchProjectStatus.ACTIVE

def test_scope_change_requires_approval_and_is_audited(mvp_harness,test_director_principal):
    service=_service(mvp_harness)
    service.create(title="Study",summary="Summary",domain="computing",owner_id="director",scope="Old",actor_id="director")
    request=_approved_request(mvp_harness,GatedActionType.RESEARCH_PROJECT_SCOPE_CHANGE,"project-1",test_director_principal)
    updated=service.change_scope("project-1","New",actor_id="director",reason="scope approved",request_id=request)
    assert updated.scope=="New"
    assert any(event.event_type is AuditEventType.RESEARCH_PROJECT_SCOPE_CHANGED for event in mvp_harness.audit.list_recent(limit=10))

def test_repository_filtering_and_duplicate_rejection(mvp_harness):
    from dvbaros.persistence.errors import DuplicateRecordError
    service=_service(mvp_harness)
    project=service.create(title="Study",summary="Summary",domain="computing",owner_id="director",scope="Bounded",actor_id="director")
    repo=ResearchProjectRepository(mvp_harness.database)
    assert repo.list(status=ResearchProjectStatus.DRAFT,owner_id="director")==[project]
    with pytest.raises(DuplicateRecordError):repo.add(project)


def test_repository_rejects_unapproved_project_content_mutation(mvp_harness):
    service=_service(mvp_harness)
    project=service.create(title="Study",summary="Summary",domain="computing",owner_id="director",scope="Old",actor_id="director")
    repository=ResearchProjectRepository(mvp_harness.database)
    with pytest.raises(ValueError):repository.update(project.model_copy(update={"scope":"Bypassed"}))
    with pytest.raises(ValueError):repository.update(project.model_copy(update={"owner_id":"attacker"}))
    assert repository.get_or_raise(project.id).scope=="Old"


def test_project_audit_uses_injected_audit_service_providers(mvp_harness):
    from dvbaros.persistence.repositories import AuditEventRepository
    from dvbaros.services.audit_service import AuditService

    audit_repository = AuditEventRepository(mvp_harness.database)
    audit = AuditService(
        mvp_harness.database,
        repository=audit_repository,
        id_factory=lambda: "deterministic-project-audit",
        clock=lambda: NOW,
    )
    service = ResearchProjectService(
        mvp_harness.database,
        ResearchProjectRepository(mvp_harness.database),
        mvp_harness.approvals,
        audit,
        id_factory=lambda: "project-audit-test",
        clock=lambda: NOW,
    )

    project = service.create(
        title="Audit injection",
        summary="Verify configured audit providers",
        domain="computing",
        owner_id="director",
        scope="Test scope",
        actor_id="director",
    )

    events = audit_repository.list(
        entity_type="research_project", entity_id=project.id
    )
    assert len(events) == 1
    assert events[0].id == "deterministic-project-audit"
    assert events[0].occurred_at == NOW

def test_project_approval_is_checked_inside_mutation_transaction(mvp_harness,test_director_principal,monkeypatch):
    service=_service(mvp_harness)
    service.create(title="Study",summary="Summary",domain="computing",owner_id="director",scope="Bounded",actor_id="director")
    service.transition("project-1",ResearchProjectStatus.PLANNING,actor_id="director",reason="plan")
    request=_approved_request(mvp_harness,GatedActionType.RESEARCH_PROJECT_ACTIVATION,"project-1",test_director_principal)
    original=mvp_harness.approvals.authorize_gated_action
    observed=[]
    def tracked(**kwargs):
        observed.append(mvp_harness.database.current_connection)
        return original(**kwargs)
    monkeypatch.setattr(mvp_harness.approvals,"authorize_gated_action",tracked)
    active=service.transition("project-1",ResearchProjectStatus.ACTIVE,actor_id="director",reason="activate",request_id=request)
    assert active.status is ResearchProjectStatus.ACTIVE
    assert len(observed)==1 and observed[0] is not None
