"""Explicitly invoked orchestration for one AFNB notification cycle."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from dvbaros.notifications import NotificationProvider
from dvbaros.persistence.database import Database
from dvbaros.persistence.notification_repository import NotificationOutboxRepository
from dvbaros.persistence.repositories import AuditEventRepository
from dvbaros.services.audit_notification_bridge import (
    AuditNotificationBridge,
    NotificationBridgeResult,
)
from dvbaros.services.notification_event_snapshot import (
    NotificationEventSnapshotService,
)
from dvbaros.services.notification_worker import (
    NotificationDeliveryWorker,
    NotificationWorkerResult,
)





class NotificationEventSnapshotSource(Protocol):
    """Read-only source of versioned notification event snapshots."""

    def read_event_snapshots(self) -> list[Mapping[str, Any]]: ...


@dataclass(frozen=True, slots=True)
class NotificationCycleResult:
    bridge: NotificationBridgeResult
    worker: NotificationWorkerResult | None
    snapshots_imported: int = 0
    snapshot_duplicates: int = 0


def run_notification_cycle(
    database: Database,
    *,
    provider: NotificationProvider | None = None,
    event_snapshots: Iterable[Mapping[str, Any]] = (),
    bridge_limit: int = 100,
    delivery_limit: int = 10,
    now: datetime | None = None,
) -> NotificationCycleResult:
    """Import durable runner events, sync audit events and optionally deliver.

    Provider delivery is disabled unless a provider is explicitly supplied.
    Snapshot imports and audit synchronisation are local database operations;
    this function does not fetch GitHub branches, initialise a scheduler or
    mutate external service configuration.
    """
    if bridge_limit < 1:
        raise ValueError("bridge_limit must be positive")
    if provider is not None and delivery_limit < 1:
        raise ValueError("delivery_limit must be positive")

    outbox = NotificationOutboxRepository(database)
    snapshots_imported = snapshot_duplicates = 0
    for snapshot in event_snapshots:
        result = NotificationEventSnapshotService.import_event(outbox, snapshot)
        if result.created:
            snapshots_imported += 1
        else:
            snapshot_duplicates += 1

    bridge = AuditNotificationBridge(
        database, AuditEventRepository(database), outbox
    )
    bridge_result = bridge.sync_recent(limit=bridge_limit)

    if provider is None:
        return NotificationCycleResult(
            bridge=bridge_result,
            worker=None,
            snapshots_imported=snapshots_imported,
            snapshot_duplicates=snapshot_duplicates,
        )

    worker = NotificationDeliveryWorker(outbox, provider)
    worker_result = worker.process_due(now=now, limit=delivery_limit)
    return NotificationCycleResult(
        bridge=bridge_result,
        worker=worker_result,
        snapshots_imported=snapshots_imported,
        snapshot_duplicates=snapshot_duplicates,
    )



def run_notification_cycle_from_source(
    database: Database,
    source: NotificationEventSnapshotSource,
    *,
    provider: NotificationProvider | None = None,
    bridge_limit: int = 100,
    delivery_limit: int = 10,
    now: datetime | None = None,
) -> NotificationCycleResult:
    """Discover snapshots from a read-only source, import them and run a cycle.

    A source failure is propagated before any outbox or audit state is changed.
    The GitHub implementation is restricted to the DEV checkpoint repository.
    """
    if bridge_limit < 1:
        raise ValueError("bridge_limit must be positive")
    if provider is not None and delivery_limit < 1:
        raise ValueError("delivery_limit must be positive")

    snapshots = source.read_event_snapshots()
    return run_notification_cycle(
        database,
        provider=provider,
        event_snapshots=snapshots,
        bridge_limit=bridge_limit,
        delivery_limit=delivery_limit,
        now=now,
    )
