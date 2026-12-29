"""Additive SQLite schema statements for the research project v4 migration."""

V4_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS research_projects (
 id TEXT PRIMARY KEY, title TEXT NOT NULL, summary TEXT NOT NULL, domain TEXT NOT NULL,
 status TEXT NOT NULL, owner_id TEXT NOT NULL, scope TEXT NOT NULL,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, metadata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_objectives (
 id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES research_projects(id) ON DELETE RESTRICT,
 title TEXT NOT NULL, description TEXT NOT NULL, success_criteria TEXT NOT NULL,
 status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, metadata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_questions (
 id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES research_projects(id) ON DELETE RESTRICT,
 question TEXT NOT NULL, rationale TEXT NOT NULL, priority TEXT NOT NULL, status TEXT NOT NULL,
 acceptance_criteria TEXT NOT NULL, outcome_summary TEXT, evidence_references TEXT NOT NULL,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, metadata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_methodology_versions (
 id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES research_projects(id) ON DELETE RESTRICT,
 version INTEGER NOT NULL CHECK(version > 0), title TEXT NOT NULL, approach TEXT NOT NULL,
 assumptions TEXT NOT NULL, constraints TEXT NOT NULL, planned_methods TEXT NOT NULL,
 review_status TEXT NOT NULL, extension_data TEXT NOT NULL, created_at TEXT NOT NULL,
 created_by TEXT NOT NULL, reviewed_at TEXT, reviewed_by TEXT, metadata TEXT NOT NULL,
 UNIQUE(project_id, version)
);
CREATE TABLE IF NOT EXISTS research_milestones (
 id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES research_projects(id) ON DELETE RESTRICT,
 title TEXT NOT NULL, description TEXT NOT NULL, target_date TEXT, status TEXT NOT NULL,
 completed_at TEXT, completion_evidence_reference TEXT, acceptance_criteria TEXT NOT NULL,
 completion_evidence_required INTEGER NOT NULL DEFAULT 0 CHECK(completion_evidence_required IN (0,1)),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, metadata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS project_task_links (
 id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES research_projects(id) ON DELETE RESTRICT,
 task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE RESTRICT, relationship_type TEXT NOT NULL,
 created_at TEXT NOT NULL, created_by TEXT NOT NULL, provenance TEXT NOT NULL,
 UNIQUE(project_id, task_id)
);
CREATE TABLE IF NOT EXISTS question_task_links (
 id TEXT PRIMARY KEY, question_id TEXT NOT NULL REFERENCES research_questions(id) ON DELETE RESTRICT,
 task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE RESTRICT, relationship_type TEXT NOT NULL,
 created_at TEXT NOT NULL, created_by TEXT NOT NULL, provenance TEXT NOT NULL,
 UNIQUE(question_id, task_id)
);
CREATE TABLE IF NOT EXISTS milestone_task_links (
 id TEXT PRIMARY KEY, milestone_id TEXT NOT NULL REFERENCES research_milestones(id) ON DELETE RESTRICT,
 task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE RESTRICT, is_required INTEGER NOT NULL DEFAULT 1 CHECK(is_required IN (0,1)),
 created_at TEXT NOT NULL, created_by TEXT NOT NULL, provenance TEXT NOT NULL,
 UNIQUE(milestone_id, task_id)
);
CREATE TABLE IF NOT EXISTS milestone_dependencies (
 id TEXT PRIMARY KEY, milestone_id TEXT NOT NULL REFERENCES research_milestones(id) ON DELETE RESTRICT,
 depends_on_milestone_id TEXT NOT NULL REFERENCES research_milestones(id) ON DELETE RESTRICT,
 created_at TEXT NOT NULL, created_by TEXT NOT NULL,
 CHECK(milestone_id <> depends_on_milestone_id),
 UNIQUE(milestone_id, depends_on_milestone_id)
);
CREATE TABLE IF NOT EXISTS dataset_records (
 id TEXT PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL, domain TEXT NOT NULL,
 source_reference TEXT, licence TEXT, created_at TEXT NOT NULL, created_by TEXT NOT NULL,
 metadata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dataset_versions (
 id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES dataset_records(id) ON DELETE RESTRICT,
 version TEXT NOT NULL, manifest_schema_version INTEGER NOT NULL CHECK(manifest_schema_version > 0),
 manifest_digest TEXT NOT NULL, manifest_canonicalization TEXT NOT NULL DEFAULT 'RFC8785', manifest_json TEXT NOT NULL, source_reference TEXT,
 licence TEXT, retrieved_at TEXT, integrity_status TEXT NOT NULL, created_at TEXT NOT NULL,
 created_by TEXT NOT NULL, metadata TEXT NOT NULL,
 UNIQUE(dataset_id, version), UNIQUE(dataset_id, manifest_digest)
);
CREATE TABLE IF NOT EXISTS project_dataset_links (
 id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES research_projects(id) ON DELETE RESTRICT,
 dataset_version_id TEXT NOT NULL REFERENCES dataset_versions(id) ON DELETE RESTRICT,
 purpose TEXT NOT NULL, relationship_type TEXT NOT NULL, created_at TEXT NOT NULL,
 created_by TEXT NOT NULL, provenance TEXT NOT NULL, UNIQUE(project_id, dataset_version_id)
);
CREATE TABLE IF NOT EXISTS question_dataset_links (
 id TEXT PRIMARY KEY, question_id TEXT NOT NULL REFERENCES research_questions(id) ON DELETE RESTRICT,
 dataset_version_id TEXT NOT NULL REFERENCES dataset_versions(id) ON DELETE RESTRICT,
 purpose TEXT NOT NULL, relationship_type TEXT NOT NULL, created_at TEXT NOT NULL,
 created_by TEXT NOT NULL, provenance TEXT NOT NULL, UNIQUE(question_id, dataset_version_id)
);
CREATE INDEX IF NOT EXISTS idx_research_projects_status ON research_projects(status);
CREATE INDEX IF NOT EXISTS idx_research_projects_owner ON research_projects(owner_id);
CREATE INDEX IF NOT EXISTS idx_research_objectives_project ON research_objectives(project_id);
CREATE INDEX IF NOT EXISTS idx_research_questions_project_status ON research_questions(project_id, status);
CREATE INDEX IF NOT EXISTS idx_research_methodology_project_version ON research_methodology_versions(project_id, version);
CREATE INDEX IF NOT EXISTS idx_research_milestones_project_status ON research_milestones(project_id, status);
CREATE INDEX IF NOT EXISTS idx_project_task_links_task ON project_task_links(task_id);
CREATE INDEX IF NOT EXISTS idx_question_task_links_task ON question_task_links(task_id);
CREATE INDEX IF NOT EXISTS idx_milestone_task_links_task ON milestone_task_links(task_id);
CREATE INDEX IF NOT EXISTS idx_milestone_dependencies_predecessor ON milestone_dependencies(depends_on_milestone_id);
CREATE INDEX IF NOT EXISTS idx_dataset_versions_dataset ON dataset_versions(dataset_id);
CREATE INDEX IF NOT EXISTS idx_project_dataset_links_version ON project_dataset_links(dataset_version_id);
CREATE INDEX IF NOT EXISTS idx_question_dataset_links_version ON question_dataset_links(dataset_version_id);
"""
