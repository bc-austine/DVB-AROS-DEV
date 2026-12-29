"""Fail-closed approval primitives with no external side effects."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol, TypeVar, runtime_checkable

from dvbaros.domain.enums import (
    ApprovalDecision,
    ApprovalStatus,
    AuditActorType,
    AuditEventType,
    GatedActionType,
)
from dvbaros.domain.models import (
    ApprovalDecisionRecord,
    ApprovalRequest,
    JsonObject,
    utc_now,
)
from dvbaros.persistence.database import Database
from dvbaros.persistence.ports import ApprovalDecisionRepositoryPort, ApprovalRequestRepositoryPort
from dvbaros.persistence.repositories import (
    ApprovalDecisionRepository,
    ApprovalRequestRepository,
)
from dvbaros.redaction import SafeMessageError
from dvbaros.services.audit_service import AuditService

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class VerifiedDirectorPrincipal:
    """Verified principal returned only by a trusted authority verifier."""

    subject: str
    verification_source: str
    issued_at: datetime | None = None


@runtime_checkable
class ProjectDirectorAuthorityVerifier(Protocol):
    """Trusted boundary for Project Director authority.

    Phase 1 does not implement real authentication. Callers must supply a trusted
    verifier at service composition time; the default is fail-closed.
    """

    def verify_project_director(self, principal: object) -> VerifiedDirectorPrincipal:
        """Return a verified principal or raise. Must not grant authority by string."""


class DenyAllProjectDirectorAuthorityVerifier:
    """Default fail-closed verifier used when no trusted verifier is configured."""

    def verify_project_director(self, principal: object) -> VerifiedDirectorPrincipal:
        raise ApprovalAuthorityError("Project Director authority is not verified")


class ApprovalError(SafeMessageError):
    """Base class for approval-governance failures with redacted messages."""


class ApprovalStateError(ApprovalError):
    """Raised when an approval request cannot transition as requested."""


class ApprovalDeniedError(ApprovalError):
    """Raised when a gated action lacks recorded, authorised approval."""


class ApprovalAuthorityError(ApprovalDeniedError):
    """Raised when Project Director authority cannot be verified."""


def _principal_subject_for_audit(principal: object) -> str:
    """Return only the principal's type; never persist unverified input values."""
    return f"unverified:{type(principal).__name__}"


class ApprovalService:
    def __init__(
        self,
        database: Database,
        requests: ApprovalRequestRepositoryPort | None = None,
        decisions: ApprovalDecisionRepositoryPort | None = None,
        audit: AuditService | None = None,
        *,
        authority_verifier: ProjectDirectorAuthorityVerifier | None = None,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._database = database
        self._requests = requests or ApprovalRequestRepository(database)
        self._decisions = decisions or ApprovalDecisionRepository(database)
        self._audit = audit or AuditService(database)
        self._authority_verifier = authority_verifier or DenyAllProjectDirectorAuthorityVerifier()
        self._id_factory = id_factory or (lambda: str(uuid.uuid4()))
        self._clock = clock or utc_now

    def create_request(
        self,
        *,
        action_type: GatedActionType,
        action_reference: str,
        requested_by: str,
        reason: str,
        request_id: str | None = None,
        expires_at: datetime | None = None,
        metadata: JsonObject | None = None,
        correlation_id: str | None = None,
    ) -> ApprovalRequest:
        request = ApprovalRequest(
            id=request_id or self._id_factory(),
            action_type=action_type,
            action_reference=action_reference,
            requested_by=requested_by,
            reason=reason,
            status=ApprovalStatus.PENDING,
            created_at=self._clock(),
            expires_at=expires_at,
            metadata=metadata or {},
        )
        with self._database.transaction() as connection:
            self._requests.add(request, connection=connection)
            self._audit.record(
                event_type=AuditEventType.APPROVAL_REQUEST_CREATED,
                actor_id=requested_by,
                actor_type=AuditActorType.CODING_AGENT,
                entity_type="approval_request",
                entity_id=request.id,
                metadata={
                    "action_type": action_type.value,
                    "action_reference": action_reference,
                    "status": request.status.value,
                },
                correlation_id=correlation_id,
            )
        return request

    def record_decision(
        self,
        *,
        request_id: str,
        decision: ApprovalDecision,
        principal: object,
        reason: str,
        decision_id: str | None = None,
        metadata: JsonObject | None = None,
        correlation_id: str | None = None,
    ) -> ApprovalDecisionRecord:
        """Record a decision only after trusted Project Director verification.

        Authority is established by the injected verifier, not by caller-supplied
        strings, enums, actor IDs, or actor types. The default verifier denies.
        """
        if not isinstance(decision, ApprovalDecision):
            raise ApprovalStateError("decision must be a typed ApprovalDecision value")

        try:
            verified = self._authority_verifier.verify_project_director(principal)
            if not isinstance(verified, VerifiedDirectorPrincipal):
                raise ApprovalAuthorityError(
                    "Project Director authority verification returned an invalid principal"
                )
            subject = verified.subject.strip()
            source = verified.verification_source.strip()
            if not subject or not source:
                raise ApprovalAuthorityError(
                    "Project Director authority verification returned an incomplete principal"
                )
            verified = VerifiedDirectorPrincipal(
                subject=subject,
                verification_source=source,
                issued_at=verified.issued_at,
            )
        except Exception as exc:
            if not isinstance(exc, ApprovalAuthorityError):
                exc = ApprovalAuthorityError(
                    "Project Director authority verification failed"
                )
            rejection_metadata: JsonObject = {
                "attempted_decision": decision.value,
                "reason": "project_director_authority_not_verified",
                "attempted_subject_unverified": _principal_subject_for_audit(principal),
            }
            self._audit.record(
                event_type=AuditEventType.APPROVAL_DECISION_REJECTED,
                actor_id=_principal_subject_for_audit(principal),
                actor_type=AuditActorType.UNKNOWN,
                entity_type="approval_request",
                entity_id=request_id,
                metadata=rejection_metadata,
                correlation_id=correlation_id,
            )
            raise exc

        record = ApprovalDecisionRecord(
            id=decision_id or self._id_factory(),
            request_id=request_id,
            decision=decision,
            decided_by=verified.subject,
            reason=reason,
            decided_at=self._clock(),
            metadata=metadata or {},
        )
        new_status = (
            ApprovalStatus.APPROVED
            if decision is ApprovalDecision.APPROVED
            else ApprovalStatus.DENIED
        )
        expired = False
        with self._database.transaction() as connection:
            request = self._requests.get_or_raise(request_id, connection=connection)
            if request.status is not ApprovalStatus.PENDING:
                raise ApprovalStateError(
                    f"approval request {request_id!r} is already {request.status.value}"
                )
            if request.expires_at is not None and self._clock() >= request.expires_at:
                self._requests.update_status(
                    request_id, ApprovalStatus.EXPIRED, connection=connection
                )
                self._audit.record(
                    event_type=AuditEventType.APPROVAL_DECISION_REJECTED,
                    actor_id=verified.subject,
                    actor_type=AuditActorType.PROJECT_DIRECTOR,
                    entity_type="approval_request",
                    entity_id=request_id,
                    metadata={
                        "reason": "approval_request_expired",
                        "attempted_decision": decision.value,
                        "status": ApprovalStatus.EXPIRED.value,
                    },
                    correlation_id=correlation_id,
                )
                expired = True
            else:
                self._decisions.add(record, connection=connection)
                self._requests.update_status(
                    request_id, new_status, connection=connection
                )
                self._audit.record(
                    event_type=AuditEventType.APPROVAL_DECISION_RECORDED,
                    actor_id=verified.subject,
                    actor_type=AuditActorType.PROJECT_DIRECTOR,
                    entity_type="approval_request",
                    entity_id=request_id,
                    metadata={
                        "action_type": request.action_type.value,
                        "action_reference": request.action_reference,
                        "decision": decision.value,
                        "status": new_status.value,
                        "authority_verification_source": verified.verification_source,
                    },
                    correlation_id=correlation_id,
                )
        if expired:
            raise ApprovalStateError("approval request has expired")
        return record

    def is_authorized(
        self, *, request_id: str, action_type: GatedActionType,
        action_reference: str, connection=None,
    ) -> bool:
        """Check an approval using the active domain transaction when present."""
        active_connection = connection or self._database.current_connection
        request = self._requests.get(request_id, connection=active_connection)
        if request is None or request.status is not ApprovalStatus.APPROVED:
            return False
        if request.action_type is not action_type or request.action_reference != action_reference:
            return False
        if request.expires_at is not None and self._clock() >= request.expires_at:
            return False
        decision = self._decisions.get_for_request(request_id, connection=active_connection)
        return decision is not None and decision.decision is ApprovalDecision.APPROVED

    def authorize_gated_action(
        self, *, request_id: str, action_type: GatedActionType,
        action_reference: str, actor_id: str,
        correlation_id: str | None = None, connection=None,
    ) -> bool:
        """Authorise and audit against the caller's transaction when one is active."""
        active_connection = connection or self._database.current_connection
        allowed = self.is_authorized(
            request_id=request_id, action_type=action_type,
            action_reference=action_reference, connection=active_connection,
        )
        self._audit.record(
            event_type=AuditEventType.GATED_ACTION_ALLOWED if allowed else AuditEventType.GATED_ACTION_DENIED,
            actor_id=actor_id, actor_type=AuditActorType.CODING_AGENT,
            entity_type="gated_action", entity_id=action_reference,
            metadata={
                "request_id": request_id, "action_type": action_type.value,
                "action_reference": action_reference, "allowed": allowed,
            },
            correlation_id=correlation_id, connection=active_connection,
        )
        return allowed


    def execute_gated_action(
        self,
        *,
        request_id: str,
        action_type: GatedActionType,
        action_reference: str,
        actor_id: str,
        action: Callable[[], T],
        correlation_id: str | None = None,
    ) -> T:
        """Run a supplied callable only when approval is explicitly recorded."""
        allowed = self.authorize_gated_action(
            request_id=request_id,
            action_type=action_type,
            action_reference=action_reference,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )
        if not allowed:
            raise ApprovalDeniedError(
                f"gated action {action_type.value} for {action_reference!r} is not approved"
            )
        result: Any = action()
        return result
