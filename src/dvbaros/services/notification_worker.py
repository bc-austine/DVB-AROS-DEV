"""Bounded notification delivery worker with recovery and provider isolation."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from dvbaros.domain.models import utc_now
from dvbaros.notifications import NotificationProvider
from dvbaros.persistence.notification_repository import NotificationOutboxRepository


@dataclass(frozen=True, slots=True)
class NotificationWorkerResult:
    claimed: int
    accepted: int
    retry_scheduled: int
    permanently_failed: int
    recovered: int = 0


class NotificationDeliveryWorker:
    """Recover stale claims, deliver due events and persist every outcome."""

    def __init__(
        self,
        outbox: NotificationOutboxRepository,
        provider: NotificationProvider,
        *,
        base_delay_seconds: int = 30,
        max_delay_seconds: int = 1800,
        stale_after_seconds: int = 300,
    ) -> None:
        if base_delay_seconds < 1 or max_delay_seconds < base_delay_seconds:
            raise ValueError("retry delays must be positive and max >= base")
        if stale_after_seconds < 1:
            raise ValueError("stale_after_seconds must be positive")
        self._outbox = outbox
        self._provider = provider
        self._base_delay = base_delay_seconds
        self._max_delay = max_delay_seconds
        self._stale_after = stale_after_seconds

    def process_due(
        self, *, now: datetime | None = None, limit: int = 10
    ) -> NotificationWorkerResult:
        if limit < 1:
            raise ValueError("limit must be positive")
        instant = now or utc_now()
        recovered = self._outbox.recover_stale_sending(
            stale_before=instant - timedelta(seconds=self._stale_after),
            retry_at=instant,
        )
        claimed = self._outbox.claim_due(now=instant, limit=limit)
        accepted = retry_scheduled = permanently_failed = 0
        for record in claimed:
            try:
                result = self._provider.publish(record.event)
            except Exception as exc:
                result = None
                error = f"Provider raised {type(exc).__name__}: {exc}"
            else:
                error = result.response_summary or "Provider did not accept the event."
            if result is not None and result.accepted:
                self._outbox.mark_accepted(
                    record.event.event_id,
                    provider_name=self._provider.name,
                    provider_message_id=result.message_id,
                    provider_response=result.response_summary,
                )
                accepted += 1
                continue
            if result is not None and result.permanent_failure:
                self._outbox.mark_permanently_failed(
                    record.event.event_id, error=error
                )
                permanently_failed += 1
                continue
            delay = min(
                self._base_delay * (2 ** max(record.attempts - 1, 0)),
                self._max_delay,
            )
            failed = self._outbox.schedule_retry(
                record.event.event_id,
                available_at=instant + timedelta(seconds=delay),
                error=error,
            )
            if failed.delivery_status.value == "permanently_failed":
                permanently_failed += 1
            else:
                retry_scheduled += 1
        return NotificationWorkerResult(
            claimed=len(claimed),
            accepted=accepted,
            retry_scheduled=retry_scheduled,
            permanently_failed=permanently_failed,
            recovered=recovered,
        )
