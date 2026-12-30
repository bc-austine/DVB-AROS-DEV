import inspect

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from dvbaros.api.app import create_app
from dvbaros.domain.enums import ResearchProjectStatus
from dvbaros.domain.research_project import ResearchProject
from dvbaros.persistence.database import Database
from dvbaros.persistence.research_project_repository import ResearchProjectRepository


def test_health_and_readiness(tmp_path):
    database_path = tmp_path / "api-health.db"
    with TestClient(create_app(database_path=database_path)) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/ready").json() == {"status": "ready"}


def test_project_list_and_detail_are_read_only(tmp_path):
    # Seed through a separate connection before TestClient starts the app.
    # The application owns and uses its SQLite connection in its worker thread.
    database_path = tmp_path / "api-projects.db"
    seed_database = Database(database_path)
    seed_database.initialize()
    ResearchProjectRepository(seed_database).add(ResearchProject(
        id="p-1",
        title="Research project",
        summary="A test project",
        domain="general",
        owner_id="director",
        scope="Test scope",
    ))
    seed_database.close()

    with TestClient(create_app(database_path=database_path)) as client:
        listed = client.get("/api/v1/projects")
        assert listed.status_code == 200
        assert listed.json()["returned"] == 1
        assert listed.json()["items"][0]["id"] == "p-1"

        detail = client.get("/api/v1/projects/p-1")
        assert detail.status_code == 200
        assert detail.json()["title"] == "Research project"

        missing = client.get("/api/v1/projects/missing")
        assert missing.status_code == 404



def test_portfolio_reports_persisted_status_counts_and_recent_projects(tmp_path):
    database_path = tmp_path / "api-portfolio.db"
    seed_database = Database(database_path)
    seed_database.initialize()
    repository = ResearchProjectRepository(seed_database)
    repository.add(ResearchProject(
        id="p-draft",
        title="Draft research",
        summary="Draft project",
        domain="general",
        owner_id="director",
        scope="Initial scope",
    ))
    repository.add(ResearchProject(
        id="p-planning",
        title="Planning research",
        summary="Planning project",
        domain="engineering",
        owner_id="director",
        scope="Planning scope",
        status=ResearchProjectStatus.PLANNING,
    ))
    seed_database.close()

    with TestClient(create_app(database_path=database_path)) as client:
        response = client.get("/api/v1/portfolio")
        assert response.status_code == 200
        portfolio = response.json()
        assert portfolio["total_projects"] == 2
        assert portfolio["status_counts"]["draft"] == 1
        assert portfolio["status_counts"]["planning"] == 1
        assert len(portfolio["recent_projects"]) == 2
        assert portfolio["recent_limit"] == 10



def test_project_report_uses_persisted_reporting_service(tmp_path):
    database_path = tmp_path / "api-project-report.db"
    seed_database = Database(database_path)
    seed_database.initialize()
    ResearchProjectRepository(seed_database).add(ResearchProject(
        id="p-report", title="Report project", summary="A reportable project",
        domain="general", owner_id="director", scope="Report scope",
    ))
    seed_database.close()

    with TestClient(create_app(database_path=database_path)) as client:
        response = client.get("/api/v1/projects/p-report/report")
        assert response.status_code == 200
        report = response.json()
        assert report["project_id"] == "p-report"
        assert report["linked_task_total"] == 0
        assert report["dataset_version_ids"] == []
        assert report["methodology_versions"] == []

        missing = client.get("/api/v1/projects/missing/report")
        assert missing.status_code == 404


def test_invalid_status_is_rejected(tmp_path):
    with TestClient(create_app(database_path=tmp_path / "api-invalid-status.db")) as client:
        response = client.get("/api/v1/projects?status=not-a-status")
        assert response.status_code == 422


def test_database_backed_routes_run_as_sync_endpoints_in_threadpool():
    app = create_app(database_path=":memory:")
    database_paths = {
        "/api/v1/projects",
        "/api/v1/portfolio",
        "/api/v1/projects/{project_id}/report",
        "/api/v1/projects/{project_id}",
    }
    routes = {
        route.path: route
        for route in app.routes
        if isinstance(route, APIRoute) and route.path in database_paths
    }
    assert set(routes) == database_paths
    assert all(not inspect.iscoroutinefunction(route.endpoint) for route in routes.values())
