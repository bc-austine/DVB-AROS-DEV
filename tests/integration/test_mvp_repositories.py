"""Round-trip checks for the additive version 2 repositories."""

from __future__ import annotations

from datetime import datetime, timezone

from dvbaros.domain.enums import (
    CheckpointStatus,
    DependencyKind,
    EvidenceStatus,
    HandoverStatus,
    SpecialistRole,
    SpecialistStatus,
)
from dvbaros.domain.models import (
    Checkpoint,
    EvidenceRecord,
    HandoverPackage,
    Specialist,
    TaskDependency,
)
from dvbaros.persistence.continuity_repository import (
    CheckpointRepository,
    HandoverPackageRepository,
)
from dvbaros.persistence.database import Database
from dvbaros.persistence.dependency_repository import TaskDependencyRepository
from dvbaros.persistence.evidence_repository import EvidenceRepository
from dvbaros.persistence.specialist_repository import SpecialistRepository

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)


def test_dependency_repository_round_trip(memory_database: Database) -> None:
    repository = TaskDependencyRepository(memory_database)
    edge = TaskDependency(
        id="dep-1",
        task_id="T-2",
        depends_on_task_id="T-1",
        kind=DependencyKind.HARD,
        created_at=NOW,
    )
    repository.add(edge)
    assert repository.get("dep-1") == edge
    assert repository.list_for_task("T-2") == [edge]
    assert repository.list_for_task("T-2", kind=DependencyKind.SOFT) == []


def test_specialist_repository_round_trip(memory_database: Database) -> None:
    repository = SpecialistRepository(memory_database)
    specialist = Specialist(
        id="S-1",
        role=SpecialistRole.VERIFICATION_ENGINEER,
        display_name="Verification Engineer",
        instructions="Verify evidence",
        status=SpecialistStatus.ACTIVE,
        created_at=NOW,
    )
    repository.add(specialist)
    assert repository.get_or_raise("S-1") == specialist
    assert repository.list(status=SpecialistStatus.ACTIVE) == [specialist]


def test_evidence_repository_latest_and_filters(memory_database: Database) -> None:
    repository = EvidenceRepository(memory_database)
    older = EvidenceRecord(
        id="E-1",
        task_id="T-1",
        evidence_type="quality_gate",
        status=EvidenceStatus.FAILED,
        command="python -m pytest",
        exit_code=1,
        output_digest="older",
        captured_at=NOW,
    )
    newer = EvidenceRecord(
        id="E-2",
        task_id="T-1",
        evidence_type="quality_gate",
        status=EvidenceStatus.PASSED,
        command="python -m pytest",
        exit_code=0,
        output_digest="newer",
        captured_at=datetime(2026, 12, 18, 11, 0, tzinfo=timezone.utc),
    )
    repository.add(older)
    repository.add(newer)
    assert repository.latest_for_task("T-1") == newer
    assert repository.list_for_task("T-1", status=EvidenceStatus.FAILED) == [older]
    assert repository.latest_for_task("T-1", evidence_type="compute_dry_run") is None


def test_checkpoint_and_handover_repository_round_trip(memory_database: Database) -> None:
    checkpoints = CheckpointRepository(memory_database)
    handovers = HandoverPackageRepository(memory_database)
    checkpoint = Checkpoint(
        id="C-1",
        job_id="J-1",
        task_id="T-1",
        status=CheckpointStatus.CREATED,
        location="checkpoint://T-1/1",
        code_commit="abc123",
        created_at=NOW,
    )
    package = HandoverPackage(
        id="H-1",
        task_id="T-1",
        from_specialist_id="S-1",
        to_specialist_id="S-2",
        status=HandoverStatus.VALID,
        summary="bounded result",
        created_at=NOW,
    )
    checkpoints.add(checkpoint)
    handovers.add(package)
    assert checkpoints.latest_valid("T-1") == checkpoint
    assert checkpoints.latest_valid("T-2") is None
    assert handovers.list_for_task("T-1", status=HandoverStatus.VALID) == [package]

    checkpoints.update_status("C-1", CheckpointStatus.RESTORED)
    restored = checkpoints.get("C-1")
    assert restored is not None
    assert restored.status is CheckpointStatus.RESTORED
    assert checkpoints.latest_valid("T-1") is None
