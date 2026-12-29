"""Experiment transaction composition contract tests."""
import pytest

from dvbaros.persistence.experiment_transaction_composition import (
    SQLiteExperimentDomainUnitOfWork,
)


class _Repository:
    def __init__(self):
        self.connections = []

    def add(self, record, *, connection=None):
        self.connections.append(connection)
        return record

    def get_or_raise(self, record_id, *, connection=None):
        self.connections.append(connection)
        return record_id

    def update_status(self, *args, connection=None, **kwargs):
        self.connections.append(connection)

    def add_result(self, result, *, connection=None):
        self.connections.append(connection)
        return result


class _AuditRepository(_Repository):
    def append(self, event, *, connection=None):
        self.connections.append(connection)
        return event


def test_experiment_dataset_and_audit_views_share_one_transaction(memory_database):
    experiments, datasets, audit = _Repository(), _Repository(), _AuditRepository()
    unit = SQLiteExperimentDomainUnitOfWork(
        memory_database, experiments=experiments,
        dataset_versions=datasets, audit_events=audit,
    )
    with unit.transaction() as tx:
        tx.experiments.add("experiment")
        tx.dataset_versions.get_or_raise("dataset-version")
        tx.audit_events.append("audit-event")
    connections = experiments.connections + datasets.connections + audit.connections
    assert len(connections) == 3
    assert all(connection is connections[0] for connection in connections)


def test_experiment_repository_view_expires_after_transaction(memory_database):
    experiments, datasets, audit = _Repository(), _Repository(), _AuditRepository()
    unit = SQLiteExperimentDomainUnitOfWork(
        memory_database, experiments=experiments,
        dataset_versions=datasets, audit_events=audit,
    )
    with unit.transaction() as tx:
        escaped = tx.experiments
    with pytest.raises(RuntimeError, match="after transaction exit"):
        escaped.get_or_raise("experiment")


def test_experiment_and_audit_persistence_roll_back_together(memory_database):
    from datetime import datetime, timezone

    from dvbaros.domain.enums import AuditActorType, AuditEventType
    from dvbaros.domain.experiment import ExperimentRecord
    from dvbaros.domain.models import AuditEvent, ExperimentSpecification
    from dvbaros.domain.research_project import DatasetRecord, DatasetVersion
    from dvbaros.persistence.experiment_repository import ExperimentRepository
    from dvbaros.persistence.repositories import AuditEventRepository
    from dvbaros.persistence.research_asset_repositories import (
        DatasetRecordRepository,
        DatasetVersionRepository,
    )

    now = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
    memory_database.initialize()
    experiments = ExperimentRepository(memory_database)
    dataset_records = DatasetRecordRepository(memory_database)
    datasets = DatasetVersionRepository(memory_database)
    audit = AuditEventRepository(memory_database)
    dataset_records.add(DatasetRecord(
        id="dataset-rollback",
        title="Rollback test dataset",
        description="Dataset used to satisfy the experiment foreign key",
        domain="computing",
        created_by="director",
        created_at=now,
    ))
    datasets.add(DatasetVersion(
        id="dataset-version-rollback",
        dataset_id="dataset-rollback",
        version="1",
        manifest_schema_version=1,
        manifest_digest="a" * 64,
        manifest_json='{"schema_version":1}',
        created_by="director",
        created_at=now,
    ))
    record = ExperimentRecord(
        specification=ExperimentSpecification(
            id="rollback-experiment",
            objective="Verify atomic rollback",
            code_commit="abc123",
            dataset_reference="dataset-rollback",
            dataset_version_id="dataset-version-rollback",
            dataset_version="1",
            dataset_hash="a" * 64,
            dependency_specification_reference="requirements.lock",
            environment_id="local-cpu",
            created_at=now,
        ),
        updated_at=now,
    )
    unit = SQLiteExperimentDomainUnitOfWork(
        memory_database,
        experiments=experiments,
        dataset_versions=datasets,
        audit_events=audit,
    )

    with pytest.raises(RuntimeError, match="rollback sentinel"):
        with unit.transaction() as tx:
            tx.experiments.add(record)
            tx.audit_events.append(AuditEvent(
                id="rollback-audit",
                occurred_at=now,
                event_type=AuditEventType.EXPERIMENT_CREATED,
                actor_id="director",
                actor_type=AuditActorType.UNKNOWN,
                entity_type="experiment",
                entity_id="rollback-experiment",
            ))
            raise RuntimeError("rollback sentinel")

    assert experiments.get("rollback-experiment") is None
    assert audit.list(entity_type="experiment", entity_id="rollback-experiment") == []
