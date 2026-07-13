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


def _seed_project(client: TestClient) -> str:
    """Creates a project through the API and returns its id."""
    res = client.post("/api/v1/projects", json={
        "title": "A hook that worked",
        "script": "This variation actually held attention to the end.",
        "duration": 30.0,
        "aspect_ratio": "9:16",
        "style": "cinematic",
    })
    assert res.status_code == 201
    return res.json()["id"]


def test_promote_endpoint_queues_a_premium_rerender(client: TestClient):
    """The draft-cheap/promote-winners flow, end to end through the API."""
    from unittest.mock import MagicMock, patch
    from backend.app.core.config import settings

    project_id = _seed_project(client)

    chain = MagicMock()
    chain.apply_async.return_value = MagicMock(id="task-1")

    with patch("backend.app.workers.orchestrator.build_pipeline_chain", return_value=chain), \
         patch.object(settings, "I2V_PROVIDER", "replicate"), \
         patch.object(settings, "REPLICATE_I2V_COST_PER_CLIP", 0.25), \
         patch.object(settings, "IMAGE_PROVIDER", "pollinations"), \
         patch.object(settings, "TTS_PROVIDER", "kokoro_local"), \
         patch.object(settings, "DAILY_SPEND_CAP_USD", 100.0):
        res = client.post(f"/api/v1/projects/{project_id}/promote", json={"lane": "i2v"})

    assert res.status_code == 202
    body = res.json()
    assert body["lane"] == "i2v"
    # The caller is told what it will cost BEFORE the render runs: 6 scenes x $0.25.
    assert body["projected_cost_usd"] == 1.5
    assert body["job_id"]


def test_promote_over_budget_is_rejected_with_402(client: TestClient):
    """A promotion that would breach the cap must be refused, not silently billed."""
    from unittest.mock import MagicMock, patch
    from backend.app.core.config import settings

    project_id = _seed_project(client)

    chain = MagicMock()
    chain.apply_async.return_value = MagicMock(id="task-2")

    with patch("backend.app.workers.orchestrator.build_pipeline_chain", return_value=chain), \
         patch.object(settings, "I2V_PROVIDER", "replicate"), \
         patch.object(settings, "REPLICATE_I2V_COST_PER_CLIP", 0.25), \
         patch.object(settings, "IMAGE_PROVIDER", "pollinations"), \
         patch.object(settings, "TTS_PROVIDER", "kokoro_local"), \
         patch.object(settings, "DAILY_SPEND_CAP_USD", 0.50):  # cheaper than one video
        res = client.post(f"/api/v1/projects/{project_id}/promote", json={"lane": "i2v"})

    assert res.status_code == 402, "over-budget promotion must map to Payment Required"


def test_promote_to_a_free_lane_is_rejected(client: TestClient):
    project_id = _seed_project(client)
    res = client.post(f"/api/v1/projects/{project_id}/promote", json={"lane": "motion"})
    assert res.status_code == 422
