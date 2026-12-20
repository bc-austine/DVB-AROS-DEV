"""Explicitly invoked orchestration for one AFNB notification cycle."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from dvbaros.notifications import NotificationProvider
from dvbaros.persistence.database import Database
from dvbaros.persistence.notification_repository import NotificationOutboxRepository
from dvbaros.persistence.repositories import AuditEventRepository
from dvbaros.services.audit_notification_bridge import (
    AuditNotificationBridge,
    NotificationBridgeResult,
)
from dvbaros.services.notification_worker import (
    NotificationDeliveryWorker,
    NotificationWorkerResult,
)


@dataclass(frozen=True, slots=True)
class NotificationCycleResult:
    bridge: NotificationBridgeResult
    worker: NotificationWorkerResult | None


def run_notification_cycle(
    database: Database,
    *,
    provider: NotificationProvider | None = None,
    bridge_limit: int = 100,
    delivery_limit: int = 10,
    now: datetime | None = None,
) -> NotificationCycleResult:
    """Synchronise audit events and optionally deliver due notifications.

    Provider delivery is disabled unless a provider is explicitly supplied by
    the caller. The function does not initialise, schedule or mutate any
    external service configuration.
    """
    if bridge_limit < 1:
        raise ValueError("bridge_limit must be positive")
    if provider is not None and delivery_limit < 1:
        raise ValueError("delivery_limit must be positive")

    outbox = NotificationOutboxRepository(database)
    bridge = AuditNotificationBridge(
        database, AuditEventRepository(database), outbox
    )
    bridge_result = bridge.sync_recent(limit=bridge_limit)

    if provider is None:
        return NotificationCycleResult(bridge=bridge_result, worker=None)

    worker = NotificationDeliveryWorker(outbox, provider)
    worker_result = worker.process_due(now=now, limit=delivery_limit)
    return NotificationCycleResult(
        bridge=bridge_result,
        worker=worker_result,
    )
