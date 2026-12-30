"""Round-trip and immutable dataset repository tests."""
from datetime import datetime,timezone
import pytest
from dvbaros.domain.research_project import ResearchProject,ResearchObjective,ResearchQuestion,ResearchMethodologyVersion,ResearchMilestone,DatasetRecord,DatasetVersion
from dvbaros.persistence.research_project_repository import ResearchProjectRepository
from dvbaros.persistence.research_asset_repositories import ResearchObjectiveRepository,ResearchQuestionRepository,ResearchMethodologyRepository,ResearchMilestoneRepository,DatasetRecordRepository,DatasetVersionRepository
from dvbaros.persistence.errors import DuplicateRecordError
NOW=datetime(2026,12,29,12,0,tzinfo=timezone.utc)

def _project(db):
    return ResearchProjectRepository(db).add(ResearchProject(id="p",title="Study",summary="Summary",domain="computing",owner_id="owner",scope="Scope",created_at=NOW,updated_at=NOW))

def test_objective_question_methodology_and_milestone_round_trip(memory_database):
    _project(memory_database)
    objective=ResearchObjective(id="o",project_id="p",title="Objective",description="Describe",success_criteria=["criterion"],created_at=NOW,updated_at=NOW)
    question=ResearchQuestion(id="q",project_id="p",question="Why?",rationale="Need to know",acceptance_criteria=["supported answer"],created_at=NOW,updated_at=NOW)
    methodology=ResearchMethodologyVersion(id="m",project_id="p",version=1,title="Method",approach="Mixed",planned_methods=["survey"],created_by="owner",created_at=NOW)
    milestone=ResearchMilestone(id="ms",project_id="p",title="Deliver",description="Report",created_at=NOW,updated_at=NOW)
    for repo,record in [(ResearchObjectiveRepository(memory_database),objective),(ResearchQuestionRepository(memory_database),question),(ResearchMethodologyRepository(memory_database),methodology),(ResearchMilestoneRepository(memory_database),milestone)]:
        repo.add(record)
        assert repo.get(record.id)==record
        assert repo.list_for_parent("p")==[record]

def test_dataset_version_is_durable_immutable_and_duplicate_safe(memory_database):
    record_repo=DatasetRecordRepository(memory_database)
    version_repo=DatasetVersionRepository(memory_database)
    record=DatasetRecord(id="d",title="Dataset",description="Local fixture",domain="computing",created_by="owner",created_at=NOW)
    version=DatasetVersion(id="dv",dataset_id="d",version="1",manifest_schema_version=1,manifest_digest="a"*64,manifest_json='{"schema_version":1}',created_by="owner",created_at=NOW)
    record_repo.add(record);version_repo.add(version)
    assert version_repo.get("dv")==version
    assert version_repo.list_for_parent("d")==[version]
    with pytest.raises(ValueError):version_repo.update(version)
    with pytest.raises(DuplicateRecordError):version_repo.add(version)

def test_research_child_records_restrict_unknown_project(memory_database):
    repo=ResearchObjectiveRepository(memory_database)
    record=ResearchObjective(id="o",project_id="missing",title="Objective",description="Describe",success_criteria=["criterion"],created_at=NOW,updated_at=NOW)
    with pytest.raises(DuplicateRecordError):repo.add(record)
