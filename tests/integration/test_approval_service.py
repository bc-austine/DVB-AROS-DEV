"""Approval gate tests: default deny, explicit approval and auditable attempts."""

from __future__ import annotations

from datetime import timedelta
from itertools import count

import pytest

from dvbaros.domain.enums import (
    ApprovalDecision,
    AuditEventType,
    GatedActionType,
)
from dvbaros.persistence.database import Database
from dvbaros.persistence.repositories import AuditEventRepository
from dvbaros.services.approval_service import (
    ApprovalDeniedError,
    ApprovalService,
    ApprovalStateError,
)
from tests.conftest import FIXED_NOW


def build_service(database: Database, clock_state: dict[str, object]) -> ApprovalService:
    ids = count(1)
    return ApprovalService(
        database,
        id_factory=lambda: f"id-{next(ids)}",
        clock=lambda: clock_state["now"],  # type: ignore[return-value]
    )


def test_gated_action_defaults_to_deny_and_records_attempt(memory_database: Database) -> None:
    clock_state: dict[str, object] = {"now": FIXED_NOW}
    service = build_service(memory_database, clock_state)
    audit = AuditEventRepository(memory_database)

    called: list[str] = []
    with pytest.raises(ApprovalDeniedError):
        service.execute_gated_action(
            request_id="missing-request",
            action_type=GatedActionType.GITHUB_MERGE,
            action_reference="pr-7",
            actor_id="coding-agent",
            action=lambda: called.append("ran"),
        )
    assert called == []
    denied = audit.list(event_type=AuditEventType.GATED_ACTION_DENIED)
    assert len(denied) == 1
    assert denied[0].metadata["allowed"] is False


def test_approved_action_runs_only_after_recorded_decision(memory_database: Database) -> None:
    clock_state: dict[str, object] = {"now": FIXED_NOW}
    service = build_service(memory_database, clock_state)
    audit = AuditEventRepository(memory_database)

    request = service.create_request(
        action_type=GatedActionType.GITHUB_MERGE,
        action_reference="pr-8",
        requested_by="coding-agent",
        reason="Ready for review",
        request_id="approval-8",
        correlation_id="corr-8",
    )
    assert request.status.value == "pending"
    assert service.is_authorized(
        request_id=request.id,
        action_type=GatedActionType.GITHUB_MERGE,
        action_reference="pr-8",
    ) is False

    service.record_decision(
        request_id=request.id,
        decision=ApprovalDecision.APPROVED,
        decided_by="director",
        reason="Approved after review",
        decision_id="decision-8",
    )
    assert service.is_authorized(
        request_id=request.id,
        action_type=GatedActionType.GITHUB_MERGE,
        action_reference="pr-8",
    ) is True

    called: list[str] = []
    result = service.execute_gated_action(
        request_id=request.id,
        action_type=GatedActionType.GITHUB_MERGE,
        action_reference="pr-8",
        actor_id="coding-agent",
        action=lambda: called.append("ran") or "done",
    )
    assert result == "done"
    assert called == ["ran"]
    assert len(audit.list(event_type=AuditEventType.GATED_ACTION_ALLOWED)) == 1
    assert len(audit.list(event_type=AuditEventType.APPROVAL_DECISION_RECORDED)) == 1


def test_denied_decision_and_second_decision_are_blocked(memory_database: Database) -> None:
    clock_state: dict[str, object] = {"now": FIXED_NOW}
    service = build_service(memory_database, clock_state)
    request = service.create_request(
        action_type=GatedActionType.PRODUCTION_DEPLOYMENT,
        action_reference="deployment-1",
        requested_by="coding-agent",
        reason="Needs approval",
        request_id="approval-9",
    )
    service.record_decision(
        request_id=request.id,
        decision=ApprovalDecision.DENIED,
        decided_by="director",
        reason="Not ready",
    )
    assert service.is_authorized(
        request_id=request.id,
        action_type=GatedActionType.PRODUCTION_DEPLOYMENT,
        action_reference="deployment-1",
    ) is False
    with pytest.raises(ApprovalStateError):
        service.record_decision(
            request_id=request.id,
            decision=ApprovalDecision.APPROVED,
            decided_by="director",
            reason="Late approval",
        )


def test_expired_or_mismatched_approval_is_denied(memory_database: Database) -> None:
    clock_state: dict[str, object] = {"now": FIXED_NOW}
    service = build_service(memory_database, clock_state)
    request = service.create_request(
        action_type=GatedActionType.PAID_SPENDING,
        action_reference="purchase-1",
        requested_by="coding-agent",
        reason="Would require budget approval",
        request_id="approval-10",
        expires_at=FIXED_NOW + timedelta(minutes=10),
    )
    service.record_decision(
        request_id=request.id,
        decision=ApprovalDecision.APPROVED,
        decided_by="director",
        reason="Conditional approval",
    )
    assert service.is_authorized(
        request_id=request.id,
        action_type=GatedActionType.PAID_SPENDING,
        action_reference="wrong-reference",
    ) is False
    assert service.is_authorized(
        request_id=request.id,
        action_type=GatedActionType.GITHUB_MERGE,
        action_reference="purchase-1",
    ) is False

    clock_state["now"] = FIXED_NOW + timedelta(minutes=11)
    assert service.is_authorized(
        request_id=request.id,
        action_type=GatedActionType.PAID_SPENDING,
        action_reference="purchase-1",
    ) is False
