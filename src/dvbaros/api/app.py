"""FastAPI application factory and read-only Project Director API.

This first slice deliberately exposes no write or approval endpoints. The API is
composed around existing services/repositories and never accepts actor identity
from request payloads.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict

from dvbaros.persistence.database import Database
from dvbaros.persistence.research_project_repository import ResearchProjectRepository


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


def create_app(*, database_path: str | Path | None = None) -> FastAPI:
    """Create an isolated app; tests may inject an in-memory SQLite database."""
    path = str(database_path) if database_path is not None else None
    database = Database(path or "./data/dvbaros.db")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        database.initialize()
        app.state.database = database
        app.state.project_repository = ResearchProjectRepository(database)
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
    async def list_projects(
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

    @app.get("/api/v1/projects/{project_id}", response_model=ProjectSummary, tags=["research"])
    async def get_project(project_id: str, request: Request) -> ProjectSummary:
        repository: ResearchProjectRepository = request.app.state.project_repository
        project = repository.get(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="research project not found")
        return ProjectSummary.model_validate(project.model_dump(mode="json"))

    return app


app = create_app()
