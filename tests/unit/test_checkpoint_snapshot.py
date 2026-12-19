from __future__ import annotations

from copy import deepcopy

import pytest

from dvbaros.persistence.continuity_repository import CheckpointRepository, HandoverPackageRepository
from dvbaros.persistence.database import Database
from dvbaros.persistence.repositories import AuditEventRepository
from dvbaros.domain.enums import AuditActorType, AuditEventType
from dvbaros.domain.models import AuditEvent
from dvbaros.services.audit_service import AuditService
from dvbaros.services.checkpoint import CheckpointService
from dvbaros.services.checkpoint_snapshot import (
    CheckpointSnapshotError,
    CheckpointSnapshotService,
)


def create_bundle() -> dict:
    source = Database(":memory:")
    return CheckpointSnapshotService.create_bundle(
        source,
        task_id="AROS-001",
        job_id="execution-001",
        code_commit="a" * 40,
        location="github:bc-austine/DVB-AROS-DEV:agent/AROS-001",
        summary="OpenCode completed the bounded implementation task.",
        from_specialist_id="opencode",
        to_specialist_id="technical_reviewer",
        context_reference="agent/AROS-001:.aros/checkpoints/AROS-001/report.json",
        metadata={"execution_id": "execution-001", "status": "completed"},
    )


def test_create_bundle_uses_real_crce_checkpoint_handover_and_audit_records() -> None:
    bundle = create_bundle()
    assert bundle["schema_version"] == 1
    assert bundle["checkpoint"]["task_id"] == "AROS-001"
    assert bundle["handover_package"]["checkpoint_ids"] == [
        bundle["checkpoint"]["id"]
    ]
    assert len(bundle["audit_events"]) == 2


def test_import_bundle_persists_records_and_is_idempotent() -> None:
    bundle = create_bundle()
    target = Database(":memory:")
    service = CheckpointSnapshotService(target)

    first = service.import_bundle(bundle)
    second = service.import_bundle(bundle)

    assert first.checkpoint_imported is True
    assert first.handover_imported is True
    assert first.audit_events_imported == 2
    assert second.checkpoint_imported is False
    assert second.handover_imported is False
    assert second.audit_events_imported == 0


def test_import_rejects_unsupported_bundle_version() -> None:
    bundle = create_bundle()
    bundle["schema_version"] = 99
    with pytest.raises(CheckpointSnapshotError, match="unsupported"):
        CheckpointSnapshotService(Database(":memory:")).import_bundle(bundle)


def test_import_rejects_handover_without_checkpoint_link() -> None:
    bundle = create_bundle()
    bundle["handover_package"]["checkpoint_ids"] = []
    with pytest.raises(CheckpointSnapshotError, match="does not reference"):
        CheckpointSnapshotService(Database(":memory:")).import_bundle(bundle)


def test_import_rejects_conflicting_existing_checkpoint() -> None:
    bundle = create_bundle()
    target = Database(":memory:")
    service = CheckpointSnapshotService(target)
    service.import_bundle(bundle)

    conflicting = deepcopy(bundle)
    conflicting["checkpoint"]["metadata"]["status"] = "failed"
    with pytest.raises(CheckpointSnapshotError, match="different data"):
        service.import_bundle(conflicting)


def test_restore_bundle_requires_exact_commit_and_marks_checkpoint_restored() -> None:
    bundle = create_bundle()
    database = Database(":memory:")
    restored = CheckpointSnapshotService(database).restore_bundle(
        bundle,
        expected_code_commit="a" * 40,
        actor_id="aros_operations_plane",
    )
    assert restored.status.value == "restored"


def test_restore_bundle_rejects_commit_mismatch_before_import() -> None:
    bundle = create_bundle()
    database = Database(":memory:")
    with pytest.raises(CheckpointSnapshotError, match="does not match"):
        CheckpointSnapshotService(database).restore_bundle(
            bundle,
            expected_code_commit="b" * 40,
            actor_id="aros_operations_plane",
        )


def test_restore_bundle_targets_its_checkpoint_not_a_newer_task_checkpoint() -> None:
    bundle = create_bundle()
    database = Database(":memory:")
    snapshot_service = CheckpointSnapshotService(database)
    snapshot_service.import_bundle(bundle)

    checkpoint_service = CheckpointService(
        CheckpointRepository(database),
        HandoverPackageRepository(database),
        AuditService(database),
    )
    newer, _ = checkpoint_service.save(
        task_id="AROS-001",
        job_id="execution-newer",
        code_commit="b" * 40,
        location="github:repo:branch:newer",
        summary="A newer checkpoint for the same task.",
        from_specialist_id="opencode",
        to_specialist_id="technical_reviewer",
    )

    restored = snapshot_service.restore_bundle(
        bundle,
        expected_code_commit="a" * 40,
        actor_id="aros_operations_plane",
    )
    assert restored.id == bundle["checkpoint"]["id"]
    assert restored.status.value == "restored"
    assert newer.status.value == "created"


def test_import_conflict_rolls_back_checkpoint_and_handover_inserts() -> None:
    bundle = create_bundle()
    target = Database(":memory:")
    target.initialize()
    original_event = AuditEvent.model_validate(bundle["audit_events"][0])
    conflicting_event = AuditEvent.model_validate(
        {**original_event.model_dump(), "metadata": {"conflict": True}}
    )
    AuditEventRepository(target).append(conflicting_event)

    service = CheckpointSnapshotService(target)
    with pytest.raises(CheckpointSnapshotError, match="audit event ID"):
        service.import_bundle(bundle)

    assert CheckpointRepository(target).get(bundle["checkpoint"]["id"]) is None
    assert HandoverPackageRepository(target).list_for_task("AROS-001") == []
    events = AuditEventRepository(target).list(
        entity_type="task", entity_id="AROS-001"
    )
    assert events == [conflicting_event]


def test_create_bundle_excludes_unrelated_task_audit_events() -> None:
    source = Database(":memory:")
    source.initialize()
    AuditService(source).record(
        event_type=AuditEventType.CHECKPOINT_RECORDED,
        actor_id="other-task-service",
        actor_type=AuditActorType.SYSTEM,
        entity_type="task",
        entity_id="OTHER-TASK",
        metadata={"checkpoint_id": "other-checkpoint"},
    )

    bundle = CheckpointSnapshotService.create_bundle(
        source,
        task_id="AROS-001",
        job_id="execution-002",
        code_commit="b" * 40,
        location="checkpoint://AROS-001/2",
        summary="Scoped CRCE bundle.",
        from_specialist_id="opencode",
        to_specialist_id="technical_reviewer",
    )

    assert len(bundle["audit_events"]) == 2
    assert all(event["entity_id"] == "AROS-001" for event in bundle["audit_events"])
    assert {
        event["metadata"].get("checkpoint_id")
        for event in bundle["audit_events"]
        if event["event_type"] == AuditEventType.CHECKPOINT_RECORDED.value
    } == {bundle["checkpoint"]["id"]}
