"""RFC 8785 manifest digest and dataset registry tests."""
from datetime import datetime,timezone
import pytest
from dvbaros.domain.research_project import DatasetRecord
from dvbaros.persistence.database import Database
from dvbaros.persistence.research_asset_repositories import DatasetRecordRepository,DatasetVersionRepository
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
    assert canonical.index('"\ue000"')<canonical.index('"\U0001f600"')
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
    records.add(DatasetRecord(id="d1",title="Dataset",description="Offline fixture",domain="computing",created_by="director",created_at=NOW))
    manifest={"schema_version":1,"files":[{"path":"sample.csv","size":12,"sha256":"a"*64}]}
    version=service.register_version(dataset_id="d1",version="1",manifest=manifest,manifest_schema_version=1,actor_id="director")
    assert versions.get("dv1")==version
    assert service.verify_manifest("dv1",manifest)["matches"] is True
    assert service.verify_manifest("dv1",{"schema_version":1,"files":[]})["matches"] is False
    db.close()
    reopened=Database(path);reopened.initialize()
    assert DatasetVersionRepository(reopened).get("dv1").manifest_digest==version.manifest_digest
    reopened.close()

def test_dataset_registry_rejects_manifest_version_mismatch(memory_database):
    records=DatasetRecordRepository(memory_database);versions=DatasetVersionRepository(memory_database)
    records.add(DatasetRecord(id="d1",title="Dataset",description="Offline fixture",domain="computing",created_by="director",created_at=NOW))
    service=DatasetRegistryService(memory_database,records,versions,clock=lambda:NOW)
    with pytest.raises(ValueError):
        service.register_version(dataset_id="d1",version="1",manifest={"schema_version":2},manifest_schema_version=1,actor_id="director")
