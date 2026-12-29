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
    """Persist immutable dataset versions; never downloads or mutates source data."""
    def __init__(self,database:Database,records:DatasetRecordRepository,versions:DatasetVersionRepository,*,projects:ResearchProjectRepository|None=None,questions:ResearchQuestionRepository|None=None,project_links:ProjectDatasetLinkRepository|None=None,question_links:QuestionDatasetLinkRepository|None=None,audit:AuditService|None=None,id_factory:Callable[[],str]|None=None,clock:Callable[[],datetime]|None=None)->None:
        from dvbaros.domain.models import utc_now
        self._database=database;self._records=records;self._versions=versions
        self._projects=projects;self._questions=questions;self._project_links=project_links;self._question_links=question_links;self._audit=audit
        self._id_factory=id_factory or (lambda:str(uuid.uuid4()));self._clock=clock or utc_now
    def create_dataset(self,record:DatasetRecord)->DatasetRecord:
        with self._database.transaction() as connection:
            self._records.add(record,connection=connection)
            if self._audit:
                self._audit.record(event_type=AuditEventType.DATASET_RECORD_CREATED,actor_id=record.created_by,actor_type=AuditActorType.UNKNOWN,entity_type="dataset_record",entity_id=record.id,metadata={"domain":record.domain},connection=connection)
        return record
    def register_version(self,*,dataset_id:str,version:str,manifest:DatasetManifest,manifest_schema_version:int,actor_id:str,source_reference:str|None=None,licence:str|None=None,retrieved_at:datetime|None=None)->DatasetVersion:
        """Register only a complete, validated DatasetManifest at the persistence boundary."""
        if not isinstance(manifest,DatasetManifest):
            raise TypeError("manifest must be a validated DatasetManifest")
        manifest=DatasetManifest.model_validate(manifest.model_dump(mode="python"))
        if manifest.dataset_id!=dataset_id or manifest.version!=version:
            raise ValueError("manifest dataset identity and version must match registration arguments")
        if manifest.schema_version!=manifest_schema_version:
            raise ValueError("manifest schema_version does not match registration contract")
        manifest_data=manifest.model_dump(mode="json")
        canonical=canonical_manifest_json(manifest_data)
        digest=hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        record=DatasetVersion(id=self._id_factory(),dataset_id=dataset_id,version=version,manifest_schema_version=manifest_schema_version,manifest_digest=digest,manifest_json=canonical,source_reference=source_reference,licence=licence,retrieved_at=retrieved_at,integrity_status=DatasetIntegrityStatus.REGISTERED,created_at=self._clock(),created_by=actor_id)
        with self._database.transaction() as connection:
            self._records.get_or_raise(dataset_id,connection=connection)
            self._versions.add(record,connection=connection)
            if self._audit:
                self._audit.record(event_type=AuditEventType.DATASET_VERSION_REGISTERED,actor_id=actor_id,actor_type=AuditActorType.UNKNOWN,entity_type="dataset_version",entity_id=record.id,metadata={"dataset_id":dataset_id,"version":version,"manifest_digest":digest,"canonicalization":"RFC8785"},connection=connection)
        return record
    def verify_manifest(self,dataset_version_id:str,manifest:dict[str,Any])->dict[str,str|bool]:
        version=self._versions.get_or_raise(dataset_version_id)
        observed=canonical_manifest_digest(manifest)
        return {"dataset_version_id":version.id,"expected_digest":version.manifest_digest,"observed_digest":observed,"matches":observed==version.manifest_digest,"integrity_status":DatasetIntegrityStatus.INTEGRITY_VERIFIED.value if observed==version.manifest_digest else "integrity_mismatch"}

    def link_to_project(self,*,project_id:str,dataset_version_id:str,purpose:str,actor_id:str,provenance:dict|None=None)->ProjectDatasetLink:
        if not all((self._projects,self._project_links)):raise RuntimeError("project dataset association repositories are not configured")
        self._projects.get_or_raise(project_id);self._versions.get_or_raise(dataset_version_id)
        link=ProjectDatasetLink(id=self._id_factory(),project_id=project_id,dataset_version_id=dataset_version_id,purpose=purpose,created_at=self._clock(),created_by=actor_id,provenance=provenance or {})
        with self._database.transaction() as connection:
            self._project_links.add(link,connection=connection)
            if self._audit:self._audit.record(event_type=AuditEventType.PROJECT_DATASET_LINKED,actor_id=actor_id,actor_type=AuditActorType.UNKNOWN,entity_type="research_project",entity_id=project_id,metadata={"dataset_version_id":dataset_version_id,"purpose":purpose},connection=connection)
        return link
    def link_to_question(self,*,question_id:str,dataset_version_id:str,purpose:str,actor_id:str,provenance:dict|None=None)->QuestionDatasetLink:
        if not all((self._questions,self._question_links)):raise RuntimeError("question dataset association repositories are not configured")
        self._questions.get_or_raise(question_id);self._versions.get_or_raise(dataset_version_id)
        link=QuestionDatasetLink(id=self._id_factory(),question_id=question_id,dataset_version_id=dataset_version_id,purpose=purpose,created_at=self._clock(),created_by=actor_id,provenance=provenance or {})
        with self._database.transaction() as connection:
            self._question_links.add(link,connection=connection)
            if self._audit:self._audit.record(event_type=AuditEventType.QUESTION_DATASET_LINKED,actor_id=actor_id,actor_type=AuditActorType.UNKNOWN,entity_type="research_question",entity_id=question_id,metadata={"dataset_version_id":dataset_version_id,"purpose":purpose},connection=connection)
        return link

    def register_manifest(self,*,record:DatasetRecord,manifest:DatasetManifest,actor_id:str)->DatasetVersion:
        """Persist a validated public manifest as an immutable dataset version."""
        if record.id!=manifest.dataset_id:
            raise ValueError("dataset record id must match the manifest dataset id")
        existing=self._records.get(record.id)
        if existing is None:self.create_dataset(record)
        elif existing.title!=record.title or existing.domain!=record.domain:
            raise ValueError("registered dataset identity does not match the manifest record")
        return self.register_version(dataset_id=record.id,version=manifest.version,manifest=manifest,manifest_schema_version=manifest.schema_version,actor_id=actor_id,source_reference=manifest.source_provider,licence=manifest.licence,retrieved_at=manifest.retrieval_timestamp)
    def verify_local_manifest(self,*,dataset_version_id:str,manifest:DatasetManifest,root:str,actor_id:str):
        """Verify a local dataset tree against the persisted immutable manifest."""
        version=self._versions.get_or_raise(dataset_version_id)
        if version.dataset_id!=manifest.dataset_id or version.version!=manifest.version:
            raise ValueError("manifest identity does not match the registered dataset version")
        observed=canonical_manifest_digest(manifest.model_dump(mode="json"))
        if observed!=version.manifest_digest:
            raise ValueError("manifest digest does not match the registered immutable version")
        registry=DatasetManifestRegistry();registry.register(manifest)
        report=registry.verify(manifest.dataset_id,root=root)
        if self._audit:
            self._audit.record(event_type=AuditEventType.DATASET_INTEGRITY_CHECKED,actor_id=actor_id,actor_type=AuditActorType.UNKNOWN,entity_type="dataset_version",entity_id=dataset_version_id,metadata={"integrity_ok":report.ok,"checked_files":report.checked_files,"issue_codes":[issue.code for issue in report.issues],"manifest_digest":version.manifest_digest})
        return report
