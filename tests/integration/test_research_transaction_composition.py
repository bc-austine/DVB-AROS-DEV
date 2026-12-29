"""Atomicity and lifetime tests for research child transaction composition."""
from datetime import datetime, timezone

import pytest

from dvbaros.domain.enums import AuditActorType, AuditEventType
from dvbaros.domain.models import AuditEvent
from dvbaros.domain.research_project import ResearchObjective
from dvbaros.persistence.research_project_repository import ResearchProjectRepository
from dvbaros.persistence.research_asset_repositories import ResearchObjectiveRepository
from dvbaros.persistence.repositories import AuditEventRepository
from dvbaros.persistence.research_transaction_composition import SQLiteResearchDomainUnitOfWork
from dvbaros.services.research_project_service import ResearchProjectService

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)


def _unit(database):
    return SQLiteResearchDomainUnitOfWork(
        database,
        projects=ResearchProjectRepository(database),
        objectives=ResearchObjectiveRepository(database),
        audit_events=AuditEventRepository(database),
    )


def _objective():
    return ResearchObjective(
        id="objective-tx-1", project_id="project-tx-1",
        title="Atomic objective", description="Test transaction boundary",
        success_criteria=["persist with audit"], created_at=NOW, updated_at=NOW,
    )


def _event():
    return AuditEvent(
        id="audit-objective-tx-1", occurred_at=NOW,
        event_type=AuditEventType.RESEARCH_OBJECTIVE_CREATED,
        actor_id="director", actor_type=AuditActorType.UNKNOWN,
        entity_type="research_objective", entity_id="objective-tx-1",
        metadata={"project_id": "project-tx-1"},
    )


def _create_project(database):
    return ResearchProjectService(
        database, ResearchProjectRepository(database), None,
        # Project creation uses approval only for governed lifecycle transitions.
        audit=None, id_factory=lambda: "project-tx-1", clock=lambda: NOW,
    )


def test_objective_and_audit_share_one_commit(memory_database):
    # Seed a project through its repository to isolate the child transaction.
    from dvbaros.domain.research_project import ResearchProject
    project = ResearchProject(
        id="project-tx-1", title="Study", summary="Summary",
        domain="computing", owner_id="director", scope="Scope",
        created_at=NOW, updated_at=NOW,
    )
    with memory_database.transaction() as connection:
        ResearchProjectRepository(memory_database).add(project, connection=connection)

    with _unit(memory_database).transaction() as tx:
        tx.objectives.add(_objective())
        tx.audit_events.append(_event())
        assert tx.objectives.get_or_raise("objective-tx-1").project_id == "project-tx-1"
        assert tx.audit_events.count() == 1

    with memory_database.transaction() as connection:
        assert connection.execute(
            "SELECT id FROM research_objectives WHERE id = ?", ("objective-tx-1",)
        ).fetchone() is not None
        assert connection.execute(
            "SELECT id FROM audit_events WHERE id = ?", ("audit-objective-tx-1",)
        ).fetchone() is not None


def test_child_and_audit_roll_back_together(memory_database):
    from dvbaros.domain.research_project import ResearchProject
    project = ResearchProject(
        id="project-tx-1", title="Study", summary="Summary",
        domain="computing", owner_id="director", scope="Scope",
        created_at=NOW, updated_at=NOW,
    )
    with memory_database.transaction() as connection:
        ResearchProjectRepository(memory_database).add(project, connection=connection)

    with pytest.raises(RuntimeError, match="rollback child"):
        with _unit(memory_database).transaction() as tx:
            tx.objectives.add(_objective())
            tx.audit_events.append(_event())
            raise RuntimeError("rollback child")

    with memory_database.transaction() as connection:
        assert connection.execute(
            "SELECT id FROM research_objectives WHERE id = ?", ("objective-tx-1",)
        ).fetchone() is None
        assert connection.execute(
            "SELECT id FROM audit_events WHERE id = ?", ("audit-objective-tx-1",)
        ).fetchone() is None


def test_research_repository_view_expires_after_transaction(memory_database):
    from dvbaros.domain.research_project import ResearchProject
    project = ResearchProject(
        id="project-tx-1", title="Study", summary="Summary",
        domain="computing", owner_id="director", scope="Scope",
        created_at=NOW, updated_at=NOW,
    )
    with memory_database.transaction() as connection:
        ResearchProjectRepository(memory_database).add(project, connection=connection)

    with _unit(memory_database).transaction() as tx:
        objectives = tx.objectives
        objectives.add(_objective())

    with pytest.raises(RuntimeError, match="after transaction exit"):
        objectives.get("objective-tx-1")
