"""Orchestrator state machine, dependency gating and approval enforcement."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from tests.conftest import FIXED_NOW, approve_for_test
from dvbaros.domain.enums import (
    AuditActorType,
    AuditEventType,
    GatedActionType,
    EvidenceStatus,
    TaskStatus,
)
from dvbaros.domain.models import EvidenceRecord, Specialist, SpecialistRole, SpecialistStatus
from dvbaros.services.approval_service import ApprovalAuthorityError, ApprovalDecision
from dvbaros.services.quality_gate import QualityCommandProfile
from dvbaros.services.orchestrator import (
    ApprovalRequiredError,
    InvalidTransitionError,
    OrchestratorError,
    TaskBlockedError,
)


def _register_specialist(harness: SimpleNamespace, specialist_id: str = "S-1") -> None:
    harness.workforce.register(
        Specialist(
            id=specialist_id,
            role=SpecialistRole.VERIFICATION_ENGINEER,
            display_name="Verification Engineer",
            instructions="Verify bounded work",
            status=SpecialistStatus.ACTIVE,
        )
    )


def _enqueue(harness: SimpleNamespace, task_id: str) -> str:
    request_id = approve_for_test(harness, task_id)
    harness.orchestrator.enqueue(
        task_id=task_id,
        title=f"Task {task_id}",
        description="local deterministic work",
        request_id=request_id,
        actor_id="test-agent",
    )
    return request_id


def _complete(harness: SimpleNamespace, task_id: str, request_id: str) -> None:
    harness.orchestrator.dispatch(
        task_id,
        request_id=request_id,
        specialist_id="S-1",
        actor_id="test-agent",
    )
    harness.orchestrator.submit_result(task_id, actor_id="test-agent")
    harness.gate.run(task_id, profile=QualityCommandProfile.PIP_CHECK)
    harness.orchestrator.accept(
        task_id, request_id=request_id, actor_id="test-agent"
    )


def test_enqueue_fails_closed_without_recorded_approval(
    mvp_harness: SimpleNamespace,
) -> None:
    request = mvp_harness.approvals.create_request(
        action_type=GatedActionType.OPERATIONAL_TASK_EXECUTION,
        action_reference="T-NO-APPROVAL",
        requested_by="test-agent",
        reason="pending decision",
    )
    with pytest.raises(ApprovalRequiredError):
        mvp_harness.orchestrator.enqueue(
            task_id="T-NO-APPROVAL",
            title="No approval",
            description="must fail closed",
            request_id=request.id,
            actor_id="test-agent",
        )
    assert mvp_harness.tasks.get("T-NO-APPROVAL") is None
    denied = mvp_harness.audit_events.list(
        event_type=AuditEventType.GATED_ACTION_DENIED
    )
    assert len(denied) == 1
    assert denied[0].actor_type is AuditActorType.CODING_AGENT
    assert denied[0].entity_id == "T-NO-APPROVAL"


def test_test_only_verifier_rejects_arbitrary_principal(
    mvp_harness: SimpleNamespace,
) -> None:
    request = mvp_harness.approvals.create_request(
        action_type=GatedActionType.OPERATIONAL_TASK_EXECUTION,
        action_reference="T-FORGED",
        requested_by="test-agent",
        reason="forged decision attempt",
    )
    with pytest.raises(ApprovalAuthorityError):
        mvp_harness.approvals.record_decision(
            request_id=request.id,
            decision=ApprovalDecision.APPROVED,
            principal="I am the director",
            reason="forged",
        )
    assert request.status.value == "pending"
    rejected = mvp_harness.audit_events.list(
        event_type=AuditEventType.APPROVAL_DECISION_REJECTED
    )
    assert len(rejected) == 1
    assert rejected[0].actor_type is AuditActorType.UNKNOWN
    assert "unverified" in rejected[0].actor_id


def test_dependency_blocker_is_enforced_and_recorded(
    mvp_harness: SimpleNamespace,
) -> None:
    _register_specialist(mvp_harness)
    prereq_request = _enqueue(mvp_harness, "T-PREREQ")
    main_request = _enqueue(mvp_harness, "T-MAIN")
    mvp_harness.dependencies.add("T-MAIN", "T-PREREQ")

    with pytest.raises(TaskBlockedError):
        mvp_harness.orchestrator.dispatch(
            "T-MAIN",
            request_id=main_request,
            specialist_id="S-1",
            actor_id="test-agent",
        )
    assert mvp_harness.orchestrator.get("T-MAIN").status is TaskStatus.BLOCKED
    checks = mvp_harness.audit_events.list(
        event_type=AuditEventType.DEPENDENCIES_CHECKED
    )
    assert checks[0].metadata["blockers"] == ["T-PREREQ"]

    _complete(mvp_harness, "T-PREREQ", prereq_request)
    mvp_harness.orchestrator.unblock("T-MAIN", actor_id="test-agent")
    dispatched = mvp_harness.orchestrator.dispatch(
        "T-MAIN",
        request_id=main_request,
        specialist_id="S-1",
        actor_id="test-agent",
    )
    assert dispatched.status is TaskStatus.IN_PROGRESS
    assert dispatched.owner_specialist_id == "S-1"


def test_shared_prerequisite_in_diamond_graph_is_not_a_cycle(
    mvp_harness: SimpleNamespace,
) -> None:
    for task_id in ("T-ROOT", "T-LEFT", "T-RIGHT", "T-SHARED"):
        _enqueue(mvp_harness, task_id)

    mvp_harness.dependencies.add("T-ROOT", "T-LEFT")
    mvp_harness.dependencies.add("T-ROOT", "T-RIGHT")
    mvp_harness.dependencies.add("T-LEFT", "T-SHARED")
    mvp_harness.dependencies.add("T-RIGHT", "T-SHARED")

    assert mvp_harness.dependencies.has_cycle("T-ROOT") is False


def test_unapproved_dispatch_cannot_block_task_or_skip_denial_audit(
    mvp_harness: SimpleNamespace,
) -> None:
    _register_specialist(mvp_harness)
    _enqueue(mvp_harness, "T-PREREQ-UNAUTH")
    _enqueue(mvp_harness, "T-MAIN-UNAUTH")
    mvp_harness.dependencies.add("T-MAIN-UNAUTH", "T-PREREQ-UNAUTH")

    with pytest.raises(ApprovalRequiredError):
        mvp_harness.orchestrator.dispatch(
            "T-MAIN-UNAUTH",
            request_id="wrong-or-missing-approval",
            specialist_id="S-1",
            actor_id="unapproved-agent",
        )

    assert (
        mvp_harness.orchestrator.get("T-MAIN-UNAUTH").status
        is TaskStatus.READY
    )
    denied = mvp_harness.audit_events.list(
        event_type=AuditEventType.GATED_ACTION_DENIED
    )
    assert len(denied) == 1
    assert denied[0].entity_id == "T-MAIN-UNAUTH"
    assert not any(
        event.entity_id == "T-MAIN-UNAUTH"
        for event in mvp_harness.audit_events.list(
            event_type=AuditEventType.DEPENDENCIES_CHECKED
        )
    )


def test_accept_rejects_older_pass_when_latest_quality_gate_failed(
    mvp_harness: SimpleNamespace,
) -> None:
    _register_specialist(mvp_harness)
    request_id = _enqueue(mvp_harness, "T-STALE-EVIDENCE")
    mvp_harness.orchestrator.dispatch(
        "T-STALE-EVIDENCE",
        request_id=request_id,
        specialist_id="S-1",
        actor_id="test-agent",
    )
    mvp_harness.orchestrator.submit_result(
        "T-STALE-EVIDENCE", actor_id="test-agent"
    )

    mvp_harness.evidence.add(
        EvidenceRecord(
            id="E-OLD-PASS",
            task_id="T-STALE-EVIDENCE",
            evidence_type="quality_gate",
            status=EvidenceStatus.PASSED,
            command="python -m pip check",
            exit_code=0,
            output_digest="old-passing-evidence",
            captured_at=FIXED_NOW,
        )
    )
    mvp_harness.evidence.add(
        EvidenceRecord(
            id="E-NEW-FAIL",
            task_id="T-STALE-EVIDENCE",
            evidence_type="quality_gate",
            status=EvidenceStatus.FAILED,
            command="python -m pip check",
            exit_code=1,
            output_digest="new-failing-evidence",
            captured_at=FIXED_NOW,
        )
    )

    with pytest.raises(
        OrchestratorError, match="no passing quality-gate evidence from its latest run"
    ):
        mvp_harness.orchestrator.accept(
            "T-STALE-EVIDENCE",
            request_id=request_id,
            actor_id="test-agent",
        )

    assert (
        mvp_harness.orchestrator.get("T-STALE-EVIDENCE").status
        is TaskStatus.VALIDATING
    )


def test_full_lifecycle_requires_evidence_and_approval(
    mvp_harness: SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _register_specialist(mvp_harness)
    request_id = _enqueue(mvp_harness, "T-1")
    mvp_harness.orchestrator.dispatch(
        "T-1",
        request_id=request_id,
        specialist_id="S-1",
        actor_id="test-agent",
    )
    mvp_harness.orchestrator.submit_result("T-1", actor_id="test-agent")

    with pytest.raises(OrchestratorError, match="no passing quality-gate evidence"):
        mvp_harness.orchestrator.accept(
            "T-1", request_id=request_id, actor_id="test-agent"
        )

    with monkeypatch.context() as patch:
        patch.setattr(
            mvp_harness.gate, "_execute", lambda command, cwd: (1, b"synthetic failure")
        )
        failing = mvp_harness.gate.run(
            "T-1", profile=QualityCommandProfile.PIP_CHECK
        )
    assert failing.status.value == "failed"
    with pytest.raises(OrchestratorError, match="no passing quality-gate evidence"):
        mvp_harness.orchestrator.accept(
            "T-1", request_id=request_id, actor_id="test-agent"
        )

    passing = mvp_harness.gate.run(
        "T-1", profile=QualityCommandProfile.PIP_CHECK
    )
    assert passing.status.value == "passed"
    completed = mvp_harness.orchestrator.accept(
        "T-1", request_id=request_id, actor_id="test-agent"
    )
    assert completed.status is TaskStatus.COMPLETED
    transitions = mvp_harness.audit_events.list(
        event_type=AuditEventType.TASK_TRANSITIONED
    )
    assert {event.metadata["to_status"] for event in transitions} >= {
        "validating",
        "ready_for_review",
        "approved",
        "completed",
    }


def test_invalid_transition_is_rejected(mvp_harness: SimpleNamespace) -> None:
    request_id = _enqueue(mvp_harness, "T-2")
    with pytest.raises(InvalidTransitionError):
        mvp_harness.orchestrator.accept(
            "T-2", request_id=request_id, actor_id="test-agent"
        )
