"""Read-only dashboard rendering and CLI entry point."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from tests.conftest import approve_for_test
from dvbaros.dashboard.__main__ import main
from dvbaros.dashboard.status import render_status
from dvbaros.domain.enums import GatedActionType, TaskPriority, TaskStatus
from dvbaros.domain.models import ApprovalRequest, Task
from dvbaros.persistence.database import Database
from dvbaros.persistence.notification_repository import NotificationOutboxRepository
from dvbaros.notifications import NotificationEvent, NotificationEventType
from dvbaros.persistence.repositories import ApprovalRequestRepository, TaskRepository
from dvbaros.services.quality_gate import QualityCommandProfile


def _seeded_status(harness: SimpleNamespace) -> str:
    request_id = approve_for_test(harness, "T-DASH")
    harness.orchestrator.enqueue(
        task_id="T-DASH",
        title="Dashboard check",
        description="render status",
        request_id=request_id,
        actor_id="test-agent",
    )
    harness.gate.run("T-DASH", profile=QualityCommandProfile.PIP_CHECK)
    harness.continuity.save(
        task_id="T-DASH",
        job_id="J-DASH",
        code_commit="abc123",
        location="checkpoint://T-DASH/1",
        summary="bounded result",
        from_specialist_id="S-1",
        to_specialist_id="S-2",
    )
    return render_status(harness.database, task_id="T-DASH")


def test_render_status_shows_required_state(mvp_harness: SimpleNamespace) -> None:
    text = _seeded_status(mvp_harness)
    assert "T-DASH: ready" in text
    assert "phase_8" in text
    assert "operational_task_execution" in text
    assert "quality_gate -> passed" in text
    assert "abc123" in text
    assert "metadata" not in text.lower()


def test_cli_reads_existing_database_without_creating_one(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "status.sqlite3"
    database = Database(path)
    database.initialize()
    now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
    TaskRepository(database).add(
        Task(
            id="T-CLI",
            title="CLI",
            description="status",
            status=TaskStatus.READY,
            priority=TaskPriority.NORMAL,
            created_at=now,
            updated_at=now,
        )
    )
    ApprovalRequestRepository(database).add(
        ApprovalRequest(
            id="R-CLI",
            action_type=GatedActionType.OPERATIONAL_TASK_EXECUTION,
            action_reference="T-CLI",
            requested_by="test-agent",
            reason="test fixture",
            created_at=now,
        )
    )
    database.close()

    assert main(["status", "--database", str(path), "--task-id", "T-CLI"]) == 0
    output = capsys.readouterr().out
    assert "T-CLI: ready" in output
    assert "R-CLI" in output
    assert main(["status", "--database", str(tmp_path / "missing.sqlite3")]) == 2



def test_dashboard_displays_notification_outbox_without_sensitive_payload(
    memory_database: Database,
) -> None:
    outbox = NotificationOutboxRepository(memory_database)
    outbox.enqueue(
        NotificationEvent(
            event_id="evt-dashboard",
            event_type=NotificationEventType.TASK_BLOCKED,
            task_id="T-DASH",
            status="blocked",
            summary="A decision is required.",
        )
    )

    output = render_status(memory_database)

    assert "Notification outbox:" in output
    assert "evt-dashboard: task.blocked -> pending" in output
    assert "attempts=0/5" in output
    assert "A decision is required." not in output
