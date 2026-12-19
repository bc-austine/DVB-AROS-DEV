"""Fail-closed local quality gate using centrally defined command profiles."""

from __future__ import annotations

import hashlib
import os
import signal
import subprocess
import sys
import uuid
from collections.abc import Callable, Mapping
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from dvbaros.domain.enums import AuditActorType, AuditEventType, EvidenceStatus
from dvbaros.domain.models import EvidenceRecord, utc_now
from dvbaros.persistence.evidence_repository import EvidenceRepository
from dvbaros.persistence.repositories import TaskRepository
from dvbaros.redaction import redact_sensitive_text
from dvbaros.services.audit_service import AuditService


class QualityCommandProfile(StrEnum):
    """Closed set of commands that the local MVP quality gate may execute."""

    PYTEST = "pytest"
    COMPILEALL = "compileall"
    PIP_CHECK = "pip_check"
    MVP_DEMO = "mvp_demo"


class QualityGate(Protocol):
    """Replaceable quality-gate contract."""

    def run(
        self,
        task_id: str,
        *,
        profile: QualityCommandProfile,
        cwd: Path | None = None,
    ) -> EvidenceRecord: ...


class LocalCommandQualityGate:
    """Execute fixed command profiles inside configured trusted roots.

    Callers cannot supply an executable, arguments, shell fragment or evidence
    type. Output is held in memory only long enough to compute a digest; it is
    never persisted. Each run is tied to an existing task and audited.
    """

    _REPOSITORY_ROOT = next(
        (
            parent
            for parent in Path(__file__).resolve().parents
            if (parent / "pyproject.toml").is_file()
            and (parent / "src" / "dvbaros").is_dir()
        ),
        None,
    )

    def __init__(
        self,
        evidence: EvidenceRepository,
        audit: AuditService,
        tasks: TaskRepository,
        *,
        trusted_roots: tuple[Path, ...] | None = None,
        timeout_seconds: int = 300,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if timeout_seconds < 1:
            raise ValueError("timeout_seconds must be positive")
        if trusted_roots is not None:
            roots = trusted_roots
        elif self._REPOSITORY_ROOT is not None:
            roots = (self._REPOSITORY_ROOT,)
        else:
            roots = ()
        if not roots:
            raise ValueError(
                "trusted_roots must be configured when the repository root cannot be discovered"
            )
        self._trusted_roots = tuple(Path(root).resolve(strict=True) for root in roots)
        if any(not root.is_dir() for root in self._trusted_roots):
            raise ValueError("trusted roots must be existing directories")
        self._evidence = evidence
        self._audit = audit
        self._tasks = tasks
        self._timeout_seconds = timeout_seconds
        self._id_factory = id_factory or (lambda: str(uuid.uuid4()))
        self._clock = clock or utc_now

    @staticmethod
    def _digest(output: bytes) -> str:
        return hashlib.sha256(output).hexdigest()

    def _working_directory(self, cwd: Path | None) -> Path:
        candidate = (cwd if cwd is not None else self._trusted_roots[0]).resolve(
            strict=True
        )
        if not candidate.is_dir():
            raise ValueError("quality-gate working directory must be a directory")
        if candidate not in self._trusted_roots:
            raise ValueError("quality-gate working directory must be an approved trusted root")
        return candidate

    @staticmethod
    def _command(profile: QualityCommandProfile) -> tuple[str, ...]:
        """Return immutable argument vectors; never accept caller-supplied args."""
        commands: Mapping[QualityCommandProfile, tuple[str, ...]] = {
            QualityCommandProfile.PYTEST: (sys.executable, "-m", "pytest", "-q"),
            QualityCommandProfile.COMPILEALL: (
                sys.executable, "-m", "compileall", "-q", "src", "tests"
            ),
            QualityCommandProfile.PIP_CHECK: (sys.executable, "-m", "pip", "check"),
            QualityCommandProfile.MVP_DEMO: (sys.executable, "scripts/run_mvp_demo.py"),
        }
        try:
            return commands[profile]
        except (KeyError, TypeError) as exc:
            raise ValueError("unsupported quality-gate command profile") from exc

    def _execute(self, command: tuple[str, ...], cwd: Path) -> tuple[int, bytes]:
        process = subprocess.Popen(
            command,
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            shell=False,
            close_fds=True,
            start_new_session=(os.name == "posix"),
        )
        try:
            output, _ = process.communicate(timeout=self._timeout_seconds)
            return int(process.returncode), output or b""
        except subprocess.TimeoutExpired:
            if os.name == "posix":
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                process.kill()
            output, _ = process.communicate()
            raise subprocess.TimeoutExpired(command, self._timeout_seconds, output=output)

    def run(
        self,
        task_id: str,
        *,
        profile: QualityCommandProfile,
        cwd: Path | None = None,
    ) -> EvidenceRecord:
        if self._tasks.get(task_id) is None:
            raise ValueError("quality-gate task does not exist")
        if not isinstance(profile, QualityCommandProfile):
            raise ValueError("profile must be a QualityCommandProfile")
        working_directory = self._working_directory(cwd)
        command = self._command(profile)
        display_command = redact_sensitive_text(" ".join(command))
        exit_code = -1
        output = b""
        status = EvidenceStatus.ERROR
        try:
            exit_code, output = self._execute(command, working_directory)
            status = EvidenceStatus.PASSED if exit_code == 0 else EvidenceStatus.FAILED
        except subprocess.TimeoutExpired as exc:
            exit_code = -2
            output = exc.output if isinstance(exc.output, bytes) else b"timeout"
        except OSError as exc:
            output = f"os_error:{type(exc).__name__}".encode("utf-8")

        record = EvidenceRecord(
            id=self._id_factory(),
            task_id=task_id,
            evidence_type="quality_gate",
            status=status,
            command=display_command,
            exit_code=exit_code,
            output_digest=self._digest(output),
            artefact_reference=None,
            captured_at=self._clock(),
            metadata={"profile": profile.value, "timeout_seconds": self._timeout_seconds},
        )
        self._evidence.add(record)
        self._audit.record(
            event_type=AuditEventType.EVIDENCE_RECORDED,
            actor_id="local_quality_gate",
            actor_type=AuditActorType.SYSTEM,
            entity_type="task",
            entity_id=task_id,
            metadata={
                "evidence_id": record.id,
                "evidence_type": record.evidence_type,
                "profile": profile.value,
                "status": record.status.value,
                "exit_code": record.exit_code,
            },
        )
        return record
