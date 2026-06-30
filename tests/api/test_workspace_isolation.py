import pytest
from uuid import UUID
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from backend.app.models.workspace import Workspace, WorkspaceMembership, WorkspaceRole
from backend.app.models.project import Project

def test_workspace_authorized_access(client: TestClient):
    """Verifies that accessing projects within the authorized workspace succeeds."""
    response = client.get("/api/v1/projects")
    assert response.status_code == 200


def test_workspace_unauthorized_access(client: TestClient, db_session: Session):
    """Verifies that accessing resources with a workspace header the user does not belong to returns 403."""
    unauthorized_workspace_id = UUID("998f9d0c-a33f-7e04-8b65-68a529e79999")
    
    # Create the workspace in database but do NOT add membership for the mock user
    workspace = Workspace(
        id=unauthorized_workspace_id,
        organization_id=UUID("038f9d0c-a33f-7e04-8b65-68a529e71dfc"),
        name="Foreign Workspace"
    )
    db_session.add(workspace)
    db_session.commit()

    # Pass the foreign workspace ID in headers
    headers = {"x-workspace-id": str(unauthorized_workspace_id)}
    response = client.get("/api/v1/projects", headers=headers)
    assert response.status_code == 403
    data = response.json()
    assert "message" in data
    assert "workspace" in data["message"].lower()


def test_workspace_project_cross_isolation(client: TestClient, db_session: Session):
    """Verifies that projects created in Workspace A cannot be read or retrieved via Workspace B context."""
    workspace_a_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")
    workspace_b_id = UUID("088f9d0c-a33f-7e04-8b65-68a529e71df8")
    mock_user_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    mock_project_id = UUID("098f9d0c-a33f-7e04-8b65-68a529e71df9")

    # 1. Create Workspace B and assign user membership to both
    workspace_b = Workspace(
        id=workspace_b_id,
        organization_id=UUID("038f9d0c-a33f-7e04-8b65-68a529e71dfc"),
        name="Workspace B"
    )
    db_session.add(workspace_b)
    db_session.commit()

    membership_b = WorkspaceMembership(
        workspace_id=workspace_b_id,
        user_id=mock_user_id,
        role=WorkspaceRole.MEMBER
    )
    db_session.add(membership_b)
    
    # 2. Seed Project belonging to Workspace A
    project_a = Project(
        id=mock_project_id,
        user_id=mock_user_id,
        workspace_id=workspace_a_id,
        title="Project in A",
        script="Script text...",
        duration=10.0,
        aspect_ratio="9:16",
        style="cinematic"
    )
    db_session.add(project_a)
    db_session.commit()

    # 3. Request Project A details using Workspace B headers
    headers = {"x-workspace-id": str(workspace_b_id)}
    response = client.get(f"/api/v1/projects/{mock_project_id}", headers=headers)
    
    # Access should return 404 since the project does not exist within the scope of Workspace B
    assert response.status_code == 404
