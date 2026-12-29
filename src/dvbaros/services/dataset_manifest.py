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
from dvbaros.domain.enums import DatasetIntegrityStatus
from dvbaros.domain.research_project import DatasetRecord,DatasetVersion
from dvbaros.persistence.database import Database
from dvbaros.persistence.research_asset_repositories import DatasetRecordRepository,DatasetVersionRepository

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
    return f"{mantissa}e{sign if exponent>=0 else ''}{abs(exponent)}"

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
    return _canonical_value(payload)

def canonical_manifest_digest(manifest:dict[str,Any])->str:
    canonical=canonical_manifest_json(manifest).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()

class DatasetRegistryService:
    """Persist immutable dataset versions; never downloads or mutates source data."""
    def __init__(self,database:Database,records:DatasetRecordRepository,versions:DatasetVersionRepository,*,id_factory:Callable[[],str]|None=None,clock:Callable[[],datetime]|None=None)->None:
        from dvbaros.domain.models import utc_now
        self._database=database;self._records=records;self._versions=versions
        self._id_factory=id_factory or (lambda:str(uuid.uuid4()));self._clock=clock or utc_now
    def create_dataset(self,record:DatasetRecord)->DatasetRecord:
        return self._records.add(record)
    def register_version(self,*,dataset_id:str,version:str,manifest:dict[str,Any],manifest_schema_version:int,actor_id:str,source_reference:str|None=None,licence:str|None=None,retrieved_at:datetime|None=None)->DatasetVersion:
        if manifest.get("schema_version") not in (None,manifest_schema_version):
            raise ValueError("manifest schema_version does not match registration contract")
        canonical=canonical_manifest_json(manifest)
        digest=hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        record=DatasetVersion(id=self._id_factory(),dataset_id=dataset_id,version=version,manifest_schema_version=manifest_schema_version,manifest_digest=digest,manifest_json=canonical,source_reference=source_reference,licence=licence,retrieved_at=retrieved_at,integrity_status=DatasetIntegrityStatus.REGISTERED,created_at=self._clock(),created_by=actor_id)
        with self._database.transaction() as connection:
            self._records.get_or_raise(dataset_id,connection=connection)
            self._versions.add(record,connection=connection)
        return record
    def verify_manifest(self,dataset_version_id:str,manifest:dict[str,Any])->dict[str,str|bool]:
        version=self._versions.get_or_raise(dataset_version_id)
        observed=canonical_manifest_digest(manifest)
        return {"dataset_version_id":version.id,"expected_digest":version.manifest_digest,"observed_digest":observed,"matches":observed==version.manifest_digest,"integrity_status":DatasetIntegrityStatus.INTEGRITY_VERIFIED.value if observed==version.manifest_digest else "integrity_mismatch"}
