"""Dataset transaction composition contract tests."""
import pytest

from dvbaros.persistence.dataset_transaction_composition import (
    SQLiteDatasetDomainUnitOfWork,
)


class _Repository:
    def __init__(self):
        self.connections = []

    def add(self, record, *, connection=None):
        self.connections.append(connection)
        return record

    def get(self, record_id, *, connection=None):
        self.connections.append(connection)
        return record_id

    def get_or_raise(self, record_id, *, connection=None):
        self.connections.append(connection)
        return record_id

    def list_for_parent(self, parent_id, *, limit=100, offset=0, connection=None):
        self.connections.append(connection)
        return []


class _ImmutableVersionRepository(_Repository):
    def update(self, record, *, connection=None):
        raise ValueError("dataset versions are immutable; register a new version")


def test_dataset_views_share_one_owned_transaction(memory_database):
    records = _Repository()
    versions = _ImmutableVersionRepository()
    project_links = _Repository()
    question_links = _Repository()
    audit = _Repository()
    unit = SQLiteDatasetDomainUnitOfWork(
        memory_database,
        dataset_records=records,
        dataset_versions=versions,
        project_dataset_links=project_links,
        question_dataset_links=question_links,
        audit_events=audit,
    )

    with unit.transaction() as tx:
        tx.dataset_records.add("record")
        tx.dataset_versions.get("version")
        tx.project_dataset_links.add("project-link")
        tx.question_dataset_links.add("question-link")

    connections = (
        records.connections + versions.connections
        + project_links.connections + question_links.connections
    )
    assert len(connections) == 4
    assert all(connection is connections[0] for connection in connections)


def test_dataset_repository_view_expires_after_transaction(memory_database):
    records = _Repository()
    unit = SQLiteDatasetDomainUnitOfWork(
        memory_database,
        dataset_records=records,
        dataset_versions=_ImmutableVersionRepository(),
        project_dataset_links=_Repository(),
        question_dataset_links=_Repository(),
        audit_events=_Repository(),
    )

    with unit.transaction() as tx:
        escaped = tx.dataset_records

    with pytest.raises(RuntimeError, match="after transaction exit"):
        escaped.get("dataset-1")


def test_dataset_version_updates_remain_rejected(memory_database):
    versions = _ImmutableVersionRepository()
    unit = SQLiteDatasetDomainUnitOfWork(
        memory_database,
        dataset_records=_Repository(),
        dataset_versions=versions,
        project_dataset_links=_Repository(),
        question_dataset_links=_Repository(),
        audit_events=_Repository(),
    )

    with unit.transaction() as tx:
        with pytest.raises(ValueError, match="immutable"):
            tx.dataset_versions.update(object())
