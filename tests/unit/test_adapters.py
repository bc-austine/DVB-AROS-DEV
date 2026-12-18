"""Dry-run coding-agent, compute and quality-gate adapter behaviour."""

from __future__ import annotations

import sys

import pytest

from datetime import datetime, timezone

from dvbaros.domain.enums import (
    AcceleratorType,
    EnvironmentKind,
    EnvironmentStatus,
    EvidenceStatus,
)
from dvbaros.domain.models import CapabilityProfile, OperationalEnvironment
from dvbaros.services.coding_agent import (
    CodingAgentError,
    CodingWorkAssignment,
    DryRunCodingAgentAdapter,
    RepositoryReference,
)
from dvbaros.services.compute_manager import (
    ComputeManagerError,
    WorkloadRequest,
)
from dvbaros.services.quality_gate import LocalCommandQualityGate


def test_coding_adapter_is_read_only_and_bounded() -> None:
    adapter = DryRunCodingAgentAdapter()
    assignment = CodingWorkAssignment(
        task_id="T-1",
        repository=RepositoryReference(
            full_name="bc-austine/DVB-AROS",
            branch="feat/mvp",
            base_branch="feat/phase-1-operations-foundation",
        ),
        instruction="Add a focused test",
        allowed_paths=("tests/unit/",),
        max_files=2,
    )
    result = adapter.plan(assignment)
    assert result.dry_run is True
    assert result.side_effects == ()
    assert result.pull_request.dry_run is True
    assert result.pull_request.base_branch == "feat/phase-1-operations-foundation"
    assert len(result.operations) <= 3
    with pytest.raises(CodingAgentError):
        adapter.apply(result)


def test_compute_manager_selects_local_dry_run_without_provisioning(mvp_harness) -> None:
    environment = OperationalEnvironment(
        id="env-local",
        name="Local Python",
        kind=EnvironmentKind.LOCAL,
        status=EnvironmentStatus.AVAILABLE,
        capability_profile=CapabilityProfile(
            id="cap-local",
            python_version="3.11",
            accelerator=AcceleratorType.NONE,
            memory_mb=4096,
        ),
    )
    mvp_harness.environments.register(environment)
    request = WorkloadRequest(
        task_id="T-1",
        environment_id="env-local",
        python_version="3.11",
    )
    snapshot, job = mvp_harness.compute.dry_run(request)
    assert snapshot.compatible is True
    assert snapshot.metadata["dry_run"] is True
    assert job.metadata["dry_run"] is True
    assert job.command_reference.startswith("dry-run:")

    gpu_request = WorkloadRequest(
        task_id="T-2",
        environment_id="env-local",
        python_version="3.11",
        required_accelerator=AcceleratorType.GPU,
    )
    gpu_snapshot, gpu_job = mvp_harness.compute.dry_run(gpu_request)
    assert gpu_snapshot.compatible is False
    assert "accelerator" in (gpu_snapshot.notes or "")

    with pytest.raises(ComputeManagerError):
        mvp_harness.compute.select(
            WorkloadRequest(
                task_id="T-3",
                environment_id="env-missing",
                python_version="3.11",
            )
        )


def test_quality_gate_persists_digest_not_raw_output(
    mvp_harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = "shortSecret!"
    monkeypatch.setenv("DVB_AROS_TEST_TOKEN", secret)
    record = mvp_harness.gate.run(
        "T-1",
        command=(
            sys.executable,
            "-c",
            "import os; print(os.environ['DVB_AROS_TEST_TOKEN'])",
        ),
    )
    assert record.status is EvidenceStatus.PASSED
    assert record.exit_code == 0
    assert len(record.output_digest) == 64
    assert secret not in record.command
    assert secret not in str(record.metadata)
    assert secret not in record.output_digest


def test_quality_gate_records_timeout_as_error(mvp_harness) -> None:
    gate = LocalCommandQualityGate(
        mvp_harness.evidence,
        mvp_harness.audit,
        timeout_seconds=1,
        clock=lambda: datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc),
    )
    record = gate.run(
        "T-2", command=(sys.executable, "-c", "import time; time.sleep(2)")
    )
    assert record.status is EvidenceStatus.ERROR
    assert record.exit_code == -2
