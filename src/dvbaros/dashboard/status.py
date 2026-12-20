"""Read-only status rendering. No secrets, prompts or raw metadata are printed."""

from __future__ import annotations

from pathlib import Path

from dvbaros.domain.enums import DependencyKind, TaskStatus
from dvbaros.persistence.continuity_repository import CheckpointRepository
from dvbaros.persistence.database import Database
from dvbaros.persistence.dependency_repository import TaskDependencyRepository
from dvbaros.persistence.evidence_repository import EvidenceRepository
from dvbaros.persistence.notification_repository import NotificationOutboxRepository
from dvbaros.persistence.repositories import (
    ApprovalRequestRepository,
    AuditEventRepository,
    TaskRepository,
)
from dvbaros.redaction import redact_sensitive_text

_PHASE_LABELS = {
    "phase_1": "Operations Plane foundation",
    "phase_2": "Central orchestrator",
    "phase_3": "AI workforce",
    "phase_4": "Engineering and GitHub adapters",
    "phase_5": "Testing and quality",
    "phase_6": "Compute manager",
    "phase_7": "Performance and continuity",
    "phase_8": "Project Director dashboard",
}


def _blockers(
    task_id: str,
    tasks: TaskRepository,
    dependencies: TaskDependencyRepository,
) -> list[str]:
    blocked: list[str] = []
    for edge in dependencies.list_for_task(task_id, kind=DependencyKind.HARD):
        prerequisite = tasks.get(edge.depends_on_task_id)
        if prerequisite is None or prerequisite.status is not TaskStatus.COMPLETED:
            blocked.append(edge.depends_on_task_id)
    return sorted(set(blocked))


def render_status(database: Database, *, task_id: str | None = None) -> str:
    """Render current local state from repositories without mutating anything."""
    tasks = TaskRepository(database)
    dependencies = TaskDependencyRepository(database)
    approvals = ApprovalRequestRepository(database)
    evidence = EvidenceRepository(database)
    checkpoints = CheckpointRepository(database)
    audit = AuditEventRepository(database)
    notifications = NotificationOutboxRepository(database)

    lines: list[str] = ["DVB-AROS local MVP status", "=" * 25, "", "Phases:"]
    for key, label in _PHASE_LABELS.items():
        lines.append(f"- {key}: {label} (local MVP scope; see PR report matrix)")

    records = tasks.list(limit=100)
    lines.extend(["", "Tasks:"])
    if not records:
        lines.append("- none")
    for task in records:
        blockers = _blockers(task.id, tasks, dependencies)
        lines.append(
            f"- {task.id}: {task.status.value} | priority={task.priority.value} "
            f"| owner={task.owner_specialist_id or 'unassigned'} "
            f"| blockers={','.join(blockers) if blockers else 'none'}"
        )

    lines.extend(["", "Approvals:"])
    requests = approvals.list(limit=100)
    if not requests:
        lines.append("- none")
    for request in requests:
        lines.append(
            f"- {request.id}: {request.action_type.value} "
            f"for {request.action_reference} -> {request.status.value}"
        )

    lines.extend(["", "Verification evidence:"])
    evidence_records = (
        evidence.list_for_task(task_id) if task_id else evidence.list_recent()
    )
    if not evidence_records:
        lines.append("- none")
    for record in evidence_records:
        lines.append(
            f"- {record.task_id}: {record.evidence_type} "
            f"-> {record.status.value} (exit={record.exit_code}, "
            f"digest={record.output_digest[:12]})"
        )

    lines.extend(["", "Checkpoints:"])
    checkpoint_records = (
        checkpoints.list_for_task(task_id) if task_id else []
    )
    if not checkpoint_records:
        lines.append("- none")
    for checkpoint in checkpoint_records:
        lines.append(
            f"- {checkpoint.task_id}: {checkpoint.id} "
            f"-> {checkpoint.status.value} (commit={checkpoint.code_commit})"
        )

    lines.extend(["", "Notification outbox:"])
    notification_records = notifications.list(limit=20)
    if not notification_records:
        lines.append("- none")
    for notification in notification_records:
        lines.append(
            f"- {notification.event.event_id}: {notification.event.event_type.value} "
            f"-> {notification.delivery_status.value} "
            f"(attempts={notification.attempts}/{notification.max_attempts})"
        )

    lines.extend(["", "Recent audit events:"])
    recent = audit.list(limit=5)
    if not recent:
        lines.append("- none")
    for event in recent:
        lines.append(
            f"- {event.event_type.value}: {event.entity_type}/{event.entity_id} "
            f"by {event.actor_type.value}"
        )

    return redact_sensitive_text("\n".join(lines))


def open_existing_database(path: str) -> Database:
    """Open an existing SQLite file without creating a new one."""
    database_path = Path(path)
    if not database_path.is_file():
        raise FileNotFoundError(f"database file does not exist: {path}")
    return Database(database_path)
