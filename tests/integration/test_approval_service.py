"""Approval gate tests: default deny, explicit approval and auditable attempts."""

from __future__ import annotations

from datetime import timedelta
from itertools import count

import pytest

from dvbaros.domain.enums import (
    ApprovalDecision,
    ApprovalStatus,
    AuditActorType,
    AuditEventType,
    GatedActionType,
)
from dvbaros.persistence.database import Database
from dvbaros.persistence.repositories import (
    ApprovalDecisionRepository,
    ApprovalRequestRepository,
    AuditEventRepository,
)
from dvbaros.services.approval_service import (
    ApprovalAuthorityError,
    ApprovalDeniedError,
    ApprovalService,
    ApprovalStateError,
    DenyAllProjectDirectorAuthorityVerifier,
    VerifiedDirectorPrincipal,
)
from tests.conftest import FIXED_NOW


class StaticDirectorVerifier:
    def __init__(self, subject: str = "director-1", source: str = "trusted-test-verifier"):
        self.subject = subject
        self.source = source
        self.calls: list[object] = []

    def verify_project_director(self, principal: object) -> VerifiedDirectorPrincipal:
        self.calls.append(principal)
        return VerifiedDirectorPrincipal(subject=self.subject, verification_source=self.source)


class TypedPrincipalOnlyVerifier:
    """Trust boundary that only accepts a caller-independent typed principal."""

    def verify_project_director(self, principal: object) -> VerifiedDirectorPrincipal:
        if not isinstance(principal, VerifiedDirectorPrincipal):
            raise ApprovalAuthorityError("untrusted principal")
        return VerifiedDirectorPrincipal(
            subject=principal.subject,
            verification_source="trusted-test-verifier",
            issued_at=principal.issued_at,
        )


class ExplodingVerifier:
    def verify_project_director(self, principal: object) -> VerifiedDirectorPrincipal:
        raise RuntimeError("verifier backend unavailable")


class InvalidVerifier:
    def verify_project_director(self, principal: object) -> object:
        return {"subject": "director", "verified": True}


def build_service(
    database: Database,
    clock_state: dict[str, object],
    *,
    authority_verifier=None,
) -> ApprovalService:
    ids = count(1)
    return ApprovalService(
        database,
        authority_verifier=authority_verifier,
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
    verifier = StaticDirectorVerifier()
    service = build_service(memory_database, clock_state, authority_verifier=verifier)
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
        principal={"subject": "director-claim"},  # opaque to service; verifier decides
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
    service = build_service(memory_database, clock_state, authority_verifier=StaticDirectorVerifier())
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
        principal="director-claim",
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
            principal="director-claim",
            reason="Late approval",
        )


def test_expired_or_mismatched_approval_is_denied(memory_database: Database) -> None:
    clock_state: dict[str, object] = {"now": FIXED_NOW}
    service = build_service(memory_database, clock_state, authority_verifier=StaticDirectorVerifier())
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
        principal="director-claim",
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


def test_no_verifier_configured_denies_and_audits(memory_database: Database) -> None:
    clock_state: dict[str, object] = {"now": FIXED_NOW}
    service = build_service(memory_database, clock_state)
    request = service.create_request(
        action_type=GatedActionType.GITHUB_MERGE,
        action_reference="pr-no-verifier",
        requested_by="coding-agent",
        reason="No trusted verifier configured",
        request_id="approval-no-verifier",
    )
    with pytest.raises(ApprovalAuthorityError):
        service.record_decision(
            request_id=request.id,
            decision=ApprovalDecision.APPROVED,
            principal="director",
            reason="Attempted self-approval",
        )
    assert service.is_authorized(
        request_id=request.id,
        action_type=GatedActionType.GITHUB_MERGE,
        action_reference="pr-no-verifier",
    ) is False
    assert _request_status(memory_database, request.id) is ApprovalStatus.PENDING
    assert _decision_count(memory_database, request.id) == 0
    rejected = _audit(memory_database, AuditEventType.APPROVAL_DECISION_REJECTED)
    assert len(rejected) == 1
    assert rejected[0].actor_type is AuditActorType.UNKNOWN
    assert rejected[0].actor_id.startswith("unverified:")
    assert rejected[0].metadata["attempted_subject_unverified"].startswith("unverified:")


def test_forged_identity_cannot_approve(memory_database: Database) -> None:
    clock_state: dict[str, object] = {"now": FIXED_NOW}
    service = build_service(
        memory_database, clock_state, authority_verifier=TypedPrincipalOnlyVerifier()
    )
    request = service.create_request(
        action_type=GatedActionType.GITHUB_MERGE,
        action_reference="pr-forged",
        requested_by="coding-agent",
        reason="Forged identity",
        request_id="approval-forged",
    )
    forged = {
        "subject": "director-1",
        "actor_type": "project_director",
        "verified": True,
    }
    with pytest.raises(ApprovalAuthorityError):
        service.record_decision(
            request_id=request.id,
            decision=ApprovalDecision.APPROVED,
            principal=forged,
            reason="Forged",
        )
    assert _request_status(memory_database, request.id) is ApprovalStatus.PENDING
    assert _decision_count(memory_database, request.id) == 0
    assert service.is_authorized(
        request_id=request.id,
        action_type=GatedActionType.GITHUB_MERGE,
        action_reference="pr-forged",
    ) is False


@pytest.mark.parametrize(
    "verifier",
    [ExplodingVerifier(), InvalidVerifier()],
    ids=["verifier-raises", "verifier-returns-invalid-principal"],
)
def test_verifier_failure_is_denied(memory_database: Database, verifier) -> None:
    clock_state: dict[str, object] = {"now": FIXED_NOW}
    service = build_service(memory_database, clock_state, authority_verifier=verifier)
    request = service.create_request(
        action_type=GatedActionType.GITHUB_MERGE,
        action_reference="pr-verifier-failure",
        requested_by="coding-agent",
        reason="Verifier failure",
        request_id="approval-verifier-failure",
    )
    with pytest.raises(ApprovalAuthorityError):
        service.record_decision(
            request_id=request.id,
            decision=ApprovalDecision.APPROVED,
            principal="director-claim",
            reason="Verifier failure",
        )
    assert _request_status(memory_database, request.id) is ApprovalStatus.PENDING
    assert _decision_count(memory_database, request.id) == 0
    assert len(_audit(memory_database, AuditEventType.APPROVAL_DECISION_REJECTED)) == 1


def test_verified_principal_is_the_only_director_attribution(memory_database: Database) -> None:
    clock_state: dict[str, object] = {"now": FIXED_NOW}
    verifier = StaticDirectorVerifier(subject="verified-director", source="trusted-test-verifier")
    service = build_service(memory_database, clock_state, authority_verifier=verifier)
    request = service.create_request(
        action_type=GatedActionType.GITHUB_MERGE,
        action_reference="pr-verified",
        requested_by="coding-agent",
        reason="Verified principal",
        request_id="approval-verified",
    )
    decision = service.record_decision(
        request_id=request.id,
        decision=ApprovalDecision.APPROVED,
        principal={"subject": "untrusted-claim"},
        reason="Approved by trusted verifier",
        decision_id="decision-verified",
    )
    assert decision.decided_by == "verified-director"
    recorded = _audit(memory_database, AuditEventType.APPROVAL_DECISION_RECORDED)
    assert len(recorded) == 1
    assert recorded[0].actor_type is AuditActorType.PROJECT_DIRECTOR
    assert recorded[0].actor_id == "verified-director"
    assert len(_audit(memory_database, AuditEventType.APPROVAL_DECISION_REJECTED)) == 0

    called: list[str] = []
    result = service.execute_gated_action(
        request_id=request.id,
        action_type=GatedActionType.GITHUB_MERGE,
        action_reference="pr-verified",
        actor_id="coding-agent",
        action=lambda: called.append("ran") or "done",
    )
    assert result == "done"
    assert called == ["ran"]


def _request_status(database: Database, request_id: str) -> ApprovalStatus | None:
    request = ApprovalRequestRepository(database).get(request_id)
    return request.status if request is not None else None


def _decision_count(database: Database, request_id: str) -> int:
    return 1 if ApprovalDecisionRepository(database).get_for_request(request_id) is not None else 0


def _audit(database: Database, event_type: AuditEventType):
    return AuditEventRepository(database).list(event_type=event_type)
