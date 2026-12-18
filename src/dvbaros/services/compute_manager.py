"""Local compute target registry, compatibility checks and dry-run adapter."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime

from dvbaros.domain.enums import (
    AcceleratorType,
    AuditActorType,
    AuditEventType,
    ComputeJobStatus,
    EnvironmentStatus,
)
from dvbaros.domain.models import (
    ComputeJob,
    OperationalEnvironment,
    ResolvedEnvironmentSnapshot,
    utc_now,
)
from dvbaros.redaction import SafeMessageError
from dvbaros.services.audit_service import AuditService


@dataclass(frozen=True, slots=True)
class WorkloadRequest:
    task_id: str
    environment_id: str
    python_version: str
    required_accelerator: AcceleratorType = AcceleratorType.NONE
    minimum_memory_mb: int | None = None


class ComputeManagerError(SafeMessageError):
    """Base class for compute-manager failures."""


class ExecutionEnvironmentRegistry:
    """In-memory registry of declared local environments; no provisioning."""

    def __init__(self, environments: Iterable[OperationalEnvironment] = ()) -> None:
        self._environments: dict[str, OperationalEnvironment] = {
            item.id: item for item in environments
        }

    def register(self, environment: OperationalEnvironment) -> OperationalEnvironment:
        if environment.id in self._environments:
            raise ComputeManagerError(f"environment {environment.id!r} already registered")
        self._environments[environment.id] = environment
        return environment

    def get(self, environment_id: str) -> OperationalEnvironment:
        environment = self._environments.get(environment_id)
        if environment is None:
            raise ComputeManagerError(f"environment {environment_id!r} is not registered")
        return environment

    def list(self) -> list[OperationalEnvironment]:
        return [self._environments[key] for key in sorted(self._environments)]


class ComputeManager:
    """Select a compatible target and return a dry-run decision only."""

    def __init__(
        self,
        registry: ExecutionEnvironmentRegistry,
        audit: AuditService,
        *,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._registry = registry
        self._audit = audit
        self._id_factory = id_factory or (lambda: str(uuid.uuid4()))
        self._clock = clock or utc_now

    def select(self, request: WorkloadRequest) -> ResolvedEnvironmentSnapshot:
        environment = self._registry.get(request.environment_id)
        profile = environment.capability_profile
        reasons: list[str] = []
        if environment.status is not EnvironmentStatus.AVAILABLE:
            reasons.append(f"environment status is {environment.status.value}")
        if profile.python_version != request.python_version:
            reasons.append(
                f"python {request.python_version} required, "
                f"environment declares {profile.python_version}"
            )
        if request.required_accelerator in {AcceleratorType.GPU, AcceleratorType.TPU}:
            if profile.accelerator not in {AcceleratorType.GPU, AcceleratorType.TPU}:
                reasons.append("required accelerator is not declared")
        if (
            request.minimum_memory_mb is not None
            and profile.memory_mb is not None
            and profile.memory_mb < request.minimum_memory_mb
        ):
            reasons.append("declared memory is below the workload minimum")

        snapshot = ResolvedEnvironmentSnapshot(
            id=self._id_factory(),
            workload_dependency_id=f"workload:{request.task_id}",
            environment_id=environment.id,
            resolved_at=self._clock(),
            python_version=profile.python_version,
            installed_packages={},
            system_libraries=list(profile.system_libraries),
            external_binaries=[],
            compatible=not reasons,
            notes="; ".join(reasons) if reasons else None,
            metadata={"dry_run": True},
        )
        self._audit.record(
            event_type=AuditEventType.COMPUTE_TARGET_SELECTED,
            actor_id="local_compute_manager",
            actor_type=AuditActorType.SYSTEM,
            entity_type="task",
            entity_id=request.task_id,
            metadata={
                "environment_id": environment.id,
                "compatible": snapshot.compatible,
                "environment_kind": environment.kind.value,
            },
        )
        return snapshot

    def dry_run(self, request: WorkloadRequest) -> tuple[ResolvedEnvironmentSnapshot, ComputeJob]:
        """Return a compatible decision and a dry-run job; never execute work."""
        snapshot = self.select(request)
        job = ComputeJob(
            id=self._id_factory(),
            task_id=request.task_id,
            environment_id=request.environment_id,
            status=(
                ComputeJobStatus.SUCCEEDED
                if snapshot.compatible
                else ComputeJobStatus.QUEUED
            ),
            created_at=self._clock(),
            command_reference="dry-run:no-external-side-effects",
            metadata={"dry_run": True},
        )
        return snapshot, job
