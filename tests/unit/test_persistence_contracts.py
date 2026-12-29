"""Contracts for database-independent transaction coordination."""

from __future__ import annotations

from dvbaros.persistence.contracts import PersistenceSession, UnitOfWork
from dvbaros.persistence.database import Database
from dvbaros.persistence.ports import (
    ApprovalDecisionRepositoryPort,
    ApprovalRequestRepositoryPort,
    AuditEventRepositoryPort,
    EvidenceRepositoryPort,
    ResearchProjectRepositoryPort,
    TaskDependencyRepositoryPort,
    TaskRepositoryPort,
)
from dvbaros.persistence.dependency_repository import TaskDependencyRepository
from dvbaros.persistence.evidence_repository import EvidenceRepository
from dvbaros.persistence.repositories import (
    ApprovalDecisionRepository,
    ApprovalRequestRepository,
    AuditEventRepository,
    TaskRepository,
)
from dvbaros.persistence.research_project_repository import ResearchProjectRepository


def test_sqlite_database_satisfies_unit_of_work_contract() -> None:
    database = Database(":memory:")
    try:
        database.initialize()
        assert isinstance(database, UnitOfWork)
        with database.transaction() as session:
            assert isinstance(session, PersistenceSession)
            session.execute(
                "INSERT INTO tasks "
                "(id,title,description,status,priority,acceptance_criteria,created_at,updated_at,metadata) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                ("uow-contract-task", "Contract", "", "draft", "normal", "[]", "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00", "{}"),
            )
        with database.transaction() as session:
            row = session.execute(
                "SELECT id FROM tasks WHERE id = ?", ("uow-contract-task",)
            ).fetchone()
            assert row is not None
            assert row["id"] == "uow-contract-task"
    finally:
        database.close()


def test_unit_of_work_rolls_back_on_exception() -> None:
    database = Database(":memory:")
    try:
        database.initialize()
        try:
            with database.transaction() as session:
                session.execute(
                    "INSERT INTO tasks "
                    "(id,title,description,status,priority,acceptance_criteria,created_at,updated_at,metadata) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    ("rollback-contract-task", "Rollback", "", "draft", "normal", "[]", "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00", "{}"),
                )
                raise RuntimeError("force rollback")
        except RuntimeError:
            pass
        with database.transaction() as session:
            row = session.execute(
                "SELECT id FROM tasks WHERE id = ?", ("rollback-contract-task",)
            ).fetchone()
            assert row is None
    finally:
        database.close()


def test_sqlite_research_project_repository_satisfies_application_port() -> None:
    database = Database(":memory:")
    try:
        database.initialize()
        repository = ResearchProjectRepository(database)
        assert isinstance(repository, ResearchProjectRepositoryPort)
    finally:
        database.close()



def test_sqlite_core_repositories_satisfy_capability_ports() -> None:
    database = Database(":memory:")
    try:
        database.initialize()
        assert isinstance(TaskRepository(database), TaskRepositoryPort)
        assert isinstance(ApprovalRequestRepository(database), ApprovalRequestRepositoryPort)
        assert isinstance(ApprovalDecisionRepository(database), ApprovalDecisionRepositoryPort)
        assert isinstance(AuditEventRepository(database), AuditEventRepositoryPort)
        assert isinstance(TaskDependencyRepository(database), TaskDependencyRepositoryPort)
        assert isinstance(EvidenceRepository(database), EvidenceRepositoryPort)
    finally:
        database.close()
