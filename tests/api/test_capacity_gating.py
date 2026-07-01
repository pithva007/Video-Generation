import pytest
from uuid import UUID
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from backend.app.models.project import Project
from backend.app.models.job import WorkerCapacity, Job

def test_capacity_admission_operational(client: TestClient, db_session: Session):
    """Verifies that jobs are scheduled immediately when worker capacity is available."""
    mock_project_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    mock_user_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    mock_workspace_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")

    # Seed capacity configuration: 5 concurrent limits, 0 active
    capacity = WorkerCapacity(
        queue_name="queue.video_gen",
        max_concurrent_jobs=5,
        max_jobs_per_day=250,
        current_in_flight_count=0
    )
    db_session.add(capacity)

    project = Project(
        id=mock_project_id,
        user_id=mock_user_id,
        workspace_id=mock_workspace_id,
        title="Test Project",
        script="Script narration contents...",
        duration=15.0,
        aspect_ratio="9:16",
        style="cinematic"
    )
    db_session.add(project)
    db_session.commit()

    # Trigger job
    response = client.post("/api/v1/jobs", json={"project_id": str(mock_project_id)})
    assert response.status_code == 202
    data = response.json()
    assert data["status"] == "queued"
    
    # Check that in-flight count was incremented
    db_session.refresh(capacity)
    assert capacity.current_in_flight_count == 1

    # Check job record properties
    job = db_session.get(Job, UUID(data["job_id"]))
    assert job.queued_reason is None
    assert job.celery_task_id is not None


def test_capacity_admission_gated_when_saturated(client: TestClient, db_session: Session):
    """Verifies that jobs are held in queued state with capacity_limited reason when limits are reached."""
    mock_project_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    mock_user_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    mock_workspace_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")

    # Seed capacity configuration: 1 concurrent limits, 1 active (already saturated!)
    capacity = WorkerCapacity(
        queue_name="queue.video_gen",
        max_concurrent_jobs=1,
        max_jobs_per_day=250,
        current_in_flight_count=1
    )
    db_session.add(capacity)

    project = Project(
        id=mock_project_id,
        user_id=mock_user_id,
        workspace_id=mock_workspace_id,
        title="Test Project",
        script="Script narration contents...",
        duration=15.0,
        aspect_ratio="9:16",
        style="cinematic"
    )
    db_session.add(project)
    db_session.commit()

    # Trigger job
    response = client.post("/api/v1/jobs", json={"project_id": str(mock_project_id)})
    assert response.status_code == 202
    data = response.json()
    assert data["status"] == "queued"

    # Verify job record in database shows capacity_limited reason and did not allocate task ID
    job = db_session.get(Job, UUID(data["job_id"]))
    assert job.queued_reason == "capacity_limited"
    assert job.celery_task_id is None
    
    # In-flight count should remain at 1
    db_session.refresh(capacity)
    assert capacity.current_in_flight_count == 1
