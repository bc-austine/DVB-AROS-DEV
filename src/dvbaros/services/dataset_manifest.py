"""Offline dataset manifest canonicalisation and durable registration.

Canonicalisation follows RFC 8785 ordering and JSON string rules for the supported
manifest value profile. Integers must be IEEE-754 safe integers; finite floats are
serialised with ECMAScript-compatible notation thresholds. The self-referential
manifest_digest field is omitted from the digest input.
"""
from __future__ import annotations
import hashlib
import json
import math
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any,Callable
from dvbaros.domain.enums import AuditActorType,AuditEventType,DatasetIntegrityStatus
from dvbaros.domain.dataset_manifest import DatasetManifest,_reject_secret_like_values
from dvbaros.domain.models import _reject_secret_like_json_keys
from dvbaros.services.dataset_registry import DatasetManifestRegistry
from dvbaros.domain.research_project import DatasetRecord,DatasetVersion,ProjectDatasetLink,QuestionDatasetLink
from dvbaros.persistence.database import Database
from dvbaros.persistence.research_asset_repositories import DatasetRecordRepository,DatasetVersionRepository,ProjectDatasetLinkRepository,QuestionDatasetLinkRepository,ResearchQuestionRepository
from dvbaros.persistence.research_project_repository import ResearchProjectRepository
from dvbaros.services.audit_service import AuditService

_MAX_SAFE_INTEGER=2**53-1

def _json_string(value:str)->str:
    value.encode("utf-8")
    return json.dumps(value,ensure_ascii=False,separators=(",",":"),allow_nan=False)

def _canonical_number(value:int|float)->str:
    if isinstance(value,bool):raise TypeError("boolean is not a numeric manifest value")
    if isinstance(value,int):
        if abs(value)>_MAX_SAFE_INTEGER:raise ValueError("manifest integers must be IEEE-754 safe integers")
        return str(value)
    if not math.isfinite(value):raise ValueError("manifest numbers must be finite")
    if value==0:return "0"
    raw=repr(value).lower()
    absolute=abs(value)
    if 1e-6<=absolute<1e21:
        fixed=format(Decimal(raw),"f")
        if "." in fixed:fixed=fixed.rstrip("0").rstrip(".")
        return fixed
    if "e" not in raw:
        mantissa=raw
        exponent=0
    else:
        mantissa,exponent_text=raw.split("e",1)
        exponent=int(exponent_text)
    mantissa=mantissa.rstrip("0").rstrip(".") if "." in mantissa else mantissa
    sign="+" if exponent>=0 else "-"
    return f"{mantissa}e{sign}{abs(exponent)}"

def _canonical_value(value:Any)->str:
    if value is None:return "null"
    if value is True:return "true"
    if value is False:return "false"
    if isinstance(value,str):return _json_string(value)
    if isinstance(value,(int,float)):return _canonical_number(value)
    if isinstance(value,list):return "["+",".join(_canonical_value(item) for item in value)+"]"
    if isinstance(value,dict):
        if not all(isinstance(key,str) for key in value):raise TypeError("manifest object keys must be strings")
        ordered=sorted(value,key=lambda key:key.encode("utf-16-be"))
        return "{"+",".join(_json_string(key)+":"+_canonical_value(value[key]) for key in ordered)+"}"
    raise TypeError("manifest contains a value outside the JSON data model")

def canonical_manifest_json(manifest:dict[str,Any])->str:
    if not isinstance(manifest,dict):raise TypeError("manifest must be a JSON object")
    payload={key:value for key,value in manifest.items() if key!="manifest_digest"}
    _reject_secret_like_json_keys(payload)
    _reject_secret_like_values(payload)
    return _canonical_value(payload)

def canonical_manifest_digest(manifest:dict[str,Any])->str:
    canonical=canonical_manifest_json(manifest).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()

class DatasetRegistryService:
    """Persist immutable dataset versions through transaction-scoped capabilities."""

    def __init__(
        self,
        database: Database,
        records: DatasetRecordRepository,
        versions: DatasetVersionRepository,
        *,
        projects: ResearchProjectRepository | None = None,
        questions: ResearchQuestionRepository | None = None,
        project_links: ProjectDatasetLinkRepository | None = None,
        question_links: QuestionDatasetLinkRepository | None = None,
        audit: AuditService | None = None,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        from dvbaros.domain.models import utc_now
        from dvbaros.persistence.repositories import AuditEventRepository
        from dvbaros.persistence.dataset_transaction_composition import (
            SQLiteDatasetDomainUnitOfWork,
        )

        self._database = database
        self._records = records
        self._versions = versions
        self._projects = projects
        self._questions = questions
        self._project_links = project_links
        self._question_links = question_links
        self._audit = audit
        self._id_factory = id_factory or (lambda: str(uuid.uuid4()))
        self._clock = clock or utc_now
        self._transactions = SQLiteDatasetDomainUnitOfWork(
            database,
            dataset_records=records,
            dataset_versions=versions,
            project_dataset_links=project_links or ProjectDatasetLinkRepository(database),
            question_dataset_links=question_links or QuestionDatasetLinkRepository(database),
            audit_events=AuditEventRepository(database),
            projects=projects,
            questions=questions,
        )

    def _append_audit(
        self, tx, *, event_type: AuditEventType, actor_id: str,
        entity_type: str, entity_id: str, metadata: dict[str, Any],
    ) -> None:
        from dvbaros.domain.models import AuditEvent
        tx.audit_events.append(AuditEvent(
            id=self._id_factory(),
            occurred_at=self._clock(),
            event_type=event_type,
            actor_id=actor_id,
            actor_type=AuditActorType.UNKNOWN,
            entity_type=entity_type,
            entity_id=entity_id,
            metadata=metadata,
        ))

    def create_dataset(self, record: DatasetRecord) -> DatasetRecord:
        with self._transactions.transaction() as tx:
            tx.dataset_records.add(record)
            self._append_audit(
                tx, event_type=AuditEventType.DATASET_RECORD_CREATED,
                actor_id=record.created_by, entity_type="dataset_record",
                entity_id=record.id, metadata={"domain": record.domain},
            )
        return record

    def _build_version(
        self, *, dataset_id: str, version: str, manifest: DatasetManifest,
        manifest_schema_version: int, actor_id: str,
        source_reference: str | None = None, licence: str | None = None,
        retrieved_at: datetime | None = None,
    ) -> DatasetVersion:
        if not isinstance(manifest, DatasetManifest):
            raise TypeError("manifest must be a validated DatasetManifest")
        manifest = DatasetManifest.model_validate(manifest.model_dump(mode="python"))
        if manifest.dataset_id != dataset_id or manifest.version != version:
            raise ValueError("manifest dataset identity and version must match registration arguments")
        if manifest.schema_version != manifest_schema_version:
            raise ValueError("manifest schema_version does not match registration contract")
        canonical = canonical_manifest_json(manifest.model_dump(mode="json"))
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return DatasetVersion(
            id=self._id_factory(), dataset_id=dataset_id, version=version,
            manifest_schema_version=manifest_schema_version,
            manifest_digest=digest, manifest_json=canonical,
            source_reference=source_reference, licence=licence,
            retrieved_at=retrieved_at,
            integrity_status=DatasetIntegrityStatus.REGISTERED,
            created_at=self._clock(), created_by=actor_id,
        )

    def _register_version_in_transaction(self, tx, record: DatasetVersion) -> DatasetVersion:
        tx.dataset_records.get_or_raise(record.dataset_id)
        tx.dataset_versions.add(record)
        self._append_audit(
            tx, event_type=AuditEventType.DATASET_VERSION_REGISTERED,
            actor_id=record.created_by, entity_type="dataset_version",
            entity_id=record.id,
            metadata={
                "dataset_id": record.dataset_id, "version": record.version,
                "manifest_digest": record.manifest_digest,
                "canonicalization": "RFC8785",
            },
        )
        return record

    def register_version(
        self, *, dataset_id: str, version: str, manifest: DatasetManifest,
        manifest_schema_version: int, actor_id: str,
        source_reference: str | None = None, licence: str | None = None,
        retrieved_at: datetime | None = None,
    ) -> DatasetVersion:
        record = self._build_version(
            dataset_id=dataset_id, version=version, manifest=manifest,
            manifest_schema_version=manifest_schema_version, actor_id=actor_id,
            source_reference=source_reference, licence=licence,
            retrieved_at=retrieved_at,
        )
        with self._transactions.transaction() as tx:
            return self._register_version_in_transaction(tx, record)

    def verify_manifest(self, dataset_version_id: str, manifest: dict[str, Any]) -> dict[str, str | bool]:
        version = self._versions.get_or_raise(dataset_version_id)
        observed = canonical_manifest_digest(manifest)
        return {
            "dataset_version_id": version.id,
            "expected_digest": version.manifest_digest,
            "observed_digest": observed,
            "matches": observed == version.manifest_digest,
            "integrity_status": (
                DatasetIntegrityStatus.INTEGRITY_VERIFIED.value
                if observed == version.manifest_digest else "integrity_mismatch"
            ),
        }

    def link_to_project(
        self, *, project_id: str, dataset_version_id: str, purpose: str,
        actor_id: str, provenance: dict | None = None,
    ) -> ProjectDatasetLink:
        if self._projects is None or self._project_links is None:
            raise RuntimeError("project dataset association repositories are not configured")
        link = ProjectDatasetLink(
            id=self._id_factory(), project_id=project_id,
            dataset_version_id=dataset_version_id, purpose=purpose,
            created_at=self._clock(), created_by=actor_id,
            provenance=provenance or {},
        )
        with self._transactions.transaction() as tx:
            if tx.projects is None:
                raise RuntimeError("project repository is not bound to the dataset transaction")
            tx.projects.get_or_raise(project_id)
            tx.dataset_versions.get_or_raise(dataset_version_id)
            tx.project_dataset_links.add(link)
            self._append_audit(
                tx, event_type=AuditEventType.PROJECT_DATASET_LINKED,
                actor_id=actor_id, entity_type="research_project",
                entity_id=project_id,
                metadata={"dataset_version_id": dataset_version_id, "purpose": purpose},
            )
        return link

    def link_to_question(
        self, *, question_id: str, dataset_version_id: str, purpose: str,
        actor_id: str, provenance: dict | None = None,
    ) -> QuestionDatasetLink:
        if self._questions is None or self._question_links is None:
            raise RuntimeError("question dataset association repositories are not configured")
        link = QuestionDatasetLink(
            id=self._id_factory(), question_id=question_id,
            dataset_version_id=dataset_version_id, purpose=purpose,
            created_at=self._clock(), created_by=actor_id,
            provenance=provenance or {},
        )
        with self._transactions.transaction() as tx:
            if tx.questions is None:
                raise RuntimeError("question repository is not bound to the dataset transaction")
            tx.questions.get_or_raise(question_id)
            tx.dataset_versions.get_or_raise(dataset_version_id)
            tx.question_dataset_links.add(link)
            self._append_audit(
                tx, event_type=AuditEventType.QUESTION_DATASET_LINKED,
                actor_id=actor_id, entity_type="research_question",
                entity_id=question_id,
                metadata={"dataset_version_id": dataset_version_id, "purpose": purpose},
            )
        return link

    def register_manifest(
        self, *, record: DatasetRecord, manifest: DatasetManifest, actor_id: str,
    ) -> DatasetVersion:
        """Atomically register the dataset record, immutable version and audit events."""
        if record.id != manifest.dataset_id:
            raise ValueError("dataset record id must match the manifest dataset id")
        existing = self._records.get(record.id)
        if existing is not None and (
            existing.title != record.title or existing.domain != record.domain
        ):
            raise ValueError("registered dataset identity does not match the manifest record")
        version = self._build_version(
            dataset_id=record.id, version=manifest.version, manifest=manifest,
            manifest_schema_version=manifest.schema_version, actor_id=actor_id,
            source_reference=manifest.source_provider, licence=manifest.licence,
            retrieved_at=manifest.retrieval_timestamp,
        )
        with self._transactions.transaction() as tx:
            if tx.dataset_records.get(record.id) is None:
                tx.dataset_records.add(record)
                self._append_audit(
                    tx, event_type=AuditEventType.DATASET_RECORD_CREATED,
                    actor_id=record.created_by, entity_type="dataset_record",
                    entity_id=record.id, metadata={"domain": record.domain},
                )
            self._register_version_in_transaction(tx, version)
        return version

    def verify_local_manifest(
        self, *, dataset_version_id: str, manifest: DatasetManifest,
        root: str, actor_id: str,
    ):
        version = self._versions.get_or_raise(dataset_version_id)
        if version.dataset_id != manifest.dataset_id or version.version != manifest.version:
            raise ValueError("manifest identity does not match the registered dataset version")
        observed = canonical_manifest_digest(manifest.model_dump(mode="json"))
        if observed != version.manifest_digest:
            raise ValueError("manifest digest does not match the registered immutable version")
        registry = DatasetManifestRegistry()
        registry.register(manifest)
        report = registry.verify(manifest.dataset_id, root=root)
        with self._transactions.transaction() as tx:
            self._append_audit(
                tx, event_type=AuditEventType.DATASET_INTEGRITY_CHECKED,
                actor_id=actor_id, entity_type="dataset_version",
                entity_id=dataset_version_id,
                metadata={
                    "integrity_ok": report.ok, "checked_files": report.checked_files,
                    "issue_codes": [issue.code for issue in report.issues],
                    "manifest_digest": version.manifest_digest,
                },
            )
        return report
