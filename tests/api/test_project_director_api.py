from fastapi.testclient import TestClient

from dvbaros.api.app import create_app
from dvbaros.domain.research_project import ResearchProject
from dvbaros.persistence.research_project_repository import ResearchProjectRepository


def test_health_and_readiness():
    with TestClient(create_app(database_path=":memory:")) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/ready").json() == {"status": "ready"}


def test_project_list_and_detail_are_read_only():
    app = create_app(database_path=":memory:")
    with TestClient(app) as client:
        repository = app.state.project_repository
        repository.add(ResearchProject(
            id="p-1",
            title="Research project",
            summary="A test project",
            domain="general",
            owner_id="director",
            scope="Test scope",
        ))
        listed = client.get("/api/v1/projects")
        assert listed.status_code == 200
        assert listed.json()["returned"] == 1
        assert listed.json()["items"][0]["id"] == "p-1"

        detail = client.get("/api/v1/projects/p-1")
        assert detail.status_code == 200
        assert detail.json()["title"] == "Research project"

        missing = client.get("/api/v1/projects/missing")
        assert missing.status_code == 404


def test_invalid_status_is_rejected():
    with TestClient(create_app(database_path=":memory:")) as client:
        response = client.get("/api/v1/projects?status=not-a-status")
        assert response.status_code == 422
