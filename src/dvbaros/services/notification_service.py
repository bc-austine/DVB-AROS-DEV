"""Application service for enqueueing notification events."""
from __future__ import annotations

from dvbaros.notifications import NotificationEvent
from dvbaros.persistence.notification_repository import NotificationOutboxRepository


class NotificationService:
    """Persist review signals without coupling task services to a delivery provider."""

    def __init__(self, outbox: NotificationOutboxRepository) -> None:
        self._outbox = outbox

    def enqueue(
        self, event: NotificationEvent, *, max_attempts: int = 5
    ) -> bool:
        """Return True only when this call created a new durable outbox event."""
        _, created = self._outbox.enqueue(event, max_attempts=max_attempts)
        return created
