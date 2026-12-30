"""RFC 8785 manifest digest and dataset registry tests."""
from datetime import datetime,timezone
import pytest
from dvbaros.domain.research_project import DatasetRecord
from dvbaros.domain.dataset_manifest import DatasetManifest
from tests.helpers_dataset import make_payload,file_entry
from dvbaros.persistence.database import Database
from dvbaros.persistence.research_asset_repositories import DatasetRecordRepository,DatasetVersionRepository,ProjectDatasetLinkRepository,QuestionDatasetLinkRepository,ResearchQuestionRepository
from dvbaros.persistence.research_project_repository import ResearchProjectRepository
from dvbaros.domain.research_project import ResearchProject,ResearchQuestion
from dvbaros.services.audit_service import AuditService
from dvbaros.services.dataset_manifest import canonical_manifest_json,canonical_manifest_digest,DatasetRegistryService
NOW=datetime(2026,12,29,12,0,tzinfo=timezone.utc)

def test_manifest_canonicalisation_ignores_object_insertion_order_and_digest_field():
    left={"schema_version":1,"name":"café","files":[{"path":"data.csv","size":10}],"manifest_digest":"old"}
    right={"files":[{"size":10,"path":"data.csv"}],"name":"café","schema_version":1,"manifest_digest":"different"}
    assert canonical_manifest_json(left)==canonical_manifest_json(right)
    assert canonical_manifest_digest(left)==canonical_manifest_digest(right)

def test_manifest_canonicalisation_uses_utf16_key_order_and_ecmascript_number_format():
    value={"\U0001f600":"emoji","\ue000":"private-use","small":1e-7,"threshold":1e-6,"large":1e21,"whole":1.0}
    canonical=canonical_manifest_json(value)
    assert canonical.index('"\U0001f600"')<canonical.index('"\ue000"')
    assert '"small":1e-7' in canonical
    assert '"threshold":0.000001' in canonical
    assert '"large":1e+21' in canonical
    assert '"whole":1' in canonical

@pytest.mark.parametrize("bad",[float("nan"),float("inf"),-float("inf"),2**53])
def test_manifest_rejects_non_finite_or_unsafe_numbers(bad):
    with pytest.raises(ValueError):canonical_manifest_json({"value":bad})

def test_dataset_registry_persists_immutable_version_and_verifies_digest(tmp_path):
    path=tmp_path/"datasets.sqlite3";db=Database(path);db.initialize()
    records=DatasetRecordRepository(db);versions=DatasetVersionRepository(db)
    service=DatasetRegistryService(db,records,versions,id_factory=lambda:"dv1",clock=lambda:NOW)
    manifest=DatasetManifest.model_validate(make_payload(dataset_id="DS-PUBLIC-001"))
    record=DatasetRecord(id=manifest.dataset_id,title=manifest.title,description=manifest.provenance,domain="computing",created_by="director",created_at=NOW)
    version=service.register_manifest(record=record,manifest=manifest,actor_id="director")
    assert versions.get("dv1")==version
    assert service.verify_manifest("dv1",manifest.model_dump(mode="json"))["matches"] is True
    changed=manifest.model_dump(mode="json");changed["title"]="Changed title"
    assert service.verify_manifest("dv1",changed)["matches"] is False
    db.close()
    reopened=Database(path);reopened.initialize()
    assert DatasetVersionRepository(reopened).get("dv1").manifest_digest==version.manifest_digest
    reopened.close()

def test_dataset_registry_rejects_manifest_version_mismatch(memory_database):
    records=DatasetRecordRepository(memory_database);versions=DatasetVersionRepository(memory_database)
    manifest=DatasetManifest.model_validate(make_payload())
    records.add(DatasetRecord(id=manifest.dataset_id,title=manifest.title,description=manifest.provenance,domain="computing",created_by="director",created_at=NOW))
    service=DatasetRegistryService(memory_database,records,versions,clock=lambda:NOW)
    with pytest.raises(ValueError):
        service.register_version(dataset_id=manifest.dataset_id,version=manifest.version,manifest=manifest,manifest_schema_version=2,actor_id="director")
    with pytest.raises(TypeError):
        service.register_version(dataset_id=manifest.dataset_id,version=manifest.version,manifest=manifest.model_dump(mode="json"),manifest_schema_version=1,actor_id="director")

    
def test_dataset_versions_can_be_linked_to_projects_and_questions_with_audit(memory_database):
    records=DatasetRecordRepository(memory_database);versions=DatasetVersionRepository(memory_database)
    projects=ResearchProjectRepository(memory_database);questions=ResearchQuestionRepository(memory_database)
    project_links=ProjectDatasetLinkRepository(memory_database);question_links=QuestionDatasetLinkRepository(memory_database)
    audit=AuditService(memory_database)
    projects.add(ResearchProject(id="p",title="Study",summary="Summary",domain="computing",owner_id="owner",scope="Scope"))
    questions.add(ResearchQuestion(id="q",project_id="p",question="Why?",rationale="Need answer"))
    manifest=DatasetManifest.model_validate(make_payload(dataset_id="DS-LINK-001"))
    records.add(DatasetRecord(id=manifest.dataset_id,title=manifest.title,description=manifest.provenance,domain="computing",created_by="owner"))
    service=DatasetRegistryService(memory_database,records,versions,projects=projects,questions=questions,project_links=project_links,question_links=question_links,audit=audit,id_factory=iter(["dv","pd","qd"]).__next__)
    version=service.register_manifest(record=records.get_or_raise(manifest.dataset_id),manifest=manifest,actor_id="owner")
    project_link=service.link_to_project(project_id="p",dataset_version_id=version.id,purpose="primary analysis input",actor_id="owner",provenance={"source":"approved dataset catalogue"})
    question_link=service.link_to_question(question_id="q",dataset_version_id=version.id,purpose="evidence for question",actor_id="owner")
    assert project_links.list_for_parent("p")==[project_link]
    assert question_links.list_for_parent("q")==[question_link]
    assert any(event.event_type.value=="research_project.dataset_linked" for event in audit.list_recent(limit=20))

    
def test_typed_manifest_registers_durably_and_verifies_local_files(memory_database,tmp_path):
    records=DatasetRecordRepository(memory_database);versions=DatasetVersionRepository(memory_database)
    audit=AuditService(memory_database)
    service=DatasetRegistryService(memory_database,records,versions,audit=audit,id_factory=lambda:"typed-version")
    data=b"feature,label\\n1,yes\\n"
    from pathlib import Path
    file_path=tmp_path/"data"/"sample.csv";file_path.parent.mkdir(parents=True);file_path.write_bytes(data)
    manifest=DatasetManifest.model_validate(make_payload(files=[file_entry("data/sample.csv",data)]))
    record=DatasetRecord(id=manifest.dataset_id,title=manifest.title,description=manifest.provenance,domain="research",source_reference=manifest.source_provider,licence=manifest.licence,created_by="director")
    version=service.register_manifest(record=record,manifest=manifest,actor_id="director")
    assert version.manifest_canonicalization=="RFC8785"
    report=service.verify_local_manifest(dataset_version_id=version.id,manifest=manifest,root=str(tmp_path),actor_id="director")
    assert report.ok is True and report.checked_files==1
    assert any(event.event_type.value=="dataset.integrity_checked" for event in audit.list_recent(limit=20))


def test_register_manifest_rolls_back_new_record_when_version_insert_fails(memory_database):
    from dvbaros.domain.enums import AuditEventType
    from dvbaros.domain.research_project import DatasetVersion
    from dvbaros.persistence.errors import DuplicateRecordError

    records = DatasetRecordRepository(memory_database)
    versions = DatasetVersionRepository(memory_database)
    audit = AuditService(memory_database)
    existing = DatasetRecord(
        id="DS-EXISTING", title="Existing", description="Existing dataset",
        domain="research", created_by="owner", created_at=NOW,
    )
    records.add(existing)
    versions.add(DatasetVersion(
        id="duplicate-version", dataset_id=existing.id, version="1.0.0",
        manifest_schema_version=1, manifest_digest="a" * 64,
        manifest_json='{"schema_version":1}', created_by="owner",
        created_at=NOW,
    ))
    service = DatasetRegistryService(
        memory_database, records, versions, audit=audit,
        id_factory=lambda: "duplicate-version", clock=lambda: NOW,
    )
    manifest = DatasetManifest.model_validate(make_payload(dataset_id="DS-NEW"))
    record = DatasetRecord(
        id=manifest.dataset_id, title=manifest.title,
        description=manifest.provenance, domain="research",
        created_by="owner", created_at=NOW,
    )

    with pytest.raises(DuplicateRecordError):
        service.register_manifest(record=record, manifest=manifest, actor_id="owner")

    assert records.get("DS-NEW") is None
    assert not any(
        event.event_type is AuditEventType.DATASET_RECORD_CREATED
        and event.entity_id == "DS-NEW"
        for event in audit.list_recent(limit=50)
    )


def test_dataset_registry_uses_injected_audit_repository_and_providers(memory_database):
    records = DatasetRecordRepository(memory_database)
    versions = DatasetVersionRepository(memory_database)
    from dvbaros.persistence.repositories import AuditEventRepository
    audit_repository = AuditEventRepository(memory_database)
    audit = AuditService(memory_database, repository=audit_repository,
        id_factory=iter(["deterministic-dataset-record-audit", "deterministic-dataset-audit"]).__next__, clock=lambda: NOW)
    service = DatasetRegistryService(memory_database, records, versions, audit=audit,
        id_factory=lambda: "dataset-audit-version", clock=lambda: NOW)
    manifest = DatasetManifest.model_validate(make_payload(dataset_id="DS-AUDIT-001"))
    record = DatasetRecord(id=manifest.dataset_id, title=manifest.title,
        description=manifest.provenance, domain="research", created_by="director", created_at=NOW)
    service.register_manifest(record=record, manifest=manifest, actor_id="director")
    events = audit_repository.list(entity_type="dataset_version")
    assert len(events) == 1
    assert events[0].id == "deterministic-dataset-audit"
    assert events[0].occurred_at == NOW


def test_register_manifest_rechecks_existing_dataset_identity_inside_transaction(memory_database, monkeypatch):
    records = DatasetRecordRepository(memory_database)
    versions = DatasetVersionRepository(memory_database)
    existing = DatasetRecord(
        id="DS-RACE-001", title="Existing title", description="Existing",
        domain="research", created_by="owner", created_at=NOW,
    )
    records.add(existing)
    original_get = records.get

    def simulate_concurrent_registration(dataset_id, *, connection=None):
        if connection is None:
            # The pre-transaction observation misses the concurrently inserted record.
            return None
        return original_get(dataset_id, connection=connection)

    monkeypatch.setattr(records, "get", simulate_concurrent_registration)
    service = DatasetRegistryService(
        memory_database, records, versions, clock=lambda: NOW,
    )
    manifest = DatasetManifest.model_validate(make_payload(dataset_id="DS-RACE-001"))
    conflicting = DatasetRecord(
        id=manifest.dataset_id, title="Different title",
        description=manifest.provenance, domain="research",
        created_by="director", created_at=NOW,
    )

    with pytest.raises(ValueError, match="registered dataset identity"):
        service.register_manifest(record=conflicting, manifest=manifest, actor_id="director")

    assert versions.list_for_parent("DS-RACE-001") == []
