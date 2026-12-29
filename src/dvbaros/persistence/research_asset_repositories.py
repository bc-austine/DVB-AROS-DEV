"""Typed repositories for research objectives, questions, methods, milestones and datasets."""
from __future__ import annotations
import json
import sqlite3
from typing import Any, Generic, TypeVar
from dvbaros.domain.enums import MethodologyReviewStatus
from dvbaros.domain.research_project import METHODOLOGY_TRANSITIONS,QUESTION_TRANSITIONS,transition_allowed
from dvbaros.domain.research_project import (
    DatasetRecord,DatasetVersion,MilestoneDependency,MilestoneTaskLink,
    ProjectDatasetLink,ProjectTaskLink,QuestionDatasetLink,QuestionTaskLink,
    ResearchMethodologyVersion,ResearchMilestone,ResearchObjective,ResearchQuestion,
)
from dvbaros.persistence.database import Database
from dvbaros.persistence.errors import DuplicateRecordError,RecordNotFoundError
M=TypeVar("M")

class _JsonEntityRepository(Generic[M]):
    table:str
    columns:tuple[str,...]
    json_fields:tuple[str,...]
    model_type:Any
    parent_field:str
    def __init__(self,database:Database)->None:self._database=database
    def _params(self,record:M)->dict[str,Any]:
        data=record.model_dump(mode="json")
        for field in self.json_fields:data[field]=json.dumps(data[field],sort_keys=True)
        return {key:data.get(key) for key in self.columns}
    def _model(self,row:sqlite3.Row)->M:
        data={key:row[key] for key in row.keys()}
        for field in self.json_fields:data[field]=json.loads(data[field])
        return self.model_type.model_validate(data)
    def add(self,record:M,*,connection:sqlite3.Connection|None=None)->M:
        record=self.model_type.model_validate(record.model_dump(mode="python"))
        if connection is None:
            with self._database.transaction() as active:return self.add(record,connection=active)
        cols=", ".join(self.columns);placeholders=", ".join(":"+key for key in self.columns)
        try:connection.execute(f"INSERT INTO {self.table} ({cols}) VALUES ({placeholders})",self._params(record))
        except sqlite3.IntegrityError as exc:raise DuplicateRecordError(f"{self.table} record already exists or violates a relationship constraint") from exc
        return record
    def get(self,record_id:str,*,connection:sqlite3.Connection|None=None)->M|None:
        if connection is None:
            with self._database.transaction() as active:return self.get(record_id,connection=active)
        row=connection.execute(f"SELECT * FROM {self.table} WHERE id=?",(record_id,)).fetchone()
        return self._model(row) if row is not None else None
    def get_or_raise(self,record_id:str,*,connection:sqlite3.Connection|None=None)->M:
        record=self.get(record_id,connection=connection)
        if record is None:raise RecordNotFoundError(f"{self.table} record {record_id!r} not found")
        return record
    def list_for_parent(self,parent_id:str,*,limit:int=100,offset:int=0,connection:sqlite3.Connection|None=None)->list[M]:
        if limit<1 or offset<0:raise ValueError("limit must be positive and offset non-negative")
        if connection is None:
            with self._database.transaction() as active:return self.list_for_parent(parent_id,limit=limit,offset=offset,connection=active)
        rows=connection.execute(f"SELECT * FROM {self.table} WHERE {self.parent_field}=? ORDER BY created_at DESC,id ASC LIMIT ? OFFSET ?",(parent_id,limit,offset)).fetchall()
        return [self._model(row) for row in rows]
    def update(self,record:M,*,connection:sqlite3.Connection|None=None)->M:
        record=self.model_type.model_validate(record.model_dump(mode="python"))
        if connection is None:
            with self._database.transaction() as active:return self.update(record,connection=active)
        assignments=", ".join(f"{key}=:{key}" for key in self.columns if key!="id")
        cursor=connection.execute(f"UPDATE {self.table} SET {assignments} WHERE id=:id",self._params(record))
        if cursor.rowcount==0:raise RecordNotFoundError(f"{self.table} record not found")
        return record

class ResearchObjectiveRepository(_JsonEntityRepository[ResearchObjective]):
    table="research_objectives";columns=("id","project_id","title","description","success_criteria","status","created_at","updated_at","metadata")
    json_fields=("success_criteria","metadata");model_type=ResearchObjective;parent_field="project_id"
class ResearchQuestionRepository(_JsonEntityRepository[ResearchQuestion]):
    table="research_questions";columns=("id","project_id","question","rationale","priority","status","acceptance_criteria","outcome_summary","evidence_references","created_at","updated_at","metadata")
    json_fields=("acceptance_criteria","evidence_references","metadata");model_type=ResearchQuestion;parent_field="project_id"
    def update(self,record:ResearchQuestion,*,connection:sqlite3.Connection|None=None)->ResearchQuestion:
        current=self.get_or_raise(record.id,connection=connection)
        if current.status is not record.status and not transition_allowed(QUESTION_TRANSITIONS,current.status,record.status):
            raise ValueError("invalid research question lifecycle transition")
        if current.outcome_summary!=record.outcome_summary or current.evidence_references!=record.evidence_references:
            raise ValueError("question answer and evidence changes must use ResearchQuestionService.transition")
        return super().update(record,connection=connection)
    def _update_governed(self,record:ResearchQuestion,*,connection:sqlite3.Connection)->ResearchQuestion:
        return super().update(record,connection=connection)
class ResearchMethodologyRepository(_JsonEntityRepository[ResearchMethodologyVersion]):
    table="research_methodology_versions";columns=("id","project_id","version","title","approach","assumptions","constraints","planned_methods","review_status","extension_data","created_at","created_by","reviewed_at","reviewed_by","metadata")
    json_fields=("assumptions","constraints","planned_methods","extension_data","metadata");model_type=ResearchMethodologyVersion;parent_field="project_id"
    def update(self,record:ResearchMethodologyVersion,*,connection:sqlite3.Connection|None=None)->ResearchMethodologyVersion:
        current=self.get_or_raise(record.id,connection=connection)
        immutable=("id","project_id","version","title","approach","assumptions","constraints","planned_methods","extension_data","created_at","created_by","metadata")
        if any(getattr(current,key)!=getattr(record,key) for key in immutable):
            raise ValueError("methodology content is immutable after registration; create a new version")
        if current.review_status is MethodologyReviewStatus.SUPERSEDED:
            raise ValueError("superseded methodology versions are immutable")
        if current.review_status is not record.review_status and not transition_allowed(METHODOLOGY_TRANSITIONS,current.review_status,record.review_status):
            raise ValueError("invalid methodology review transition")
        if current.review_status is MethodologyReviewStatus.REVISION_REQUIRED and record.review_status is MethodologyReviewStatus.DRAFT:
            raise ValueError("methodology revisions must create a new version")
        if current.review_status is MethodologyReviewStatus.APPROVED and record.review_status is not MethodologyReviewStatus.SUPERSEDED:
            raise ValueError("approved methodology content can only transition to superseded")
        return super().update(record,connection=connection)
class ResearchMilestoneRepository(_JsonEntityRepository[ResearchMilestone]):
    table="research_milestones";columns=("id","project_id","title","description","target_date","status","completed_at","completion_evidence_reference","acceptance_criteria","completion_evidence_required","created_at","updated_at","metadata")
    json_fields=("acceptance_criteria","metadata");model_type=ResearchMilestone;parent_field="project_id"
    def update(self,record:ResearchMilestone,*,connection:sqlite3.Connection|None=None)->ResearchMilestone:
        current=self.get_or_raise(record.id,connection=connection)
        if current.status is not record.status:raise ValueError("milestone lifecycle changes must use ResearchMilestoneService.transition")
        if current.completed_at!=record.completed_at or current.completion_evidence_reference!=record.completion_evidence_reference:
            raise ValueError("milestone completion history must be changed through ResearchMilestoneService.transition")
        if current.project_id!=record.project_id or current.created_at!=record.created_at:
            raise ValueError("milestone identity and ownership are immutable")
        return super().update(record,connection=connection)
    def _update_lifecycle(self,record:ResearchMilestone,*,connection:sqlite3.Connection)->ResearchMilestone:
        return super().update(record,connection=connection)
class DatasetRecordRepository(_JsonEntityRepository[DatasetRecord]):
    table="dataset_records";columns=("id","title","description","domain","source_reference","licence","created_at","created_by","metadata")
    json_fields=("metadata",);model_type=DatasetRecord;parent_field="domain"
class DatasetVersionRepository(_JsonEntityRepository[DatasetVersion]):
    table="dataset_versions";columns=("id","dataset_id","version","manifest_schema_version","manifest_digest","manifest_canonicalization","manifest_json","source_reference","licence","retrieved_at","integrity_status","created_at","created_by","metadata")
    json_fields=("metadata",);model_type=DatasetVersion;parent_field="dataset_id"
    def update(self,record:DatasetVersion,*,connection:sqlite3.Connection|None=None)->DatasetVersion:
        raise ValueError("dataset versions are immutable; register a new version")
class ProjectTaskLinkRepository(_JsonEntityRepository[ProjectTaskLink]):
    table="project_task_links";columns=("id","project_id","task_id","relationship_type","created_at","created_by","provenance")
    json_fields=("provenance",);model_type=ProjectTaskLink;parent_field="project_id"
class QuestionTaskLinkRepository(_JsonEntityRepository[QuestionTaskLink]):
    table="question_task_links";columns=("id","question_id","task_id","relationship_type","created_at","created_by","provenance")
    json_fields=("provenance",);model_type=QuestionTaskLink;parent_field="question_id"
class MilestoneTaskLinkRepository(_JsonEntityRepository[MilestoneTaskLink]):
    table="milestone_task_links";columns=("id","milestone_id","task_id","is_required","created_at","created_by","provenance")
    json_fields=("provenance",);model_type=MilestoneTaskLink;parent_field="milestone_id"
class MilestoneDependencyRepository(_JsonEntityRepository[MilestoneDependency]):
    table="milestone_dependencies";columns=("id","milestone_id","depends_on_milestone_id","created_at","created_by")
    json_fields=();model_type=MilestoneDependency;parent_field="milestone_id"
class ProjectDatasetLinkRepository(_JsonEntityRepository[ProjectDatasetLink]):
    table="project_dataset_links";columns=("id","project_id","dataset_version_id","purpose","relationship_type","created_at","created_by","provenance")
    json_fields=("provenance",);model_type=ProjectDatasetLink;parent_field="project_id"
class QuestionDatasetLinkRepository(_JsonEntityRepository[QuestionDatasetLink]):
    table="question_dataset_links";columns=("id","question_id","dataset_version_id","purpose","relationship_type","created_at","created_by","provenance")
    json_fields=("provenance",);model_type=QuestionDatasetLink;parent_field="question_id"
