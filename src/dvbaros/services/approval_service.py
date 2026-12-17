"""Fail-closed approval primitives with no external side effects."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any, TypeVar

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
from dvbaros.persistence.repositories import (
    ApprovalDecisionRepository,
    ApprovalRequestRepository,
)
from dvbaros.services.audit_service import AuditService

T = TypeVar("T")


class ApprovalError(Exception):
    """Base class for approval-governance failures."""


class ApprovalStateError(ApprovalError):
    """Raised when an approval request cannot transition as requested."""


class ApprovalDeniedError(ApprovalError):
    """Raised when a gated action lacks recorded, authorised approval."""


class ApprovalService:
    def __init__(
        self,
        database: Database,
        requests: ApprovalRequestRepository | None = None,
        decisions: ApprovalDecisionRepository | None = None,
        audit: AuditService | None = None,
        *,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._database = database
        self._requests = requests or ApprovalRequestRepository(database)
        self._decisions = decisions or ApprovalDecisionRepository(database)
        self._audit = audit or AuditService(database)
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
        decided_by: str,
        reason: str,
        decision_id: str | None = None,
        metadata: JsonObject | None = None,
        correlation_id: str | None = None,
    ) -> ApprovalDecisionRecord:
        record = ApprovalDecisionRecord(
            id=decision_id or self._id_factory(),
            request_id=request_id,
            decision=decision,
            decided_by=decided_by,
            reason=reason,
            decided_at=self._clock(),
            metadata=metadata or {},
        )
        new_status = (
            ApprovalStatus.APPROVED
            if decision is ApprovalDecision.APPROVED
            else ApprovalStatus.DENIED
        )
        with self._database.transaction() as connection:
            request = self._requests.get_or_raise(request_id, connection=connection)
            if request.status is not ApprovalStatus.PENDING:
                raise ApprovalStateError(
                    f"approval request {request_id!r} is already {request.status.value}"
                )
            self._decisions.add(record, connection=connection)
            self._requests.update_status(
                request_id, new_status, connection=connection
            )
            self._audit.record(
                event_type=AuditEventType.APPROVAL_DECISION_RECORDED,
                actor_id=decided_by,
                actor_type=AuditActorType.PROJECT_DIRECTOR,
                entity_type="approval_request",
                entity_id=request_id,
                metadata={
                    "action_type": request.action_type.value,
                    "action_reference": request.action_reference,
                    "decision": decision.value,
                    "status": new_status.value,
                },
                correlation_id=correlation_id,
            )
        return record

    def is_authorized(
        self,
        *,
        request_id: str,
        action_type: GatedActionType,
        action_reference: str,
    ) -> bool:
        """Fail closed unless an unexpired, matching, approved decision exists."""
        request = self._requests.get(request_id)
        if request is None:
            return False
        if request.status is not ApprovalStatus.APPROVED:
            return False
        if request.action_type is not action_type:
            return False
        if request.action_reference != action_reference:
            return False
        if request.expires_at is not None and self._clock() >= request.expires_at:
            return False
        decision = self._decisions.get_for_request(request_id)
        return decision is not None and decision.decision is ApprovalDecision.APPROVED

    def authorize_gated_action(
        self,
        *,
        request_id: str,
        action_type: GatedActionType,
        action_reference: str,
        actor_id: str,
        correlation_id: str | None = None,
    ) -> bool:
        allowed = self.is_authorized(
            request_id=request_id,
            action_type=action_type,
            action_reference=action_reference,
        )
        event_type = (
            AuditEventType.GATED_ACTION_ALLOWED
            if allowed
            else AuditEventType.GATED_ACTION_DENIED
        )
        self._audit.record(
            event_type=event_type,
            actor_id=actor_id,
            actor_type=AuditActorType.CODING_AGENT,
            entity_type="gated_action",
            entity_id=action_reference,
            metadata={
                "request_id": request_id,
                "action_type": action_type.value,
                "action_reference": action_reference,
                "allowed": allowed,
            },
            correlation_id=correlation_id,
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
