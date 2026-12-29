"""Shared deterministic fixtures for Phase 1 and the local Phases 2-8 MVP."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from dvbaros.domain.enums import ApprovalDecision, GatedActionType
from dvbaros.persistence.continuity_repository import (
    CheckpointRepository,
    HandoverPackageRepository,
)
from dvbaros.persistence.database import Database
from dvbaros.persistence.dependency_repository import TaskDependencyRepository
from dvbaros.persistence.evidence_repository import EvidenceRepository
from dvbaros.persistence.repositories import (
    ApprovalDecisionRepository,
    ApprovalRequestRepository,
    AuditEventRepository,
    TaskRepository,
)
from dvbaros.persistence.specialist_repository import SpecialistRepository
from dvbaros.services.approval_service import (
    ApprovalAuthorityError,
    ApprovalService,
    VerifiedDirectorPrincipal,
)
from dvbaros.services.audit_service import AuditService
from dvbaros.services.checkpoint import CheckpointService
from dvbaros.services.compute_manager import ComputeManager, ExecutionEnvironmentRegistry
from dvbaros.services.orchestrator import TaskOrchestrator
from dvbaros.services.quality_gate import LocalCommandQualityGate
from dvbaros.services.task_dependencies import TaskDependencyService
from dvbaros.services.task_queue import TaskQueue
from dvbaros.services.workforce import SpecialistRegistry

FIXED_NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def memory_database() -> Database:
    database = Database(":memory:")
    database.initialize()
    yield database
    database.close()


@dataclass(frozen=True, slots=True)
class TestOnlyPrincipal:
    """Unverifiable outside this test fixture; never production authority."""

    subject: str = "test-only-principal"
    verification_source: str = "test-only-trusted-verifier"


class TestOnlyDirectorVerifier:
    """TEST FIXTURE ONLY.

    This is a deliberate local test double for the trusted verifier boundary.
    It is not Project Director approval, not authentication, and must never be
    used in production wiring. Production defaults remain fail-closed.
    """

    def verify_project_director(self, principal: object) -> VerifiedDirectorPrincipal:
        if not isinstance(principal, TestOnlyPrincipal):
            raise ApprovalAuthorityError("test fixture principal required")
        return VerifiedDirectorPrincipal(
            subject="test-director-subject",
            verification_source="test-only-fixture-not-real-approval",
            issued_at=FIXED_NOW,
        )


def approve_for_test(harness: SimpleNamespace, task_id: str) -> str:
    """Record a test-only approval decision for a task ID."""
    request = harness.approvals.create_request(
        action_type=GatedActionType.OPERATIONAL_TASK_EXECUTION,
        action_reference=task_id,
        requested_by="test-agent",
        reason="test-only fixture approval",
    )
    harness.approvals.record_decision(
        request_id=request.id,
        decision=ApprovalDecision.APPROVED,
        principal=TestOnlyPrincipal(),
        reason="test-only fixture approval",
    )
    return request.id


@pytest.fixture
def mvp_harness(memory_database: Database) -> SimpleNamespace:
    """Wire all local MVP services over one deterministic in-memory database."""
    audit = AuditService(memory_database, clock=lambda: FIXED_NOW)
    approvals = ApprovalService(
        memory_database,
        audit=audit,
        authority_verifier=TestOnlyDirectorVerifier(),
        clock=lambda: FIXED_NOW,
    )
    tasks = TaskRepository(memory_database)
    dependencies_repo = TaskDependencyRepository(memory_database)
    dependencies = TaskDependencyService(
        tasks, dependencies_repo, audit, clock=lambda: FIXED_NOW
    )
    evidence = EvidenceRepository(memory_database)
    orchestrator = TaskOrchestrator(
        memory_database,
        tasks,
        dependencies,
        approvals,
        audit,
        evidence,
        clock=lambda: FIXED_NOW,
    )
    specialists = SpecialistRepository(memory_database)
    workforce = SpecialistRegistry(specialists)
    checkpoints = CheckpointRepository(memory_database)
    handovers = HandoverPackageRepository(memory_database)
    continuity = CheckpointService(
        checkpoints, handovers, audit, clock=lambda: FIXED_NOW
    )
    environments = ExecutionEnvironmentRegistry()
    return SimpleNamespace(
        database=memory_database,
        audit=audit,
        approvals=approvals,
        tasks=tasks,
        dependencies_repo=dependencies_repo,
        dependencies=dependencies,
        evidence=evidence,
        orchestrator=orchestrator,
        queue=TaskQueue(tasks, dependencies),
        specialists=specialists,
        workforce=workforce,
        checkpoints=checkpoints,
        handovers=handovers,
        continuity=continuity,
        environments=environments,
        compute=ComputeManager(environments, audit, clock=lambda: FIXED_NOW),
        gate=LocalCommandQualityGate(
            evidence, audit, tasks, clock=lambda: FIXED_NOW, timeout_seconds=30
        ),
        approval_requests=ApprovalRequestRepository(memory_database),
        approval_decisions=ApprovalDecisionRepository(memory_database),
        audit_events=AuditEventRepository(memory_database),
    )


@pytest.fixture
def test_director_principal() -> TestOnlyPrincipal:
    """Provide the test-only principal accepted by the test-only approval verifier."""
    return TestOnlyPrincipal()
