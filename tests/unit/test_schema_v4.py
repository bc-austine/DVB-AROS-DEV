"""Central additive schema-v4 migration and referential-integrity tests."""
import sqlite3
from pathlib import Path
import pytest
from dvbaros.persistence import database as module
from dvbaros.persistence.database import Database, V1_SCHEMA_SQL, V2_SCHEMA_SQL, V3_SCHEMA_SQL, SCHEMA_VERSION
from dvbaros.persistence.errors import SchemaVersionError

def _legacy(path: Path, version: int):
    c=sqlite3.connect(path)
    c.executescript(V1_SCHEMA_SQL)
    if version>=2: c.executescript(V2_SCHEMA_SQL)
    if version>=3: c.executescript(V3_SCHEMA_SQL)
    c.execute("INSERT INTO schema_meta(key,value) VALUES('schema_version',?)",(str(version),))
    c.execute("INSERT INTO tasks(id,title,description,status,priority,acceptance_criteria,created_at,updated_at,metadata) VALUES('t1','task','existing','ready','normal','[]','2026-12-01T00:00:00+00:00','2026-12-01T00:00:00+00:00','{}')")
    c.commit(); c.close()

@pytest.mark.parametrize("version",[1,2,3])
def test_all_legacy_versions_migrate_to_v4_without_data_loss(tmp_path,version):
    path=tmp_path/f"v{version}.db"; _legacy(path,version)
    db=Database(path); db.initialize(); c=db.connect()
    assert c.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()[0]=="4"
    assert Database._table_exists(c,"research_projects")
    assert Database._table_exists(c,"question_dataset_links")
    assert c.execute("SELECT title FROM tasks WHERE id='t1'").fetchone()[0]=="task"
    db.close()

def test_fresh_schema_is_v4_and_has_restrictive_dataset_links():
    db=Database(":memory:"); db.initialize(); c=db.connect()
    assert SCHEMA_VERSION==4
    assert c.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()[0]=="4"
    fks=c.execute("PRAGMA foreign_key_list(project_dataset_links)").fetchall()
    assert any(row[2]=="dataset_versions" and row[6]=="RESTRICT" for row in fks)
    experiment_fks=c.execute("PRAGMA foreign_key_list(experiment_records)").fetchall()
    assert any(row[2]=="dataset_versions" and row[6]=="RESTRICT" for row in experiment_fks)
    db.close()

def test_v4_migration_failure_rolls_back_ddl_and_version(tmp_path,monkeypatch):
    path=tmp_path/"rollback.db"; _legacy(path,3)
    monkeypatch.setattr(module,"MIGRATION_V4_STATEMENTS",("CREATE TABLE temporary_v4(id TEXT);","NOT VALID SQL;"))
    db=Database(path)
    with pytest.raises(sqlite3.OperationalError): db.initialize()
    c=db.connect()
    assert c.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()[0]=="3"
    assert not Database._table_exists(c,"temporary_v4")
    assert not Database._table_exists(c,"research_projects")
    db.close()

def test_dataset_version_and_research_links_restrict_parent_deletion():
    db=Database(":memory:"); db.initialize(); c=db.connect()
    c.execute("INSERT INTO research_projects VALUES('p','P','S','computing','draft','owner','scope','2026-12-01','2026-12-01','{}')")
    c.execute("INSERT INTO dataset_records VALUES('d','D','description','computing',NULL,NULL,'2026-12-01','owner','{}')")
    c.execute("INSERT INTO dataset_versions VALUES('dv','d','1',1,?,'RFC8785','{}',NULL,NULL,NULL,'registered','2026-12-01','owner','{}')",("a"*64,))
    c.execute("INSERT INTO project_dataset_links VALUES('pd','p','dv','analysis','input','2026-12-01','owner','{}')")
    with pytest.raises(sqlite3.IntegrityError): c.execute("DELETE FROM research_projects WHERE id='p'")
    with pytest.raises(sqlite3.IntegrityError): c.execute("DELETE FROM dataset_versions WHERE id='dv'")
    db.close()
