"""Deterministic end-to-end scenario covering the eight required MVP steps."""

from __future__ import annotations

import hashlib
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

from tests.conftest import approve_for_test
from dvbaros.dashboard.status import render_status
from dvbaros.domain.enums import (
    AcceleratorType,
    AuditEventType,
    EnvironmentKind,
    EnvironmentStatus,
    EvidenceStatus,
    GatedActionType,
    SpecialistRole,
    SpecialistStatus,
    TaskPriority,
    TaskStatus,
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
from dvbaros.services.approval_service import ApprovalService
from dvbaros.services.audit_service import AuditService
from dvbaros.services.checkpoint import CheckpointService
from dvbaros.services.coding_agent import (
    CodingWorkAssignment,
    DryRunCodingAgentAdapter,
    RepositoryReference,
)
from dvbaros.services.compute_manager import WorkloadRequest
from dvbaros.services.orchestrator import ApprovalRequiredError, TaskOrchestrator
from dvbaros.services.quality_gate import QualityCommandProfile
from dvbaros.services.workers import DeterministicSpecialistWorker

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)


def _register_specialist(harness: SimpleNamespace, specialist_id: str, role: str) -> None:
    harness.workforce.register(
        Specialist(
            id=specialist_id,
            role=role,
            display_name=specialist_id,
            instructions="bounded local work",
            status=SpecialistStatus.ACTIVE,
        )
    )


def test_integrated_local_mvp(mvp_harness: SimpleNamespace) -> None:
    _register_specialist(
        mvp_harness, "S-VERIFY", SpecialistRole.VERIFICATION_ENGINEER
    )
    _register_specialist(mvp_harness, "S-ALGO", SpecialistRole.ALGORITHM_RESEARCHER)
    mvp_harness.environments.register(
        OperationalEnvironment(
            id="env-local",
            name="Local CPython",
            kind=EnvironmentKind.LOCAL,
            status=EnvironmentStatus.AVAILABLE,
            capability_profile=CapabilityProfile(
                id="cap-local",
                python_version=f"{sys.version_info.major}.{sys.version_info.minor}",
                accelerator=AcceleratorType.NONE,
                memory_mb=4096,
            ),
        )
    )

    # Step 8 (part 1): an unauthorised attempt fails closed and is audited.
    pending = mvp_harness.approvals.create_request(
        action_type=GatedActionType.OPERATIONAL_TASK_EXECUTION,
        action_reference="T-UNAUTHORISED",
        requested_by="test-agent",
        reason="no decision",
    )
    try:
        mvp_harness.orchestrator.enqueue(
            task_id="T-UNAUTHORISED",
            title="Unauthorised",
            description="must fail closed",
            request_id=pending.id,
            actor_id="test-agent",
        )
    except ApprovalRequiredError:
        pass
    else:
        raise AssertionError("unauthorised task was accepted")
    assert mvp_harness.audit_events.list(
        event_type=AuditEventType.GATED_ACTION_DENIED
    )

    # Step 1: recorded decisions only; nothing inferred from task text.
    prereq_request = approve_for_test(mvp_harness, "T-PREREQ")
    main_request = approve_for_test(mvp_harness, "T-MAIN")
    mvp_harness.orchestrator.enqueue(
        task_id="T-PREREQ",
        title="Prepare baseline",
        description="prerequisite",
        request_id=prereq_request,
        actor_id="test-agent",
        priority=TaskPriority.NORMAL,
    )
    mvp_harness.orchestrator.enqueue(
        task_id="T-MAIN",
        title="Integrated task",
        description="vertical slice",
        request_id=main_request,
        actor_id="test-agent",
        priority=TaskPriority.HIGH,
        acceptance_criteria=["evidence", "resume"],
    )
    assert mvp_harness.approvals.is_authorized(
        request_id=main_request,
        action_type=GatedActionType.OPERATIONAL_TASK_EXECUTION,
        action_reference="T-MAIN",
    )
    assert not mvp_harness.approvals.is_authorized(
        request_id=pending.id,
        action_type=GatedActionType.OPERATIONAL_TASK_EXECUTION,
        action_reference="T-UNAUTHORISED",
    )

    # Step 2: dependencies and dispatch.
    mvp_harness.dependencies.add("T-MAIN", "T-PREREQ")
    assert [task.id for task in mvp_harness.queue.candidates()] == ["T-PREREQ"]
    mvp_harness.orchestrator.dispatch(
        "T-PREREQ",
        request_id=prereq_request,
        specialist_id="S-VERIFY",
        actor_id="test-agent",
    )

    # Step 3: bounded worker result and handover artefact.
    assignment = mvp_harness.workforce.assign(
        mvp_harness.orchestrator.get("T-PREREQ"), "S-VERIFY"
    )
    result = DeterministicSpecialistWorker().execute(assignment)
    assert result.artefacts == ("handover://T-PREREQ",)
    mvp_harness.orchestrator.submit_result("T-PREREQ", actor_id="test-agent")
    mvp_harness.gate.run("T-PREREQ", profile=QualityCommandProfile.PIP_CHECK)
    mvp_harness.orchestrator.accept(
        "T-PREREQ", request_id=prereq_request, actor_id="test-agent"
    )
    assert mvp_harness.orchestrator.get("T-PREREQ").status is TaskStatus.COMPLETED

    mvp_harness.orchestrator.dispatch(
        "T-MAIN",
        request_id=main_request,
        specialist_id="S-ALGO",
        actor_id="test-agent",
    )
    main_assignment = mvp_harness.workforce.assign(
        mvp_harness.orchestrator.get("T-MAIN"), "S-ALGO"
    )
    main_result = DeterministicSpecialistWorker().execute(main_assignment)
    mvp_harness.orchestrator.submit_result("T-MAIN", actor_id="test-agent")

    # Step 4: coding and compute adapters stay dry-run.
    coding_result = DryRunCodingAgentAdapter().plan(
        CodingWorkAssignment(
            task_id="T-MAIN",
            repository=RepositoryReference(
                full_name="bc-austine/DVB-AROS",
                branch="feat/phases-2-8-mvp-integration",
                base_branch="feat/phase-1-operations-foundation",
            ),
            instruction="review local slice",
            allowed_paths=("src/dvbaros/",),
            max_files=3,
        )
    )
    assert coding_result.dry_run and coding_result.side_effects == ()
    snapshot, job = mvp_harness.compute.dry_run(
        WorkloadRequest(
            task_id="T-MAIN",
            environment_id="env-local",
            python_version=f"{sys.version_info.major}.{sys.version_info.minor}",
        )
    )
    assert snapshot.compatible and job.metadata["dry_run"] is True
    for evidence_type, detail in (
        ("coding_dry_run", repr(coding_result.operations)),
        ("compute_dry_run", snapshot.model_dump_json()),
    ):
        mvp_harness.evidence.add(
            EvidenceRecord(
                id=f"E-{evidence_type}",
                task_id="T-MAIN",
                evidence_type=evidence_type,
                status=EvidenceStatus.PASSED,
                command=f"dry-run:{evidence_type}",
                exit_code=0,
                output_digest=hashlib.sha256(detail.encode("utf-8")).hexdigest(),
                captured_at=NOW,
                metadata={"dry_run": True},
            )
        )

    # Step 5: quality gate evidence.
    evidence = mvp_harness.gate.run("T-MAIN", profile=QualityCommandProfile.PIP_CHECK)
    assert evidence.status is EvidenceStatus.PASSED

    # Step 6: checkpoint persists and a fresh service resumes from it.
    checkpoint, handover = mvp_harness.continuity.save(
        task_id="T-MAIN",
        job_id=job.id,
        code_commit="mvp-test-local",
        location="checkpoint://T-MAIN/1",
        summary=main_result.summary,
        from_specialist_id="S-ALGO",
        to_specialist_id="S-VERIFY",
    )
    resumed_services = CheckpointService(
        CheckpointRepository(mvp_harness.database),
        HandoverPackageRepository(mvp_harness.database),
        AuditService(mvp_harness.database, clock=lambda: NOW),
        clock=lambda: NOW,
    )
    restored = resumed_services.resume(
        "T-MAIN", expected_code_commit="mvp-test-local", actor_id="test-agent"
    )
    assert restored.id == checkpoint.id
    assert checkpoint.status.value == "created"

    # Acceptance still needs the recorded approval and passing evidence.
    fresh_orchestrator = TaskOrchestrator(
        mvp_harness.database,
        mvp_harness.tasks,
        mvp_harness.dependencies,
        ApprovalService(
            mvp_harness.database,
            audit=AuditService(mvp_harness.database, clock=lambda: NOW),
            authority_verifier=mvp_harness.approvals._authority_verifier,
            clock=lambda: NOW,
        ),
        AuditService(mvp_harness.database, clock=lambda: NOW),
        mvp_harness.evidence,
        clock=lambda: NOW,
    )
    completed = fresh_orchestrator.accept(
        "T-MAIN", request_id=main_request, actor_id="test-agent"
    )
    assert completed.status is TaskStatus.COMPLETED

    # Step 7: dashboard shows task, approvals, blockers and evidence.
    status = render_status(mvp_harness.database, task_id="T-MAIN")
    assert "T-MAIN: completed" in status
    assert "operational_task_execution" in status
    assert "quality_gate -> passed" in status
    assert "blockers=none" in status
    assert "mvp-test-local" in status

    # Step 8: audit history includes transitions and rejected attempts.
    transitions = mvp_harness.audit_events.list(
        event_type=AuditEventType.TASK_TRANSITIONED
    )
    denied = mvp_harness.audit_events.list(
        event_type=AuditEventType.GATED_ACTION_DENIED
    )
    assert len(transitions) >= 6
    assert len(denied) == 1
    assert handover.task_id == "T-MAIN"
