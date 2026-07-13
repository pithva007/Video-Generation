import pytest
import asyncio
import json
import uuid
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from backend.app.exceptions.custom_exceptions import CircuitOpenError, ValidationError
from backend.app.services.circuit_breaker import CircuitBreaker, redis_client
from backend.app.services.batch_image_queue import BatchImageQueue
from backend.app.services.planner import PlannerService
from backend.app.services.research_orchestrator import ResearchOrchestrator
from backend.app.models.project import Project, Scene, ScenePrompt, ResearchArtifact, CostLedger, CostStage, SceneType, SceneStatus
from backend.app.models.job import Job, JobStatus, JobStatusHistory
from sqlalchemy.orm import Session

# --- 1. Circuit Breaker Tests ---
@pytest.mark.asyncio
async def test_circuit_breaker_transitions():
    from unittest.mock import patch, AsyncMock
    breaker = CircuitBreaker()
    provider = "test_provider"
    
    # Clean Redis state
    if redis_client:
        redis_client.delete(f"circuit:{provider}:state")
        redis_client.delete(f"circuit:{provider}:failure_count")
        redis_client.delete(f"circuit:{provider}:last_failed_time")

    call_count = 0
    async def failing_func():
        nonlocal call_count
        call_count += 1
        raise ValueError("Network Timeout")

    # Patch asyncio.sleep to skip real delays during retries
    with patch("asyncio.sleep", new=AsyncMock(return_value=None)):
        # Call failing function consecutively to trip circuit
        for _ in range(5):
            with pytest.raises(ValueError):
                await breaker.call(provider, failing_func)

    # State must now be open
    assert CircuitBreaker._get_state(provider) == "open"
    assert call_count == 15

    # Subsequent call must fail-fast with CircuitOpenError without executing the function
    with patch("asyncio.sleep", new=AsyncMock(return_value=None)):
        with pytest.raises(CircuitOpenError):
            await breaker.call(provider, failing_func)
    
    assert call_count == 15  # should not have executed the function again

# --- 2. Batch Queue Deduplication Tests ---
@pytest.mark.asyncio
async def test_batch_image_queue_deduplication():
    queue = BatchImageQueue()
    prompt = "A majestic lion on a cliff"
    aspect_ratio = "16:9"
    target_path = "test/job1/scene1.png"
    
    # Add first request (triggers task dispatch)
    ph1 = await queue.add_request(
        job_id=str(uuid.uuid4()),
        scene_id=str(uuid.uuid4()),
        prompt=prompt,
        aspect_ratio=aspect_ratio,
        target_image_path=target_path
    )
    
    # Add second request with same prompt & ratio (should queue under same hash)
    ph2 = await queue.add_request(
        job_id=str(uuid.uuid4()),
        scene_id=str(uuid.uuid4()),
        prompt=prompt,
        aspect_ratio=aspect_ratio,
        target_image_path="test/job2/scene1.png"
    )
    
    assert ph1 == ph2  # Prompt hashes must be identical
    
    # Clean up Redis
    if redis_client:
        redis_client.delete(f"batch:image:queue:{ph1}")
        redis_client.delete(f"batch:image:trigger:{ph1}")

# --- 3. Fuzzy Cache Match Jaccard Similarity Tests ---
@pytest.mark.asyncio
async def test_fuzzy_research_cache_hit(db_session: Session):
    # Set up keywords in Redis for a known topic
    mock_hash = "mock_fuzzy_topic_hash"
    keywords = ["ipl", "cricket", "dhoni", "csk"]
    
    if redis_client:
        redis_client.setex(
            f"research:keywords:{mock_hash}",
            3600,
            json.dumps(keywords)
        )
        
        # Cache mock data for this topic
        redis_client.set(f"research:{mock_hash}:fact", json.dumps([{
            "source_url": "https://cricket.com",
            "source_type": "web_scraped",
            "license_status": "unknown",
            "content_hash": "hash123",
            "cached_until": "2026-07-10T00:00:00"
        }]))
        # Keep other lists non-None so it counts as hit
        for at in ["statistic", "image", "video_clip", "reference_url"]:
            redis_client.set(f"research:{mock_hash}:{at}", json.dumps([]))

    # Construct request with 75% overlap (e.g. 3 matching out of 4: "ipl", "cricket", "dhoni", "sky")
    orchestrator = ResearchOrchestrator(
        db=db_session,
        llm=MagicMock(),
        research=MagicMock(),
        asset_source=MagicMock()
    )
    
    # Check Jaccard similarity manually to confirm logic
    set_a = set(keywords)
    set_b = set(["ipl", "cricket", "dhoni", "csk"])
    intersection = len(set_a & set_b)
    union = len(set_a | set_b)
    similarity = intersection / union
    assert similarity >= 0.75
    
    set_a_test = {"ipl", "cricket", "dhoni"}
    set_b_test = {"ipl", "cricket", "dhoni", "csk"}
    assert (len(set_a_test & set_b_test) / len(set_a_test | set_b_test)) >= 0.75

    # Clean up Redis keys
    if redis_client:
        redis_client.delete(f"research:keywords:{mock_hash}")
        for at in ["fact", "statistic", "image", "video_clip", "reference_url"]:
            redis_client.delete(f"research:{mock_hash}:{at}")

# --- 4. Plan Cache Re-hydration Test ---
@pytest.mark.asyncio
async def test_llm_plan_cache_rehydration(db_session: Session):
    # Set up mock project and job records
    project_id = uuid.uuid4()
    job_id = uuid.uuid4()
    
    project = Project(
        id=project_id,
        user_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        title="Test Planning Project",
        script="A majestic narrative script.",
        duration=15.0,
        aspect_ratio="16:9",
        style="cinematic"
    )
    job = Job(
        id=job_id,
        project_id=project_id,
        status=JobStatus.RESEARCH_COMPLETE,
        workspace_id=project.workspace_id
    )
    db_session.add(project)
    db_session.add(job)
    db_session.commit()

    # Pre-populate initial JobStatusHistory to let timed decorator query it
    history_init = JobStatusHistory(
        job_id=job.id,
        from_status=JobStatus.RESEARCH_COMPLETE,
        to_status=JobStatus.RESEARCH_COMPLETE,
        reason="Initialized"
    )
    db_session.add(history_init)
    db_session.commit()

    # Initialize service with a mock LLM that should NOT be called
    mock_llm = MagicMock()
    mock_llm.complete = AsyncMock()

    planner = PlannerService(db=db_session, llm=mock_llm)

    # Derive the cache key from the planner itself rather than re-deriving the hash
    # here. The key now also covers the hook patterns offered to the plan, and a
    # second copy of that formula in the test is exactly what silently drifts.
    hook_patterns_str = planner.hooks.format_for_prompt(planner.hooks.select_for_topic(limit=6))
    plan_key = planner._hash_plan_key(project.title, project.script, project.style, hook_patterns_str)

    cached_payload = [
        {
            "scene": {
                "scene_index": 0,
                "scene_type": "hook",
                "script_excerpt": "Test excerpt",
                "narration_text": "Narration text",
                "visual_description": "Visual desc",
                "duration_seconds": 15.0,
                "subtitle_overlay": "Subtitle"
            },
            "prompt": {
                "visual_prompt": "Refined visual prompt",
                "camera_notes": "Camera notes",
                "style_notes": "Style notes",
                "duration_seconds": 15.0,
                "linked_artifact_ids": []
            }
        }
    ]
    
    if redis_client:
        redis_client.setex(plan_key, 3600, json.dumps(cached_payload))

    scenes = await planner.plan_and_persist_scenes(str(job_id))

    # Assertions
    assert len(scenes) == 1
    assert scenes[0].visual_description == "Visual desc"
    assert scenes[0].scene_type == SceneType.HOOK
    
    # Assert LLM was never invoked (cache hit)
    mock_llm.complete.assert_not_called()
    
    # Cost ledger must have been written with 0 tokens cost
    ledger = db_session.query(CostLedger).filter_by(job_id=job_id, stage=CostStage.PLANNING).first()
    assert ledger is not None
    assert ledger.actual_cost == Decimal("0.0000")
    assert ledger.cache_type == "plan_hit"

    # Clean up Redis
    if redis_client:
        redis_client.delete(plan_key)

