"""Durable cursor storage for replay-safe audit-to-notification polling."""
from __future__ import annotations

from dataclasses import dataclass
import sqlite3

from dvbaros.domain.models import AuditEvent, utc_now
from dvbaros.persistence.database import Database


@dataclass(frozen=True, slots=True)
class NotificationBridgeCursor:
    last_occurred_at: str
    last_event_id: str


class NotificationBridgeCursorRepository:
    """Store one monotonic cursor per named bridge in SQLite."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def get(
        self,
        bridge_name: str,
        *,
        connection: sqlite3.Connection | None = None,
    ) -> NotificationBridgeCursor:
        if not bridge_name.strip():
            raise ValueError("bridge_name must not be empty")
        if connection is None:
            with self._database.transaction() as active:
                return self.get(bridge_name, connection=active)
        row = connection.execute(
            "SELECT last_occurred_at, last_event_id "
            "FROM notification_bridge_cursors WHERE bridge_name = ?",
            (bridge_name,),
        ).fetchone()
        if row is None:
            return NotificationBridgeCursor("", "")
        return NotificationBridgeCursor(row["last_occurred_at"], row["last_event_id"])

    def advance(
        self,
        bridge_name: str,
        event: AuditEvent,
        *,
        connection: sqlite3.Connection | None = None,
    ) -> None:
        if not bridge_name.strip():
            raise ValueError("bridge_name must not be empty")
        if connection is None:
            with self._database.transaction() as active:
                self.advance(bridge_name, event, connection=active)
            return
        occurred_at = event.model_dump(mode="json")["occurred_at"]
        current = self.get(bridge_name, connection=connection)
        if (occurred_at, event.id) <= (
            current.last_occurred_at,
            current.last_event_id,
        ):
            raise ValueError("notification bridge cursor cannot move backwards")
        connection.execute(
            """
            INSERT INTO notification_bridge_cursors
                (bridge_name, last_occurred_at, last_event_id, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(bridge_name) DO UPDATE SET
                last_occurred_at = excluded.last_occurred_at,
                last_event_id = excluded.last_event_id,
                updated_at = excluded.updated_at
            """,
            (bridge_name, occurred_at, event.id, utc_now().isoformat()),
        )
