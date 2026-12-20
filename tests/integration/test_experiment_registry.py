"""Integration coverage for SQLite-backed experiment persistence and lifecycle."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from dvbaros.domain.enums import ExperimentStatus, VerificationStatus
from dvbaros.domain.experiment import ExperimentRecord, InvalidExperimentTransitionError
from dvbaros.persistence.database import Database
from dvbaros.persistence.errors import (
    DuplicateRecordError,
    ImmutableExperimentFieldError,
    RecordNotFoundError,
)
from dvbaros.services.experiment_registry import ExperimentRegistryService
from tests.conftest import FIXED_NOW
from tests.helpers_experiment import make_spec


class StepClock:
    """Deterministic clock that advances by a fixed step on each read."""

    def __init__(self, start: datetime = FIXED_NOW) -> None:
        self.current = start
        self.step = timedelta(minutes=1)

    def __call__(self) -> datetime:
        value = self.current
        self.current += self.step
        return value


def build_service(database: Database) -> ExperimentRegistryService:
    return ExperimentRegistryService(database, clock=StepClock())


def test_create_get_list_and_filter(memory_database: Database) -> None:
    service = build_service(memory_database)
    first = service.create(make_spec("EXP-A"))
    second = service.create(
        make_spec(
            "EXP-B",
            dataset_reference="public-dataset-beta",
            dataset_version="2.0.0",
            environment_id="env-remote-dryrun",
        )
    )

    assert service.get("EXP-A") == first
    assert service.get_or_raise("EXP-B") == second
    assert service.get("missing") is None

    assert [item.specification.id for item in service.list()] == ["EXP-A", "EXP-B"]
    assert [item.specification.id for item in service.list(status="planned")] == [
        "EXP-A",
        "EXP-B",
    ]
    assert [
        item.specification.id
        for item in service.list(dataset_reference="public-dataset-beta")
    ] == ["EXP-B"]
    assert [
        item.specification.id
        for item in service.list(dataset_version="1.0.0", environment_id="env-local")
    ] == ["EXP-A"]
    assert [item.specification.id for item in service.list(limit=1, offset=1)] == [
        "EXP-B"
    ]


def test_duplicate_and_missing_records_fail_explicitly(
    memory_database: Database,
) -> None:
    service = build_service(memory_database)
    service.create(make_spec("EXP-DUP"))

    with pytest.raises(DuplicateRecordError):
        service.create(make_spec("EXP-DUP"))
    with pytest.raises(RecordNotFoundError):
        service.get_or_raise("EXP-MISSING")
    with pytest.raises(RecordNotFoundError):
        service.delete("EXP-MISSING")
    with pytest.raises(RecordNotFoundError):
        service.transition("EXP-MISSING", ExperimentStatus.RUNNING)


def test_lifecycle_transitions_persist_timestamps_and_evidence(
    memory_database: Database,
) -> None:
    service = build_service(memory_database)
    created = service.create(make_spec("EXP-LIFE"))
    assert created.specification.status is ExperimentStatus.PLANNED
    assert created.started_at is None

    running = service.transition("EXP-LIFE", ExperimentStatus.RUNNING)
    assert running.specification.status is ExperimentStatus.RUNNING
    assert running.started_at is not None
    assert running.ended_at is None
    assert running.evidence_metadata["last_transition"] == "planned->running"

    completed = service.transition(
        "EXP-LIFE",
        ExperimentStatus.COMPLETED,
        metrics={"accuracy": 0.91, "note": "local dry run"},
        evidence_locations=["reports/local-run.json"],
        metadata={"reviewer_note": "checked locally"},
    )
    assert completed.specification.status is ExperimentStatus.COMPLETED
    assert completed.started_at is not None
    assert completed.ended_at is not None
    assert completed.ended_at >= completed.started_at

    result = service.repository.get_result("EXP-LIFE")
    assert result is not None
    assert result.status is ExperimentStatus.COMPLETED
    assert result.metrics["accuracy"] == 0.91
    assert result.evidence_locations == ["reports/local-run.json"]
    assert result.metadata == {"reviewer_note": "checked locally"}
    assert result.ended_at == completed.ended_at


def test_cancel_from_planned_records_a_consistent_window(
    memory_database: Database,
) -> None:
    service = build_service(memory_database)
    service.create(make_spec("EXP-CANCEL"))
    cancelled = service.transition("EXP-CANCEL", ExperimentStatus.CANCELLED)
    assert cancelled.specification.status is ExperimentStatus.CANCELLED
    assert cancelled.started_at is not None
    assert cancelled.ended_at == cancelled.started_at
    with pytest.raises(InvalidExperimentTransitionError):
        service.transition("EXP-CANCEL", ExperimentStatus.RUNNING)


def test_invalid_transition_rolls_back_all_writes(memory_database: Database) -> None:
    service = build_service(memory_database)
    before = service.create(make_spec("EXP-ROLLBACK"))

    with pytest.raises(InvalidExperimentTransitionError):
        service.transition(
            "EXP-ROLLBACK",
            ExperimentStatus.COMPLETED,
            metrics={"accuracy": 0.5},
        )

    after = service.get_or_raise("EXP-ROLLBACK")
    assert after == before
    assert service.repository.get_result("EXP-ROLLBACK") is None


def test_failed_validation_inside_transition_rolls_back_status(
    memory_database: Database,
) -> None:
    service = build_service(memory_database)
    service.create(make_spec("EXP-VALIDATION"))
    service.transition("EXP-VALIDATION", ExperimentStatus.RUNNING)

    with pytest.raises(ValidationError):
        service.transition(
            "EXP-VALIDATION",
            ExperimentStatus.COMPLETED,
            verification_status=VerificationStatus.ACCEPTED,
            verified_by=None,
        )
    assert (
        service.get_or_raise("EXP-VALIDATION").specification.status
        is ExperimentStatus.RUNNING
    )


def test_repository_transaction_rollback_discards_writes(
    memory_database: Database,
) -> None:
    service = build_service(memory_database)
    repository = service.repository
    spec = make_spec("EXP-TX")
    record = ExperimentRecord(specification=spec, updated_at=spec.created_at)
    with pytest.raises(RuntimeError, match="abort"):
        with memory_database.transaction() as connection:
            repository.add(record, connection=connection)
            raise RuntimeError("abort")
    assert repository.get("EXP-TX") is None


def test_malformed_and_secret_like_metadata_are_rejected(
    memory_database: Database,
) -> None:
    service = build_service(memory_database)
    secret_value = "integration-test-only-value"

    with pytest.raises(ValidationError) as exc:
        service.create(make_spec("EXP-BAD", status="unknown"))  # type: ignore[arg-type]
    assert secret_value not in str(exc.value)

    with pytest.raises(ValidationError) as exc:
        service.create(make_spec("EXP-SECRET", configuration={"api_key": secret_value}))
    assert secret_value not in str(exc.value)
    assert "api_key" not in str(exc.value)

    service.create(make_spec("EXP-META"))
    with pytest.raises(ValidationError) as exc:
        service.transition(
            "EXP-META",
            ExperimentStatus.RUNNING,
            metadata={"nested": {"client_secret": secret_value}},
        )
    assert secret_value not in str(exc.value)
    assert service.get_or_raise("EXP-META").specification.status is (
        ExperimentStatus.PLANNED
    )


def test_record_evidence_updates_result_and_metadata(
    memory_database: Database,
) -> None:
    service = build_service(memory_database)
    service.create(make_spec("EXP-EVIDENCE"))
    service.transition("EXP-EVIDENCE", ExperimentStatus.RUNNING)

    result = service.record_evidence(
        "EXP-EVIDENCE",
        metrics={"loss": 0.25},
        evidence_locations=["evidence/metrics.json"],
        metadata={"source": "local-dry-run"},
    )
    assert result.metrics == {"loss": 0.25}
    assert result.evidence_locations == ["evidence/metrics.json"]
    record = service.get_or_raise("EXP-EVIDENCE")
    assert record.evidence_metadata["source"] == "local-dry-run"
    assert record.evidence_metadata["last_transition"] == "planned->running"


def test_persistence_survives_service_restart(tmp_path: Path) -> None:
    path = tmp_path / "experiment-registry.sqlite3"
    first_database = Database(path)
    first_service = build_service(first_database)
    first_service.create(make_spec("EXP-RESTART"))
    first_service.transition("EXP-RESTART", ExperimentStatus.RUNNING)
    first_database.close()

    second_database = Database(path)
    second_service = build_service(second_database)
    restored = second_service.get_or_raise("EXP-RESTART")
    assert restored.specification.status is ExperimentStatus.RUNNING
    assert restored.started_at is not None
    assert second_service.repository.get_result("EXP-RESTART") is not None

    version = second_database.connect().execute(
        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    ).fetchone()[0]
    assert version == "3"
    second_database.close()


def test_delete_removes_experiment_and_result(memory_database: Database) -> None:
    service = build_service(memory_database)
    service.create(make_spec("EXP-DELETE"))
    service.transition("EXP-DELETE", ExperimentStatus.RUNNING)
    assert service.repository.get_result("EXP-DELETE") is not None

    service.delete("EXP-DELETE")
    assert service.get("EXP-DELETE") is None
    assert service.repository.get_result("EXP-DELETE") is None


def _forge(
    record: ExperimentRecord,
    *,
    spec: dict[str, Any] | None = None,
    **record_changes: Any,
) -> ExperimentRecord:
    """Build a structurally valid record that attempts a forbidden change.

    ``model_copy`` bypasses field validation so the test reproduces a caller
    that constructs a record directly instead of using the service lifecycle.
    """
    if spec:
        record_changes["specification"] = record.specification.model_copy(update=spec)
    return record.model_copy(update=record_changes)


def _later(minutes: int) -> datetime:
    return FIXED_NOW + timedelta(minutes=minutes)


@pytest.mark.parametrize(
    "target,window",
    [
        (ExperimentStatus.COMPLETED, {"started_at": _later(1), "ended_at": _later(2)}),
        (ExperimentStatus.FAILED, {"started_at": _later(1), "ended_at": _later(2)}),
    ],
)
def test_update_cannot_skip_from_planned_to_a_terminal_state(
    memory_database: Database,
    target: ExperimentStatus,
    window: dict[str, Any],
) -> None:
    service = build_service(memory_database)
    original = service.create(make_spec("EXP-SKIP"))

    with pytest.raises(ImmutableExperimentFieldError):
        service.update(
            _forge(
                original,
                spec={"status": target},
                updated_at=_later(2),
                **window,
            )
        )

    assert service.get_or_raise("EXP-SKIP") == original
    assert service.repository.get_result("EXP-SKIP") is None


@pytest.mark.parametrize(
    "setup,target,window",
    [
        (
            ExperimentStatus.RUNNING,
            ExperimentStatus.PLANNED,
            {"started_at": None, "ended_at": None},
        ),
        (
            ExperimentStatus.COMPLETED,
            ExperimentStatus.RUNNING,
            {"ended_at": None},
        ),
        (
            ExperimentStatus.FAILED,
            ExperimentStatus.PLANNED,
            {"started_at": None, "ended_at": None},
        ),
        (
            ExperimentStatus.CANCELLED,
            ExperimentStatus.RUNNING,
            {"ended_at": None},
        ),
    ],
)
def test_update_cannot_move_backwards_or_leave_a_terminal_state(
    memory_database: Database,
    setup: ExperimentStatus,
    target: ExperimentStatus,
    window: dict[str, Any],
) -> None:
    service = build_service(memory_database)
    service.create(make_spec("EXP-BACK"))
    if setup is ExperimentStatus.RUNNING:
        service.transition("EXP-BACK", ExperimentStatus.RUNNING)
    elif setup is ExperimentStatus.CANCELLED:
        service.transition("EXP-BACK", ExperimentStatus.CANCELLED)
    else:
        service.transition("EXP-BACK", ExperimentStatus.RUNNING)
        service.transition("EXP-BACK", setup)
    original = service.get_or_raise("EXP-BACK")

    with pytest.raises(ImmutableExperimentFieldError):
        service.update(
            _forge(
                original,
                spec={"status": target},
                updated_at=_later(9),
                **window,
            )
        )

    assert service.get_or_raise("EXP-BACK") == original


def test_immutable_identity_and_creation_timestamp_cannot_be_overwritten(
    memory_database: Database,
) -> None:
    service = build_service(memory_database)
    original = service.create(make_spec("EXP-ID"))
    forged_created = _forge(
        original,
        spec={"created_at": _later(60)},
        updated_at=_later(60),
    )
    with pytest.raises(ImmutableExperimentFieldError):
        service.update(forged_created)

    forged_id = _forge(original, spec={"id": "EXP-RENAMED"})
    with pytest.raises(RecordNotFoundError):
        service.update(forged_id)

    assert service.get_or_raise("EXP-ID") == original
    assert service.get("EXP-RENAMED") is None


def test_rejected_update_leaves_every_persisted_field_unchanged(
    memory_database: Database,
) -> None:
    service = build_service(memory_database)
    original = service.create(make_spec("EXP-ATOMIC"))

    forged = _forge(
        original,
        spec={"status": ExperimentStatus.COMPLETED, "objective": "Forbidden objective"},
        updated_at=_later(3),
        started_at=_later(1),
        ended_at=_later(2),
        evidence_metadata={"injected": "value"},
    )
    with pytest.raises(ImmutableExperimentFieldError):
        service.update(forged)

    assert service.get_or_raise("EXP-ATOMIC") == original
    assert service.repository.get_result("EXP-ATOMIC") is None


def test_repository_update_cannot_bypass_lifecycle_rules(
    memory_database: Database,
) -> None:
    service = build_service(memory_database)
    repository = service.repository
    original = service.create(make_spec("EXP-REPO"))

    forged = _forge(
        original,
        spec={"status": ExperimentStatus.COMPLETED},
        updated_at=_later(2),
        started_at=_later(1),
        ended_at=_later(2),
    )
    with pytest.raises(ImmutableExperimentFieldError):
        repository.update(forged)
    with pytest.raises(InvalidExperimentTransitionError):
        repository.update_status(
            "EXP-REPO",
            ExperimentStatus.COMPLETED,
            updated_at=_later(2),
            started_at=_later(1),
            ended_at=_later(2),
        )
    assert repository.get_or_raise("EXP-REPO") == original

    service.transition("EXP-REPO", ExperimentStatus.RUNNING)
    running = repository.get_or_raise("EXP-REPO")
    with pytest.raises(ValidationError):
        repository.update_status(
            "EXP-REPO",
            ExperimentStatus.COMPLETED,
            updated_at=_later(4),
            started_at=running.started_at,
            ended_at=None,
        )
    assert repository.get_or_raise("EXP-REPO") == running


def test_descriptive_update_is_allowed_without_touching_lifecycle(
    memory_database: Database,
) -> None:
    service = build_service(memory_database)
    service.create(make_spec("EXP-DETAIL"))
    service.transition("EXP-DETAIL", ExperimentStatus.RUNNING)
    original = service.get_or_raise("EXP-DETAIL")

    revised = _forge(
        original,
        spec={
            "objective": "Revised deterministic baseline",
            "configuration": {"note": "local-only"},
        },
    )
    updated = service.update(revised)

    assert updated.specification.objective == "Revised deterministic baseline"
    assert updated.specification.configuration == {"note": "local-only"}
    assert updated.specification.status is ExperimentStatus.RUNNING
    assert updated.specification.id == original.specification.id
    assert updated.specification.created_at == original.specification.created_at
    assert updated.updated_at == original.updated_at
    assert updated.started_at == original.started_at
    assert updated.ended_at == original.ended_at
    assert updated.evidence_metadata == original.evidence_metadata


def test_valid_transitions_still_work_after_rejected_update(
    memory_database: Database,
) -> None:
    service = build_service(memory_database)
    service.create(make_spec("EXP-VALID"))
    with pytest.raises(ImmutableExperimentFieldError):
        service.update(
            _forge(
                service.get_or_raise("EXP-VALID"),
                spec={"status": ExperimentStatus.COMPLETED},
                updated_at=_later(2),
                started_at=_later(1),
                ended_at=_later(2),
            )
        )

    running = service.transition("EXP-VALID", ExperimentStatus.RUNNING)
    completed = service.transition(
        "EXP-VALID",
        ExperimentStatus.COMPLETED,
        metrics={"accuracy": 0.8},
    )
    assert running.specification.status is ExperimentStatus.RUNNING
    assert completed.specification.status is ExperimentStatus.COMPLETED
    assert completed.ended_at is not None
    assert service.repository.get_result("EXP-VALID") is not None
