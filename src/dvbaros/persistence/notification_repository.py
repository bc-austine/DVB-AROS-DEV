"""Transactional SQLite repository for the AFNB notification outbox."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

from dvbaros.domain.models import utc_now
from dvbaros.notifications import (
    NotificationDeliveryStatus,
    NotificationEvent,
    NotificationOutboxRecord,
)
from dvbaros.persistence.database import Database
from dvbaros.redaction import redact_sensitive_text


class NotificationOutboxRepository:
    """Persist, deduplicate and transition notification delivery records."""

    def __init__(self, database: Database) -> None:
        self._database = database

    @staticmethod
    def _record(row: sqlite3.Row) -> NotificationOutboxRecord:
        return NotificationOutboxRecord.model_validate({
            "event": json.loads(row["event_json"]),
            "delivery_status": row["delivery_status"],
            "attempts": row["attempts"],
            "max_attempts": row["max_attempts"],
            "available_at": row["available_at"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "provider_name": row["provider_name"],
            "provider_message_id": row["provider_message_id"],
            "provider_response": row["provider_response"],
            "last_error": row["last_error"],
        })

    def enqueue(
        self, event: NotificationEvent, *, max_attempts: int = 5
    ) -> tuple[NotificationOutboxRecord, bool]:
        """Insert once by stable event ID; return the existing record on duplicates."""
        return self.enqueue_many([event], max_attempts=max_attempts)[0]

    def enqueue_many(
        self,
        events: list[NotificationEvent] | tuple[NotificationEvent, ...],
        *,
        max_attempts: int = 5,
    ) -> list[tuple[NotificationOutboxRecord, bool]]:
        """Atomically enqueue a validated batch and reject conflicting duplicate IDs."""
        if not 1 <= max_attempts <= 20:
            raise ValueError("max_attempts must be between 1 and 20")
        if not events:
            return []

        now = utc_now().isoformat()
        results: list[tuple[NotificationOutboxRecord, bool]] = []
        with self._database.transaction() as connection:
            for event in events:
                cursor = connection.execute(
                    """
                    INSERT INTO notification_outbox
                    (event_id, event_json, delivery_status, attempts, max_attempts,
                     available_at, created_at, updated_at)
                    VALUES (?, ?, ?, 0, ?, ?, ?, ?)
                    ON CONFLICT(event_id) DO NOTHING
                    """,
                    (
                        event.event_id,
                        json.dumps(event.model_dump(mode="json"), sort_keys=True),
                        NotificationDeliveryStatus.PENDING.value,
                        max_attempts,
                        event.created_at_utc.isoformat(),
                        now,
                        now,
                    ),
                )
                row = connection.execute(
                    "SELECT * FROM notification_outbox WHERE event_id = ?",
                    (event.event_id,),
                ).fetchone()
                if row is None:
                    raise RuntimeError("notification outbox insert could not be retrieved")
                created = cursor.rowcount == 1
                if not created:
                    incoming_payload = event.model_dump(mode="json")
                    existing_payload = json.loads(row["event_json"])
                    # Creation timestamps may be generated afresh by a retrying caller;
                    # the stable event ID and substantive payload define idempotency.
                    incoming_payload.pop("created_at_utc", None)
                    existing_payload.pop("created_at_utc", None)
                    if incoming_payload != existing_payload:
                        raise ValueError(
                            "notification event ID already exists with different payload"
                        )
                results.append((self._record(row), created))
        return results

    def get(self, event_id: str) -> NotificationOutboxRecord | None:
        with self._database.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM notification_outbox WHERE event_id = ?", (event_id,)
            ).fetchone()
        return self._record(row) if row is not None else None

    def list(
        self,
        *,
        status: NotificationDeliveryStatus | None = None,
        limit: int = 100,
    ) -> list[NotificationOutboxRecord]:
        if limit < 1:
            raise ValueError("limit must be positive")
        sql = "SELECT * FROM notification_outbox"
        params: list[Any] = []
        if status is not None:
            sql += " WHERE delivery_status = ?"
            params.append(status.value)
        sql += " ORDER BY created_at ASC, event_id ASC LIMIT ?"
        params.append(limit)
        with self._database.transaction() as connection:
            rows = connection.execute(sql, params).fetchall()
        return [self._record(row) for row in rows]

    def claim_due(
        self, *, now: datetime | None = None, limit: int = 10
    ) -> list[NotificationOutboxRecord]:
        """Atomically claim due events and increment attempts before provider calls."""
        if limit < 1:
            raise ValueError("limit must be positive")
        instant = (now or utc_now()).isoformat()
        claimed: list[NotificationOutboxRecord] = []
        with self._database.transaction() as connection:
            rows = connection.execute(
                """
                SELECT event_id FROM notification_outbox
                WHERE delivery_status IN (?, ?) AND available_at <= ?
                ORDER BY available_at ASC, created_at ASC, event_id ASC
                LIMIT ?
                """,
                (
                    NotificationDeliveryStatus.PENDING.value,
                    NotificationDeliveryStatus.RETRY_SCHEDULED.value,
                    instant,
                    limit,
                ),
            ).fetchall()
            for item in rows:
                event_id = item["event_id"]
                connection.execute(
                    """
                    UPDATE notification_outbox
                    SET delivery_status = ?, attempts = attempts + 1, updated_at = ?
                    WHERE event_id = ?
                      AND delivery_status IN (?, ?)
                      AND attempts < max_attempts
                    """,
                    (
                        NotificationDeliveryStatus.SENDING.value,
                        instant,
                        event_id,
                        NotificationDeliveryStatus.PENDING.value,
                        NotificationDeliveryStatus.RETRY_SCHEDULED.value,
                    ),
                )
                row = connection.execute(
                    "SELECT * FROM notification_outbox WHERE event_id = ?",
                    (event_id,),
                ).fetchone()
                if row is not None and row["delivery_status"] == NotificationDeliveryStatus.SENDING.value:
                    claimed.append(self._record(row))
        return claimed

    def mark_accepted(
        self,
        event_id: str,
        *,
        provider_name: str,
        provider_message_id: str | None = None,
        provider_response: str | None = None,
    ) -> NotificationOutboxRecord:
        if not provider_name.strip():
            raise ValueError("provider_name must not be empty")
        return self._transition(
            event_id,
            expected=NotificationDeliveryStatus.SENDING,
            status=NotificationDeliveryStatus.ACCEPTED_BY_PROVIDER,
            provider_name=provider_name,
            provider_message_id=provider_message_id,
            provider_response=provider_response,
            last_error=None,
        )

    def mark_delivered_if_confirmed(self, event_id: str) -> NotificationOutboxRecord:
        return self._transition(
            event_id,
            expected=NotificationDeliveryStatus.ACCEPTED_BY_PROVIDER,
            status=NotificationDeliveryStatus.DELIVERED_IF_CONFIRMED,
        )

    def schedule_retry(
        self, event_id: str, *, available_at: datetime, error: str
    ) -> NotificationOutboxRecord:
        current = self.get(event_id)
        if current is None:
            raise KeyError(event_id)
        status = (
            NotificationDeliveryStatus.PERMANENTLY_FAILED
            if current.attempts >= current.max_attempts
            else NotificationDeliveryStatus.RETRY_SCHEDULED
        )
        return self._transition(
            event_id,
            expected=NotificationDeliveryStatus.SENDING,
            status=status,
            available_at=available_at,
            last_error=error,
        )

    def mark_permanently_failed(self, event_id: str, *, error: str) -> NotificationOutboxRecord:
        return self._transition(
            event_id,
            expected=NotificationDeliveryStatus.SENDING,
            status=NotificationDeliveryStatus.PERMANENTLY_FAILED,
            last_error=error,
        )

    def recover_stale_sending(
        self, *, stale_before: datetime, retry_at: datetime
    ) -> int:
        """Recover claims abandoned by a stopped worker without losing the event."""
        with self._database.transaction() as connection:
            cursor = connection.execute(
                """
                UPDATE notification_outbox
                SET delivery_status = CASE
                    WHEN attempts >= max_attempts THEN ?
                    ELSE ?
                END,
                available_at = ?, updated_at = ?,
                last_error = 'Delivery worker stopped before recording a result'
                WHERE delivery_status = ? AND updated_at < ?
                """,
                (
                    NotificationDeliveryStatus.PERMANENTLY_FAILED.value,
                    NotificationDeliveryStatus.RETRY_SCHEDULED.value,
                    retry_at.isoformat(),
                    utc_now().isoformat(),
                    NotificationDeliveryStatus.SENDING.value,
                    stale_before.isoformat(),
                ),
            )
            return cursor.rowcount

    def _transition(
        self,
        event_id: str,
        *,
        expected: NotificationDeliveryStatus,
        status: NotificationDeliveryStatus,
        **fields: Any,
    ) -> NotificationOutboxRecord:
        allowed = {
            "available_at": lambda value: value.isoformat(),
            "provider_name": lambda value: value,
            "provider_message_id": lambda value: value,
            "provider_response": lambda value: redact_sensitive_text(value) if value else value,
            "last_error": lambda value: redact_sensitive_text(value) if value else value,
        }
        assignments = ["delivery_status = ?", "updated_at = ?"]
        values: list[Any] = [status.value, utc_now().isoformat()]
        for name, value in fields.items():
            if name not in allowed:
                raise ValueError(f"unsupported outbox field: {name}")
            assignments.append(f"{name} = ?")
            values.append(allowed[name](value))
        values.extend([event_id, expected.value])
        with self._database.transaction() as connection:
            cursor = connection.execute(
                f"UPDATE notification_outbox SET {', '.join(assignments)} "
                "WHERE event_id = ? AND delivery_status = ?",
                values,
            )
            if cursor.rowcount != 1:
                raise ValueError("notification outbox state changed or transition is invalid")
            row = connection.execute(
                "SELECT * FROM notification_outbox WHERE event_id = ?", (event_id,)
            ).fetchone()
            if row is None:
                raise KeyError(event_id)
            return self._record(row)
