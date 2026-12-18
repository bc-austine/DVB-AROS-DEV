#!/usr/bin/env python3
"""Deterministic local MVP demonstration for Phases 2-8.

Run from the repository root:

    .venv/bin/python scripts/run_mvp_demo.py

IMPORTANT: the verifier in this script is a TEST-ONLY FIXTURE. It simulates the
trusted verifier boundary for a local demonstration. It is not authentication,
not a Project Director decision, and must never be wired into production.
All production/default approval verification remains fail-closed.
"""

from __future__ import annotations

import hashlib
import sys
import tempfile
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from dvbaros.dashboard.status import render_status
from dvbaros.domain.enums import (
    AcceleratorType,
    ApprovalDecision,
    AuditEventType,
    EnvironmentKind,
    EnvironmentStatus,
    EvidenceStatus,
    GatedActionType,
    SpecialistRole,
    SpecialistStatus,
    TaskPriority,
)
from dvbaros.domain.models import (
    CapabilityProfile,
    EvidenceRecord,
    OperationalEnvironment,
    Specialist,
)
from dvbaros.persistence.continuity_repository import (
    CheckpointRepository,
    HandoverPackageRepository,
)
from dvbaros.persistence.database import Database
from dvbaros.persistence.dependency_repository import TaskDependencyRepository
from dvbaros.persistence.evidence_repository import EvidenceRepository
from dvbaros.persistence.repositories import (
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
from dvbaros.services.coding_agent import (
    CodingWorkAssignment,
    DryRunCodingAgentAdapter,
    RepositoryReference,
)
from dvbaros.services.compute_manager import (
    ComputeManager,
    ExecutionEnvironmentRegistry,
    WorkloadRequest,
)
from dvbaros.services.orchestrator import ApprovalRequiredError, TaskOrchestrator
from dvbaros.services.quality_gate import LocalCommandQualityGate
from dvbaros.services.task_dependencies import TaskDependencyService
from dvbaros.services.task_queue import TaskQueue
from dvbaros.services.workforce import SpecialistRegistry
from dvbaros.services.workers import DeterministicSpecialistWorker

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)
CLOCK = lambda: NOW  # noqa: E731 - deterministic demo clock


@dataclass(frozen=True, slots=True)
class DemoOnlyPrincipal:
    """Unverifiable marker used only by the local demo fixture."""

    marker: str = "demo-only-principal"


class DemoOnlyDirectorVerifier:
    """TEST-ONLY FIXTURE for the trusted verifier boundary.

    This class exists solely to make the local demonstration deterministic. It
    does not authenticate anyone, does not represent a Project Director
    decision, and is never used by production wiring. Default production
    verification stays fail-closed.
    """

    def verify_project_director(self, principal: object) -> VerifiedDirectorPrincipal:
        if not isinstance(principal, DemoOnlyPrincipal):
            raise ApprovalAuthorityError("demo fixture principal required")
        return VerifiedDirectorPrincipal(
            subject="demo-test-principal-not-a-director",
            verification_source="test-only-demo-fixture",
            issued_at=NOW,
        )


def _build_services(database: Database) -> SimpleNamespace:
    clock = CLOCK
    audit = AuditService(database, clock=clock)
    approvals = ApprovalService(
        database,
        audit=audit,
        authority_verifier=DemoOnlyDirectorVerifier(),
        clock=clock,
    )
    tasks = TaskRepository(database)
    dependencies_repo = TaskDependencyRepository(database)
    dependencies = TaskDependencyService(tasks, dependencies_repo, audit, clock=clock)
    evidence = EvidenceRepository(database)
    orchestrator = TaskOrchestrator(
        database, tasks, dependencies, approvals, audit, evidence, clock=clock
    )
    specialists = SpecialistRepository(database)
    workforce = SpecialistRegistry(specialists)
    checkpoints = CheckpointRepository(database)
    handovers = HandoverPackageRepository(database)
    continuity = CheckpointService(checkpoints, handovers, audit, clock=clock)
    environments = ExecutionEnvironmentRegistry()
    return SimpleNamespace(
        database=database,
        audit=audit,
        audit_events=AuditEventRepository(database),
        approvals=approvals,
        approval_requests=ApprovalRequestRepository(database),
        tasks=tasks,
        dependencies=dependencies,
        dependencies_repo=dependencies_repo,
        queue=TaskQueue(tasks, dependencies),
        evidence=evidence,
        orchestrator=orchestrator,
        specialists=specialists,
        workforce=workforce,
        checkpoints=checkpoints,
        handovers=handovers,
        continuity=continuity,
        environments=environments,
        compute=ComputeManager(environments, audit, clock=clock),
        gate=LocalCommandQualityGate(evidence, audit, timeout_seconds=120, clock=clock),
    )


def _record_test_approval(services: SimpleNamespace, task_id: str) -> str:
    request = services.approvals.create_request(
        action_type=GatedActionType.OPERATIONAL_TASK_EXECUTION,
        action_reference=task_id,
        requested_by="demo-agent",
        reason="test-only demo fixture decision",
    )
    services.approvals.record_decision(
        request_id=request.id,
        decision=ApprovalDecision.APPROVED,
        principal=DemoOnlyPrincipal(),
        reason="test-only demo fixture decision",
    )
    return request.id


def _record_dry_run_evidence(
    services: SimpleNamespace, task_id: str, evidence_type: str, detail: str
) -> None:
    services.evidence.add(
        EvidenceRecord(
            id=str(uuid.uuid4()),
            task_id=task_id,
            evidence_type=evidence_type,
            status=EvidenceStatus.PASSED,
            command=f"dry-run:{evidence_type}",
            exit_code=0,
            output_digest=hashlib.sha256(detail.encode("utf-8")).hexdigest(),
            captured_at=NOW,
            metadata={"dry_run": True},
        )
    )


def _step(number: int, title: str) -> None:
    print(f"\n{number}. {title}")


def run() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    python_version = f"{sys.version_info.major}.{sys.version_info.minor}"

    with tempfile.TemporaryDirectory(prefix="dvbaros-mvp-") as temp_dir:
        database_path = Path(temp_dir) / "mvp-demo.sqlite3"
        database = Database(database_path)
        database.initialize()
        services = _build_services(database)

        print("DVB-AROS local MVP demonstration (Phases 2-8)")
        print("Approval verifier: TEST-ONLY FIXTURE - not a Project Director decision.")

        services.workforce.register(
            Specialist(
                id="S-ALGO",
                role=SpecialistRole.ALGORITHM_RESEARCHER,
                display_name="Algorithm Researcher",
                instructions="Produce a bounded local plan",
                status=SpecialistStatus.ACTIVE,
            )
        )
        services.workforce.register(
            Specialist(
                id="S-VERIFY",
                role=SpecialistRole.VERIFICATION_ENGINEER,
                display_name="Verification Engineer",
                instructions="Verify local evidence",
                status=SpecialistStatus.ACTIVE,
            )
        )
        services.environments.register(
            OperationalEnvironment(
                id="env-local",
                name="Local CPython",
                kind=EnvironmentKind.LOCAL,
                status=EnvironmentStatus.AVAILABLE,
                capability_profile=CapabilityProfile(
                    id="cap-local",
                    python_version=python_version,
                    accelerator=AcceleratorType.NONE,
                    memory_mb=4096,
                ),
            )
        )

        # Record a rejected unauthorised attempt for the audit demonstration.
        unapproved = services.approvals.create_request(
            action_type=GatedActionType.OPERATIONAL_TASK_EXECUTION,
            action_reference="T-UNAUTHORISED",
            requested_by="demo-agent",
            reason="no decision recorded",
        )
        try:
            services.orchestrator.enqueue(
                task_id="T-UNAUTHORISED",
                title="Unauthorised",
                description="must fail closed",
                request_id=unapproved.id,
                actor_id="demo-agent",
            )
        except ApprovalRequiredError:
            print("Unauthorised enqueue attempt rejected (fail closed).")

        prereq_request = _record_test_approval(services, "T-PREREQ")
        main_request = _record_test_approval(services, "T-MAIN")
        services.orchestrator.enqueue(
            task_id="T-PREREQ",
            title="Prepare baseline",
            description="prepare a local prerequisite",
            request_id=prereq_request,
            actor_id="demo-agent",
            priority=TaskPriority.NORMAL,
            acceptance_criteria=["local result recorded"],
        )
        services.orchestrator.enqueue(
            task_id="T-MAIN",
            title="Integrated MVP check",
            description="run the bounded Phases 2-8 vertical slice",
            request_id=main_request,
            actor_id="demo-agent",
            priority=TaskPriority.HIGH,
            acceptance_criteria=["evidence", "checkpoint", "resume"],
        )
        services.dependencies.add("T-MAIN", "T-PREREQ")

        _step(1, "Project Director-approved tasks enter the orchestrator")
        print(
            "Recorded decisions verified:",
            services.approvals.is_authorized(
                request_id=main_request,
                action_type=GatedActionType.OPERATIONAL_TASK_EXECUTION,
                action_reference="T-MAIN",
            ),
            "(from recorded decision only, never inferred)",
        )
        print("Ready queue:", [task.id for task in services.queue.candidates()])

        _step(2, "Dependency check and dispatch to a registered specialist")
        services.orchestrator.dispatch(
            "T-PREREQ",
            request_id=prereq_request,
            specialist_id="S-VERIFY",
            actor_id="demo-agent",
        )
        print("T-PREREQ:", services.orchestrator.get("T-PREREQ").status.value)

        _step(3, "Worker produces a bounded result and handover artefact")
        prereq_assignment = services.workforce.assign(
            services.orchestrator.get("T-PREREQ"), "S-VERIFY"
        )
        prereq_result = DeterministicSpecialistWorker().execute(prereq_assignment)
        print("Result:", prereq_result.summary)
        print("Artefacts:", list(prereq_result.artefacts))
        services.orchestrator.submit_result("T-PREREQ", actor_id="demo-agent")
        services.gate.run(
            "T-PREREQ", command=(sys.executable, "-c", "print('prereq ok')")
        )
        services.orchestrator.accept(
            "T-PREREQ", request_id=prereq_request, actor_id="demo-agent"
        )
        print("T-PREREQ completed:", services.orchestrator.get("T-PREREQ").status.value)

        services.orchestrator.dispatch(
            "T-MAIN",
            request_id=main_request,
            specialist_id="S-ALGO",
            actor_id="demo-agent",
        )
        main_assignment = services.workforce.assign(
            services.orchestrator.get("T-MAIN"), "S-ALGO"
        )
        main_result = DeterministicSpecialistWorker().execute(main_assignment)
        print("T-MAIN result:", main_result.summary)
        services.orchestrator.submit_result("T-MAIN", actor_id="demo-agent")

        _step(4, "Coding-agent and compute adapters select dry-run targets")
        coding_result = DryRunCodingAgentAdapter().plan(
            CodingWorkAssignment(
                task_id="T-MAIN",
                repository=RepositoryReference(
                    full_name="bc-austine/DVB-AROS",
                    branch="feat/phases-2-8-mvp-integration",
                    base_branch="feat/phase-1-operations-foundation",
                ),
                instruction="Review the local MVP slice",
                allowed_paths=("src/dvbaros/", "tests/"),
                max_files=5,
            )
        )
        print(
            "Coding adapter: dry_run=",
            coding_result.dry_run,
            "side_effects=",
            coding_result.side_effects,
        )
        snapshot, job = services.compute.dry_run(
            WorkloadRequest(
                task_id="T-MAIN",
                environment_id="env-local",
                python_version=python_version,
            )
        )
        print(
            "Compute adapter: compatible=",
            snapshot.compatible,
            "job_status=",
            job.status.value,
        )
        _record_dry_run_evidence(
            services,
            "T-MAIN",
            "coding_dry_run",
            repr([operation.kind for operation in coding_result.operations]),
        )
        _record_dry_run_evidence(
            services, "T-MAIN", "compute_dry_run", snapshot.model_dump_json()
        )

        _step(5, "Quality gate runs local tests and records evidence")
        evidence = services.gate.run(
            "T-MAIN",
            command=(sys.executable, "-m", "pytest", "-q", "tests/unit/test_models.py"),
            cwd=repo_root,
        )
        print("Quality gate:", evidence.status.value, "exit_code=", evidence.exit_code)

        _step(6, "Checkpoint persists and a simulated interruption resumes")
        checkpoint, handover = services.continuity.save(
            task_id="T-MAIN",
            job_id=job.id,
            code_commit="mvp-demo-local",
            location=f"checkpoint://T-MAIN/{checkpoint_count(services)}",
            summary=main_result.summary,
            from_specialist_id="S-ALGO",
            to_specialist_id="S-VERIFY",
        )
        print("Checkpoint:", checkpoint.id, "handover:", handover.id)
        database.close()

        reopened = Database(database_path)
        reopened.initialize()
        resumed_services = _build_services(reopened)
        restored = resumed_services.continuity.resume(
            "T-MAIN", expected_code_commit="mvp-demo-local", actor_id="demo-agent"
        )
        print("Restored checkpoint:", restored.id, restored.status.value)
        resumed_services.orchestrator.accept(
            "T-MAIN", request_id=main_request, actor_id="demo-agent"
        )
        print("T-MAIN status:", resumed_services.orchestrator.get("T-MAIN").status.value)

        _step(7, "CLI dashboard displays current state")
        print(render_status(reopened, task_id="T-MAIN"))

        _step(8, "Audit history records transitions and rejected attempts")
        transitions = resumed_services.audit_events.list(
            event_type=AuditEventType.TASK_TRANSITIONED, limit=5
        )
        rejected = resumed_services.audit_events.list(
            event_type=AuditEventType.GATED_ACTION_DENIED, limit=5
        )
        print(f"Material task transitions recorded: {len(transitions)}")
        for event in transitions:
            print(f"- {event.event_type.value}: {event.entity_id} -> {event.metadata['to_status']}")
        print(f"Rejected unauthorised attempts recorded: {len(rejected)}")
        for event in rejected:
            print(
                f"- {event.event_type.value}: {event.entity_id} "
                f"actor_type={event.actor_type.value}"
            )

        reopened.close()
    return 0


def checkpoint_count(services: SimpleNamespace) -> int:
    return len(services.checkpoints.list_for_task("T-MAIN"))


if __name__ == "__main__":
    raise SystemExit(run())
