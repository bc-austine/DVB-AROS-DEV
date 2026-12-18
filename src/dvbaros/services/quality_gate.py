"""Local, fail-closed quality gate with non-secret evidence capture."""

from __future__ import annotations

import hashlib
import shlex
import subprocess
import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Protocol

from dvbaros.domain.enums import AuditActorType, AuditEventType, EvidenceStatus
from dvbaros.domain.models import EvidenceRecord, utc_now
from dvbaros.persistence.evidence_repository import EvidenceRepository
from dvbaros.redaction import redact_sensitive_text
from dvbaros.services.audit_service import AuditService


class QualityGate(Protocol):
    """Replaceable gate contract. Only a local command runner is implemented."""

    def run(
        self,
        task_id: str,
        *,
        command: tuple[str, ...],
        cwd: Path | None = None,
        evidence_type: str = "quality_gate",
    ) -> EvidenceRecord: ...


class LocalCommandQualityGate:
    """Run a bounded local command and persist a digest, exit code and status.

    Raw stdout/stderr is never persisted or logged: a digest is sufficient to
    correlate evidence without risking secret leakage.
    """

    def __init__(
        self,
        evidence: EvidenceRepository,
        audit: AuditService,
        *,
        timeout_seconds: int = 300,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if timeout_seconds < 1:
            raise ValueError("timeout_seconds must be positive")
        self._evidence = evidence
        self._audit = audit
        self._timeout_seconds = timeout_seconds
        self._id_factory = id_factory or (lambda: str(uuid.uuid4()))
        self._clock = clock or utc_now

    @staticmethod
    def _digest(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def run(
        self,
        task_id: str,
        *,
        command: tuple[str, ...],
        cwd: Path | None = None,
        evidence_type: str = "quality_gate",
    ) -> EvidenceRecord:
        if not command:
            raise ValueError("command must not be empty")
        display_command = redact_sensitive_text(shlex.join(command))
        exit_code = -1
        digest_text = ""
        status = EvidenceStatus.ERROR
        try:
            completed = subprocess.run(
                command,
                cwd=str(cwd) if cwd is not None else None,
                capture_output=True,
                text=True,
                timeout=self._timeout_seconds,
                check=False,
            )
            exit_code = completed.returncode
            digest_text = f"out:{completed.stdout}\nerr:{completed.stderr}"
            status = (
                EvidenceStatus.PASSED
                if completed.returncode == 0
                else EvidenceStatus.FAILED
            )
        except subprocess.TimeoutExpired:
            exit_code = -2
            digest_text = "timeout"
        except OSError as exc:
            digest_text = f"os_error:{type(exc).__name__}"

        record = EvidenceRecord(
            id=self._id_factory(),
            task_id=task_id,
            evidence_type=evidence_type,
            status=status,
            command=display_command,
            exit_code=exit_code,
            output_digest=self._digest(digest_text),
            artefact_reference=None,
            captured_at=self._clock(),
            metadata={"timeout_seconds": self._timeout_seconds},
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
                "status": record.status.value,
                "exit_code": record.exit_code,
            },
        )
        return record
