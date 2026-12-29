"""Read-only research project reporting contract tests."""
from datetime import datetime,timezone
from dvbaros.domain.research_project import ResearchProject,ResearchObjective,ResearchQuestion,ResearchMilestone,ProjectTaskLink
from dvbaros.domain.models import Task
from dvbaros.domain.enums import TaskStatus
from dvbaros.persistence.research_project_repository import ResearchProjectRepository
from dvbaros.persistence.research_asset_repositories import ResearchObjectiveRepository,ResearchQuestionRepository,ResearchMilestoneRepository,ResearchMethodologyRepository,ProjectTaskLinkRepository,ProjectDatasetLinkRepository,DatasetVersionRepository
from dvbaros.persistence.repositories import TaskRepository
from dvbaros.services.research_project_reporting_service import ResearchProjectReportingService
NOW=datetime(2026,12,29,12,0,tzinfo=timezone.utc)

def test_project_report_counts_real_records_without_inventing_weighted_progress(memory_database):
    projects=ResearchProjectRepository(memory_database)
    project=projects.add(ResearchProject(id="p",title="Study",summary="Summary",domain="computing",owner_id="owner",scope="Scope",created_at=NOW,updated_at=NOW))
    ResearchObjectiveRepository(memory_database).add(ResearchObjective(id="o",project_id="p",title="Objective",description="Desc",success_criteria=["criterion"],created_at=NOW,updated_at=NOW))
    ResearchQuestionRepository(memory_database).add(ResearchQuestion(id="q",project_id="p",question="Why?",rationale="Need answer",created_at=NOW,updated_at=NOW))
    ResearchMilestoneRepository(memory_database).add(ResearchMilestone(id="m",project_id="p",title="Milestone",description="Deliver",created_at=NOW,updated_at=NOW))
    task=Task(id="t",title="Task",description="Work",status=TaskStatus.READY,created_at=NOW,updated_at=NOW)
    TaskRepository(memory_database).add(task)
    ProjectTaskLinkRepository(memory_database).add(ProjectTaskLink(id="l",project_id="p",task_id="t",created_by="owner",created_at=NOW))
    report=ResearchProjectReportingService(projects,ResearchObjectiveRepository(memory_database),ResearchQuestionRepository(memory_database),ResearchMilestoneRepository(memory_database),ResearchMethodologyRepository(memory_database),ProjectTaskLinkRepository(memory_database),TaskRepository(memory_database),ProjectDatasetLinkRepository(memory_database),DatasetVersionRepository(memory_database),clock=lambda:NOW).build(project.id)
    assert report.objective_counts=={"planned":1}
    assert report.question_counts=={"proposed":1}
    assert report.milestone_counts=={"planned":1}
    assert report.linked_task_counts["ready"]==1 and report.linked_task_total==1
    assert not hasattr(report,"progress_percent")
