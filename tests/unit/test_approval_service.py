"""Approval authority, expiry and audit integrity regression tests."""

from __future__ import annotations

from datetime import timedelta

import pytest

from tests.conftest import (
    FIXED_NOW,
    TestOnlyDirectorVerifier as _TestOnlyDirectorVerifier,
    TestOnlyPrincipal as _TestOnlyPrincipal,
    approve_for_test,
)
from dvbaros.domain.enums import (
    ApprovalDecision,
    ApprovalStatus,
    AuditActorType,
    AuditEventType,
    GatedActionType,
)
from dvbaros.services.approval_service import (
    ApprovalAuthorityError,
    ApprovalService,
    ApprovalStateError,
)


def _request(harness, *, request_id: str = "APR-TEST", expires_at=None):
    return harness.approvals.create_request(
        action_type=GatedActionType.OPERATIONAL_TASK_EXECUTION,
        action_reference="TASK-APPROVAL",
        requested_by="test-agent",
        reason="approval service regression test",
        request_id=request_id,
        expires_at=expires_at,
    )


def test_unverified_principal_value_is_never_written_to_audit(mvp_harness) -> None:
    request = _request(mvp_harness, request_id="APR-UNVERIFIED")
    supplied_secret = "ghp_test-secret-should-not-persist"

    with pytest.raises(ApprovalAuthorityError):
        mvp_harness.approvals.record_decision(
            request_id=request.id,
            decision=ApprovalDecision.APPROVED,
            principal=supplied_secret,
            reason="forged request",
        )

    rejected = mvp_harness.audit_events.list(
        event_type=AuditEventType.APPROVAL_DECISION_REJECTED
    )
    assert len(rejected) == 1
    assert rejected[0].actor_type is AuditActorType.UNKNOWN
    assert rejected[0].actor_id == "unverified:str"
    assert supplied_secret not in rejected[0].actor_id
    assert supplied_secret not in str(rejected[0].metadata)
    assert mvp_harness.approval_decisions.get_for_request(request.id) is None
    assert mvp_harness.approval_requests.get(request.id).status is ApprovalStatus.PENDING


def test_expired_request_cannot_be_approved_and_is_marked_expired(mvp_harness) -> None:
    request = _request(
        mvp_harness,
        request_id="APR-EXPIRED",
        expires_at=FIXED_NOW + timedelta(minutes=1),
    )
    expired_service = ApprovalService(
        mvp_harness.database,
        authority_verifier=_TestOnlyDirectorVerifier(),
        clock=lambda: FIXED_NOW + timedelta(minutes=1),
    )

    with pytest.raises(ApprovalStateError, match="has expired"):
        expired_service.record_decision(
            request_id=request.id,
            decision=ApprovalDecision.APPROVED,
            principal=_TestOnlyPrincipal(),
            reason="late approval attempt",
        )

    persisted = mvp_harness.approval_requests.get(request.id)
    assert persisted is not None
    assert persisted.status is ApprovalStatus.EXPIRED
    assert mvp_harness.approval_decisions.get_for_request(request.id) is None
    rejected = mvp_harness.audit_events.list(
        event_type=AuditEventType.APPROVAL_DECISION_REJECTED
    )
    assert any(
        event.entity_id == request.id
        and event.metadata.get("reason") == "approval_request_expired"
        for event in rejected
    )


def test_decision_and_request_status_roll_back_if_audit_write_fails(
    mvp_harness, monkeypatch
) -> None:
    request = _request(mvp_harness, request_id="APR-ATOMIC")
    original_record = mvp_harness.audit.record

    def fail_on_decision(**kwargs):
        if kwargs["event_type"] is AuditEventType.APPROVAL_DECISION_RECORDED:
            raise RuntimeError("simulated approval audit failure")
        return original_record(**kwargs)

    monkeypatch.setattr(mvp_harness.audit, "record", fail_on_decision)
    with pytest.raises(RuntimeError, match="simulated approval audit failure"):
        mvp_harness.approvals.record_decision(
            request_id=request.id,
            decision=ApprovalDecision.APPROVED,
            principal=_TestOnlyPrincipal(),
            reason="test-only approval",
        )

    persisted = mvp_harness.approval_requests.get(request.id)
    assert persisted is not None
    assert persisted.status is ApprovalStatus.PENDING
    assert mvp_harness.approval_decisions.get_for_request(request.id) is None
    assert mvp_harness.audit_events.list(
        event_type=AuditEventType.APPROVAL_DECISION_RECORDED
    ) == []


def test_approval_authorisation_requires_exact_request_action_and_reference(
    mvp_harness,
) -> None:
    request_id = approve_for_test(mvp_harness, "TASK-APPROVAL")

    assert mvp_harness.approvals.is_authorized(
        request_id=request_id,
        action_type=GatedActionType.OPERATIONAL_TASK_EXECUTION,
        action_reference="TASK-APPROVAL",
    )
    assert not mvp_harness.approvals.is_authorized(
        request_id=request_id,
        action_type=GatedActionType.PRODUCTION_DEPLOYMENT,
        action_reference="TASK-APPROVAL",
    )
    assert not mvp_harness.approvals.is_authorized(
        request_id=request_id,
        action_type=GatedActionType.OPERATIONAL_TASK_EXECUTION,
        action_reference="OTHER-TASK",
    )
    assert not mvp_harness.approvals.is_authorized(
        request_id="missing-request",
        action_type=GatedActionType.OPERATIONAL_TASK_EXECUTION,
        action_reference="TASK-APPROVAL",
    )


def test_approval_request_and_audit_creation_roll_back_together(
    mvp_harness, monkeypatch
) -> None:
    original_record = mvp_harness.audit.record

    def fail_on_request(**kwargs):
        if kwargs["event_type"] is AuditEventType.APPROVAL_REQUEST_CREATED:
            raise RuntimeError("simulated request audit failure")
        return original_record(**kwargs)

    monkeypatch.setattr(mvp_harness.audit, "record", fail_on_request)
    with pytest.raises(RuntimeError, match="simulated request audit failure"):
        _request(mvp_harness, request_id="APR-CREATE-ATOMIC")

    assert mvp_harness.approval_requests.get("APR-CREATE-ATOMIC") is None
    assert mvp_harness.audit_events.list(
        event_type=AuditEventType.APPROVAL_REQUEST_CREATED
    ) == []


def test_untyped_decision_value_is_rejected_without_state_change(mvp_harness) -> None:
    request = _request(mvp_harness, request_id="APR-UNTYPED")

    with pytest.raises(ApprovalStateError, match="typed ApprovalDecision"):
        mvp_harness.approvals.record_decision(
            request_id=request.id,
            decision="approved",
            principal=_TestOnlyPrincipal(),
            reason="untyped decision must be rejected",
        )

    persisted = mvp_harness.approval_requests.get(request.id)
    assert persisted is not None
    assert persisted.status is ApprovalStatus.PENDING
    assert mvp_harness.approval_decisions.get_for_request(request.id) is None


def test_gated_authorisation_uses_callers_active_transaction(mvp_harness, monkeypatch) -> None:
    request_id = approve_for_test(mvp_harness, "TASK-APPROVAL")
    observed = []
    approval_requests = mvp_harness.approvals._requests
    approval_decisions = mvp_harness.approvals._decisions
    approval_audit = mvp_harness.approvals._audit
    original_get = approval_requests.get
    original_decision = approval_decisions.get_for_request
    original_audit = approval_audit.record

    def tracked_get(request_id, *, connection=None):
        observed.append(("request", connection, mvp_harness.database.current_connection))
        return original_get(request_id, connection=connection)

    def tracked_decision(request_id, *, connection=None):
        observed.append(("decision", connection, mvp_harness.database.current_connection))
        return original_decision(request_id, connection=connection)

    def tracked_audit(**kwargs):
        observed.append(("audit", kwargs.get("connection"), mvp_harness.database.current_connection))
        return original_audit(**kwargs)

    monkeypatch.setattr(approval_requests, "get", tracked_get)
    monkeypatch.setattr(approval_decisions, "get_for_request", tracked_decision)
    monkeypatch.setattr(approval_audit, "record", tracked_audit)

    with mvp_harness.database.transaction() as connection:
        assert mvp_harness.approvals.authorize_gated_action(
            request_id=request_id,
            action_type=GatedActionType.OPERATIONAL_TASK_EXECUTION,
            action_reference="TASK-APPROVAL",
            actor_id="agent",
        )

    assert [item[0] for item in observed] == ["request", "decision", "audit"]
    assert all(item[1] is connection and item[2] is connection for item in observed)
