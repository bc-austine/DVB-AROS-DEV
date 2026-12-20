"""Provider-neutral notification contracts for the AFNB outbox.

This module deliberately contains no network client or credential configuration.
"""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated
from urllib.parse import parse_qsl, urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from dvbaros.domain.models import NonEmptyText, UtcTimestamp, utc_now
from dvbaros.redaction import redact_sensitive_text


class NotificationEventType(StrEnum):
    TASK_COMPLETED = "task.completed"
    TASK_PARTIAL = "task.partial"
    PHASE_COMPLETED = "phase.completed"
    TASK_BLOCKED = "task.blocked"
    TASK_FAILED = "task.failed"
    APPROVAL_REQUIRED = "approval.required"
    QUOTA_WARNING = "quota.warning"
    EXECUTOR_INTERRUPTED = "executor.interrupted"


class NotificationPriority(StrEnum):
    DEFAULT = "default"
    HIGH = "high"


class NotificationDeliveryStatus(StrEnum):
    PENDING = "pending"
    SENDING = "sending"
    ACCEPTED_BY_PROVIDER = "accepted_by_provider"
    RETRY_SCHEDULED = "retry_scheduled"
    DELIVERED_IF_CONFIRMED = "delivered_if_confirmed"
    PERMANENTLY_FAILED = "permanently_failed"


class NotificationEvent(BaseModel):
    """Minimal, non-sensitive event envelope; it never carries approval authority."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: NonEmptyText
    event_type: NotificationEventType
    project_id: NonEmptyText = "DVB-AROS"
    task_id: NonEmptyText | None = None
    phase_id: NonEmptyText | None = None
    status: NonEmptyText
    priority: NotificationPriority = NotificationPriority.DEFAULT
    created_at_utc: UtcTimestamp = Field(default_factory=utc_now)
    summary: Annotated[str, Field(min_length=1, max_length=500)]
    report_url: str | None = None
    pull_request_url: str | None = None
    checkpoint_id: NonEmptyText | None = None
    review_prompt: Annotated[str, Field(max_length=500)] = (
        "Review the report, changes, test evidence and recovery checkpoint. "
        "Return ACCEPT, REVISION REQUIRED or ESCALATE with evidence."
    )
    correlation_id: NonEmptyText | None = None

    @field_validator("summary", "review_prompt")
    @classmethod
    def redact_text(cls, value: str) -> str:
        return redact_sensitive_text(value).strip()

    @field_validator("report_url", "pull_request_url")
    @classmethod
    def validate_https_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = urlparse(value)
        sensitive_query_names = {
            "token", "access_token", "api_key", "apikey", "key",
            "secret", "password", "auth", "signature", "code",
        }
        has_sensitive_query = any(
            name.lower() in sensitive_query_names
            for name, _ in parse_qsl(parsed.query, keep_blank_values=True)
        )
        if (
            parsed.scheme != "https"
            or not parsed.netloc
            or parsed.username
            or parsed.password
            or has_sensitive_query
        ):
            raise ValueError("notification links must be absolute HTTPS URLs without credentials")
        return value

    @model_validator(mode="after")
    def require_subject(self) -> "NotificationEvent":
        if not self.task_id and not self.phase_id:
            raise ValueError("notification must identify a task or phase")
        return self


class NotificationOutboxRecord(BaseModel):
    """Persisted event and delivery bookkeeping, excluding provider credentials."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event: NotificationEvent
    delivery_status: NotificationDeliveryStatus = NotificationDeliveryStatus.PENDING
    attempts: int = Field(default=0, ge=0)
    max_attempts: int = Field(default=5, ge=1, le=20)
    available_at: UtcTimestamp = Field(default_factory=utc_now)
    created_at: UtcTimestamp = Field(default_factory=utc_now)
    updated_at: UtcTimestamp = Field(default_factory=utc_now)
    provider_name: NonEmptyText | None = None
    provider_message_id: NonEmptyText | None = None
    provider_response: str | None = None
    last_error: str | None = None

    @field_validator("provider_response", "last_error")
    @classmethod
    def redact_provider_text(cls, value: str | None) -> str | None:
        return redact_sensitive_text(value)[:1000] if value else None

    @model_validator(mode="after")
    def validate_attempts_and_times(self) -> "NotificationOutboxRecord":
        if self.attempts > self.max_attempts:
            raise ValueError("notification attempts cannot exceed max_attempts")
        if self.updated_at < self.created_at:
            raise ValueError("updated_at must not precede created_at")
        if self.delivery_status is NotificationDeliveryStatus.ACCEPTED_BY_PROVIDER:
            if not self.provider_name:
                raise ValueError("provider acceptance requires provider_name")
        return self


class NotificationProviderResult(BaseModel):
    """Non-secret result returned by a notification provider adapter."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    accepted: bool
    permanent_failure: bool = False
    message_id: NonEmptyText | None = None
    response_summary: Annotated[str, Field(max_length=500)] | None = None

    @field_validator("response_summary")
    @classmethod
    def redact_response(cls, value: str | None) -> str | None:
        return redact_sensitive_text(value)[:500] if value else None


from typing import Protocol


class NotificationProvider(Protocol):
    """Replaceable delivery contract; implementations must not expose credentials."""

    @property
    def name(self) -> str: ...

    def publish(self, event: NotificationEvent) -> NotificationProviderResult: ...


class MockNotificationProvider:
    """Deterministic offline provider used by tests and local demonstrations."""

    name = "mock"

    def __init__(self, result: NotificationProviderResult | None = None) -> None:
        self.result = result or NotificationProviderResult(
            accepted=True,
            message_id="mock-message",
            response_summary="Accepted by mock provider.",
        )
        self.published_event_ids: list[str] = []

    def publish(self, event: NotificationEvent) -> NotificationProviderResult:
        self.published_event_ids.append(event.event_id)
        return self.result
