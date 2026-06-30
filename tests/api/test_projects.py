from fastapi.testclient import TestClient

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
    assert response.status_code == 422


def test_get_project_download_link(client: TestClient):
    project_id = "018f9d0c-a33f-7e04-8b65-68a529e71dfa"
    response = client.get(f"/api/v1/projects/{project_id}/download")
    assert response.status_code == 200
    data = response.json()
    assert "download_url" in data
    assert "expires_at" in data
