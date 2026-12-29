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


def test_experiment_audit_write_rolls_back_with_experiment_write(memory_database):
    experiments, datasets, audit = _Repository(), _Repository(), _AuditRepository()
    unit = SQLiteExperimentDomainUnitOfWork(
        memory_database, experiments=experiments,
        dataset_versions=datasets, audit_events=audit,
    )
    with pytest.raises(RuntimeError, match="rollback sentinel"):
        with unit.transaction() as tx:
            tx.experiments.add("experiment")
            tx.audit_events.append("audit-event")
            raise RuntimeError("rollback sentinel")
    assert experiments.connections[0] is audit.connections[0]
