"""Read-only research project reporting; deliberately avoids synthetic progress scores."""
from __future__ import annotations
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from dvbaros.domain.enums import TaskStatus
from dvbaros.domain.models import utc_now
from dvbaros.persistence.research_project_repository import ResearchProjectRepository
from dvbaros.persistence.research_asset_repositories import (
    DatasetVersionRepository,ProjectDatasetLinkRepository,ProjectTaskLinkRepository,
    ResearchMethodologyRepository,ResearchMilestoneRepository,ResearchObjectiveRepository,
    ResearchQuestionRepository,
)
from dvbaros.persistence.repositories import TaskRepository

@dataclass(frozen=True,slots=True)
class ResearchProjectReport:
    project_id:str
    title:str
    project_status:str
    owner_id:str
    generated_at:datetime
    objective_counts:dict[str,int]
    question_counts:dict[str,int]
    milestone_counts:dict[str,int]
    linked_task_counts:dict[str,int]
    linked_task_total:int
    dataset_version_ids:tuple[str,...]
    methodology_versions:tuple[dict[str,Any],...]

class ResearchProjectReportingService:
    """Build a reproducible status snapshot from persisted research records."""
    def __init__(self,projects:ResearchProjectRepository,objectives:ResearchObjectiveRepository,questions:ResearchQuestionRepository,milestones:ResearchMilestoneRepository,methods:ResearchMethodologyRepository,project_tasks:ProjectTaskLinkRepository,tasks:TaskRepository,project_datasets:ProjectDatasetLinkRepository,dataset_versions:DatasetVersionRepository,*,clock=utc_now):
        self._projects=projects;self._objectives=objectives;self._questions=questions;self._milestones=milestones;self._methods=methods
        self._project_tasks=project_tasks;self._tasks=tasks;self._project_datasets=project_datasets;self._dataset_versions=dataset_versions;self._clock=clock
    def build(self,project_id:str)->ResearchProjectReport:
        project=self._projects.get_or_raise(project_id)
        objectives=self._objectives.list_for_parent(project_id)
        questions=self._questions.list_for_parent(project_id)
        milestones=self._milestones.list_for_parent(project_id)
        methods=self._methods.list_for_parent(project_id)
        task_links=self._project_tasks.list_for_parent(project_id)
        tasks=[self._tasks.get_or_raise(link.task_id) for link in task_links]
        dataset_links=self._project_datasets.list_for_parent(project_id)
        def counts(items):
            result=dict(Counter(item.status.value for item in items))
            return result
        task_counts=dict(Counter(task.status.value for task in tasks))
        for status in TaskStatus:task_counts.setdefault(status.value,0)
        return ResearchProjectReport(
            project_id=project.id,title=project.title,project_status=project.status.value,owner_id=project.owner_id,
            generated_at=self._clock(),objective_counts=counts(objectives),question_counts=counts(questions),
            milestone_counts=counts(milestones),linked_task_counts=task_counts,linked_task_total=len(tasks),
            dataset_version_ids=tuple(sorted({link.dataset_version_id for link in dataset_links})),
            methodology_versions=tuple({"id":item.id,"version":item.version,"review_status":item.review_status.value,"title":item.title} for item in sorted(methods,key=lambda item:item.version)),
        )
