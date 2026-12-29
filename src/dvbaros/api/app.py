"""FastAPI application factory and read-only Project Director API.

This first slice deliberately exposes no write or approval endpoints. The API is
composed around existing services/repositories and never accepts actor identity
from request payloads.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from datetime import datetime

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict

from dvbaros.persistence.database import Database
from dvbaros.persistence.research_project_repository import ResearchProjectRepository
from dvbaros.persistence.research_asset_repositories import (DatasetVersionRepository, ProjectDatasetLinkRepository, ProjectTaskLinkRepository, ResearchMethodologyRepository, ResearchMilestoneRepository, ResearchObjectiveRepository, ResearchQuestionRepository)
from dvbaros.persistence.repositories import TaskRepository
from dvbaros.services.research_project_reporting_service import ResearchProjectReportingService


class ProjectSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    summary: str
    domain: str
    status: str
    owner_id: str
    scope: str
    created_at: str
    updated_at: str


class ProjectPage(BaseModel):
    items: list[ProjectSummary]
    limit: int
    offset: int
    returned: int



class ProjectPortfolio(BaseModel):
    total_projects: int
    status_counts: dict[str, int]
    recent_projects: list[ProjectSummary]
    recent_limit: int


class ProjectReport(BaseModel):
    project_id: str
    title: str
    project_status: str
    owner_id: str
    generated_at: datetime
    objective_counts: dict[str, int]
    question_counts: dict[str, int]
    milestone_counts: dict[str, int]
    linked_task_counts: dict[str, int]
    linked_task_total: int
    dataset_version_ids: list[str]
    methodology_versions: list[dict[str, object]]


def create_app(*, database_path: str | Path | None = None) -> FastAPI:
    """Create an isolated app; tests may inject an in-memory SQLite database."""
    path = str(database_path) if database_path is not None else None
    database = Database(path or "./data/dvbaros.db")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        database.initialize()
        app.state.database = database
        app.state.project_repository = ResearchProjectRepository(database)
        app.state.project_reporting = ResearchProjectReportingService(app.state.project_repository, ResearchObjectiveRepository(database), ResearchQuestionRepository(database), ResearchMilestoneRepository(database), ResearchMethodologyRepository(database), ProjectTaskLinkRepository(database), TaskRepository(database), ProjectDatasetLinkRepository(database), DatasetVersionRepository(database))
        app.state.ready = True
        try:
            yield
        finally:
            app.state.ready = False
            database.close()

    app = FastAPI(
        title="DVB-AROS Project Director API",
        version="1.0.0",
        description=(
            "Read-only API foundation for research portfolio and project views. "
            "Consequential commands remain unavailable until trusted local "
            "authentication and approval enforcement are implemented."
        ),
        lifespan=lifespan,
    )

    @app.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready", tags=["system"])
    def readiness(request: Request) -> dict[str, str]:
        if not getattr(request.app.state, "ready", False):
            raise HTTPException(status_code=503, detail="application is not ready")
        return {"status": "ready"}

    @app.get("/api/v1/projects", response_model=ProjectPage, tags=["research"])
    def list_projects(
        request: Request,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        offset: Annotated[int, Query(ge=0)] = 0,
        status: str | None = None,
        owner_id: str | None = None,
        domain: str | None = None,
    ) -> ProjectPage:
        repository: ResearchProjectRepository = request.app.state.project_repository
        from dvbaros.domain.enums import ResearchProjectStatus

        parsed_status = None
        if status is not None:
            try:
                parsed_status = ResearchProjectStatus(status)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="invalid project status") from exc
        with request.app.state.database.read_transaction():
            projects = repository.list(
                status=parsed_status,
                owner_id=owner_id,
                domain=domain,
                limit=limit,
                offset=offset,
            )
        return ProjectPage(
            items=[ProjectSummary.model_validate(item.model_dump(mode="json")) for item in projects],
            limit=limit,
            offset=offset,
            returned=len(projects),
        )

    @app.get("/api/v1/portfolio", response_model=ProjectPortfolio, tags=["research"])
    def get_portfolio(request: Request) -> ProjectPortfolio:
        """Return a factual portfolio snapshot from persisted project records."""
        repository: ResearchProjectRepository = request.app.state.project_repository
        from dvbaros.domain.enums import ResearchProjectStatus

        with request.app.state.database.read_transaction():
            counts = repository.status_counts()
            for project_status in ResearchProjectStatus:
                counts.setdefault(project_status.value, 0)
            recent = repository.list(limit=10, offset=0)
        return ProjectPortfolio(
            total_projects=sum(counts.values()),
            status_counts=counts,
            recent_projects=[
                ProjectSummary.model_validate(item.model_dump(mode="json"))
                for item in recent
            ],
            recent_limit=10,
        )

    @app.get("/api/v1/projects/{project_id}/report", response_model=ProjectReport, tags=["research"])
    def get_project_report(project_id: str, request: Request) -> ProjectReport:
        """Return the existing persisted project reporting snapshot."""
        from dvbaros.persistence.errors import RecordNotFoundError
        try:
            with request.app.state.database.read_transaction():
                report = request.app.state.project_reporting.build(project_id)
        except RecordNotFoundError as exc:
            raise HTTPException(status_code=404, detail="research project or linked record not found") from exc
        return ProjectReport(
            project_id=report.project_id, title=report.title, project_status=report.project_status,
            owner_id=report.owner_id, generated_at=report.generated_at,
            objective_counts=report.objective_counts, question_counts=report.question_counts,
            milestone_counts=report.milestone_counts, linked_task_counts=report.linked_task_counts,
            linked_task_total=report.linked_task_total, dataset_version_ids=list(report.dataset_version_ids),
            methodology_versions=list(report.methodology_versions),
        )

    @app.get("/api/v1/projects/{project_id}", response_model=ProjectSummary, tags=["research"])
    def get_project(project_id: str, request: Request) -> ProjectSummary:
        repository: ResearchProjectRepository = request.app.state.project_repository
        with request.app.state.database.read_transaction():
            project = repository.get(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="research project not found")
        return ProjectSummary.model_validate(project.model_dump(mode="json"))

    return app


app = create_app()
