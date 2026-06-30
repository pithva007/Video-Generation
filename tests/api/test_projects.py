from uuid import UUID
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from backend.app.models.project import Project

def test_create_project_endpoint(client: TestClient):
    payload = {
        "title": "Quantum Physics Explained",
        "script": "Quantum physics describes the behavior of matter and light on the atomic scale...",
        "duration": 45.0,
        "aspect_ratio": "9:16",
        "style": "cinematic"
    }
    response = client.post("/api/v1/projects", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["title"] == payload["title"]
    assert data["status"] == "DRAFT"
    assert "id" in data


def test_create_project_endpoint_validation_error(client: TestClient):
    payload = {
        "title": "",
        "script": "Short script",
        "duration": 45.0,
        "aspect_ratio": "invalid-ratio",
        "style": "cinematic"
    }
    response = client.post("/api/v1/projects", json=payload)
    # The validation exception handler returns 422
    assert response.status_code == 422
    data = response.json()
    assert data["error_code"] == "VALIDATION_ERROR"


def test_get_project_download_link(client: TestClient, db_session: Session):
    mock_project_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    mock_user_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    mock_workspace_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")
    
    project = Project(
        id=mock_project_id,
        user_id=mock_user_id,
        workspace_id=mock_workspace_id,
        title="Test Project",
        script="Script details...",
        duration=30.0,
        aspect_ratio="9:16",
        style="cinematic",
        status="RENDERED"
    )
    db_session.add(project)
    db_session.commit()

    response = client.get(f"/api/v1/projects/{mock_project_id}/download")
    assert response.status_code == 200
    data = response.json()
    assert "download_url" in data
    assert "expires_at" in data
