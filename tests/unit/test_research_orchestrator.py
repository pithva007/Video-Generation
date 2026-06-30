import pytest
import json
from decimal import Decimal
from uuid import UUID
from datetime import datetime, timezone
from unittest.mock import MagicMock, AsyncMock, patch
from sqlalchemy.orm import Session
from backend.app.models.job import Job, JobStatus, JobStatusHistory
from backend.app.models.project import Project, ResearchArtifact, CostLedger, ArtifactType, SourceType, LicenseStatus
from backend.app.services.research_orchestrator import ResearchOrchestrator
from backend.app.providers import LLMCompletionResponse, ResearchResponse, ResearchItem, AssetSourceResponse, AssetSourceItem
from backend.app.exceptions.custom_exceptions import ExternalServiceError
from backend.app.core.redis import redis_manager

@pytest.fixture(autouse=True)
def clean_redis():
    """Wipes redis cache between test runs."""
    redis_manager.client.flushall()
    yield
    redis_manager.client.flushall()


@pytest.fixture
def mock_providers():
    llm = AsyncMock()
    research = AsyncMock()
    asset_source = AsyncMock()
    return llm, research, asset_source


@pytest.mark.asyncio
async def test_research_orchestrator_cache_miss_flow(db_session: Session, mock_providers):
    llm, research, asset_source = mock_providers
    
    # 1. Setup mock job/project
    job_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    project_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfb")
    workspace_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")

    # In the queue worker, the incoming job state is always QUEUED
    job = Job(id=job_id, project_id=project_id, workspace_id=workspace_id, status=JobStatus.QUEUED)
    project = Project(id=project_id, user_id=job_id, workspace_id=workspace_id, title="Quantum Computing", script="Learn quantum mechanics.", duration=30.0, aspect_ratio="9:16", style="cinematic")
    db_session.add(job)
    db_session.add(project)
    db_session.commit()

    # 2. Setup mock LLM/Search/Stock responses
    # A. Keyword extraction response
    llm.complete.side_effect = [
        # Keywords
        LLMCompletionResponse(
            content='{"keywords": ["quantum", "mechanics"]}',
            raw_response={}, prompt_tokens=100, completion_tokens=10, latency_seconds=0.1
        ),
        # Queries
        LLMCompletionResponse(
            content='{"queries": ["quantum mechanics basics", "learn computing"]}',
            raw_response={}, prompt_tokens=150, completion_tokens=20, latency_seconds=0.1
        ),
        # Facts
        LLMCompletionResponse(
            content='{"facts": [{"content": "Quantum computers use qubits.", "source_url": "https://wikipedia.org/qubit", "artifact_type": "fact"}]}',
            raw_response={}, prompt_tokens=200, completion_tokens=40, latency_seconds=0.1
        )
    ]

    # B. Web Search response
    research.perform_research.return_value = ResearchResponse(
        results=[
            ResearchItem(title="Qubit guide", url="https://wikipedia.org/qubit", content="Qubits represent superposition.", score=0.99)
        ],
        latency_seconds=0.2
    )

    # C. Stock media response
    asset_source.find_assets.return_value = AssetSourceResponse(
        assets=[
            AssetSourceItem(title="Quantum circuit design", url="https://pexels.com/quantum.jpg", asset_type="image", source_url="https://pexels.com/page1", license_status="licensed", width=1920, height=1080)
        ],
        latency_seconds=0.2
    )

    orchestrator = ResearchOrchestrator(db_session, llm, research, asset_source)

    # Execute
    artifacts = await orchestrator.run_research(str(job_id))

    # Assertions
    assert len(artifacts) == 2
    assert artifacts[0].artifact_type == ArtifactType.FACT
    assert artifacts[0].source_url == "https://wikipedia.org/qubit"
    assert artifacts[1].artifact_type == ArtifactType.IMAGE
    assert artifacts[1].source_url == "https://pexels.com/quantum.jpg"
    assert artifacts[1].license_status == LicenseStatus.LICENSED

    # Assert job status updated
    db_session.refresh(job)
    assert job.status == JobStatus.RESEARCH_COMPLETE

    # Assert cost ledger was written for each call (5 entries: 3 LLM, 1 Search, 1 Stock)
    ledgers = db_session.query(CostLedger).filter_by(job_id=job_id).all()
    assert len(ledgers) == 5
    assert sum(float(l.estimated_cost) for l in ledgers) > 0.0


@pytest.mark.asyncio
async def test_research_orchestrator_cache_hit_flow(db_session: Session, mock_providers):
    llm, research, asset_source = mock_providers
    
    # Setup mock jobs
    job1_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    job2_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71df9")
    project_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfb")
    workspace_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")

    job1 = Job(id=job1_id, project_id=project_id, workspace_id=workspace_id, status=JobStatus.QUEUED)
    job2 = Job(id=job2_id, project_id=project_id, workspace_id=workspace_id, status=JobStatus.QUEUED)
    project = Project(id=project_id, user_id=job1_id, workspace_id=workspace_id, title="Superposition", script="Superposition details.", duration=15.0, aspect_ratio="9:16", style="cinematic")
    db_session.add(job1)
    db_session.add(job2)
    db_session.add(project)
    db_session.commit()

    orchestrator = ResearchOrchestrator(db_session, llm, research, asset_source)

    # Pre-populate cache directly by running job1 first
    llm.complete.side_effect = [
        LLMCompletionResponse(content='{"keywords": ["superposition"]}', raw_response={}, prompt_tokens=50, completion_tokens=10, latency_seconds=0.01),
        LLMCompletionResponse(content='{"queries": ["superposition physics"]}', raw_response={}, prompt_tokens=50, completion_tokens=10, latency_seconds=0.01),
        LLMCompletionResponse(content='{"facts": [{"content": "Superposition fact.", "source_url": "https://wiki.org/superposition", "artifact_type": "fact"}]}', raw_response={}, prompt_tokens=50, completion_tokens=10, latency_seconds=0.01)
    ]
    research.perform_research.return_value = ResearchResponse(results=[ResearchItem(title="Wiki", url="https://wiki.org/superposition", content="Text", score=0.9)], latency_seconds=0.01)
    asset_source.find_assets.return_value = AssetSourceResponse(assets=[AssetSourceItem(title="Img", url="https://stock.com/super.jpg", asset_type="image", source_url="https://stock.com", license_status="licensed", width=800, height=600)], latency_seconds=0.01)

    # Run first job (cache miss, populates cache)
    await orchestrator.run_research(str(job1_id))

    # Reset mocks to verify no calls are made for the second job
    llm.complete.reset_mock()
    llm.complete.side_effect = None
    research.perform_research.reset_mock()
    asset_source.find_assets.reset_mock()

    # Re-mock LLM ONLY for the keyword/topic hash extraction of Job 2
    llm.complete.return_value = LLMCompletionResponse(
        content='{"keywords": ["superposition"]}',
        raw_response={}, prompt_tokens=50, completion_tokens=10, latency_seconds=0.01
    )

    # Run second job (hits cache!)
    artifacts = await orchestrator.run_research(str(job2_id))

    # Verify no search or stock API calls were made
    research.perform_research.assert_not_called()
    asset_source.find_assets.assert_not_called()

    # Per-job artifacts should still be written (2 rows in DB for job 2)
    assert len(artifacts) == 2
    assert artifacts[0].job_id == job2_id
    assert artifacts[0].artifact_type == ArtifactType.FACT
    assert artifacts[1].job_id == job2_id
    assert artifacts[1].artifact_type == ArtifactType.IMAGE

    # Check zero cost ledger logged for job 2 cache reuse
    job2_ledgers = db_session.query(CostLedger).filter_by(job_id=job2_id).all()
    # 2 ledgers: 1 for keyword LLM extraction, 1 for cache reuse zero-cost entry
    assert len(job2_ledgers) == 2
    zero_cost_entry = [l for l in job2_ledgers if l.estimated_cost == Decimal("0.0000")]
    assert len(zero_cost_entry) == 1


@pytest.mark.asyncio
async def test_research_orchestrator_failure_recovery(db_session: Session, mock_providers):
    llm, research, asset_source = mock_providers
    
    job_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    project_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfb")
    workspace_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")

    job = Job(id=job_id, project_id=project_id, workspace_id=workspace_id, status=JobStatus.QUEUED)
    project = Project(id=project_id, user_id=job_id, workspace_id=workspace_id, title="Failure Test", script="Failure script.", duration=10.0, aspect_ratio="9:16", style="cinematic")
    db_session.add(job)
    db_session.add(project)
    db_session.commit()

    # Simulate Tavily API failure
    llm.complete.return_value = LLMCompletionResponse(
        content='{"keywords": ["fail"], "queries": ["fail query"]}',
        raw_response={}, prompt_tokens=10, completion_tokens=10, latency_seconds=0.01
    )
    research.perform_research.side_effect = ExternalServiceError("Tavily API timeout.")

    orchestrator = ResearchOrchestrator(db_session, llm, research, asset_source)

    with pytest.raises(ExternalServiceError):
        await orchestrator.run_research(str(job_id))

    # Assert job state transitions to failed
    db_session.refresh(job)
    assert job.status == JobStatus.FAILED
    assert job.failure_stage == "researching"
    assert "Tavily API timeout" in job.failure_reason
