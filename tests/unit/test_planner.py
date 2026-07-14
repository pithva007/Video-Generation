import pytest
import json
from uuid import UUID
from unittest.mock import MagicMock, AsyncMock, patch
from sqlalchemy.orm import Session
from backend.app.models.job import Job, JobStatus
from backend.app.models.project import Project, Scene, ScenePrompt, ResearchArtifact, CostLedger, ArtifactType, SourceType, LicenseStatus
from backend.app.services.planner import PlannerService
from backend.app.providers import LLMCompletionResponse
from backend.app.exceptions.custom_exceptions import ValidationError

@pytest.fixture
def mock_llm():
    return AsyncMock()


@pytest.fixture(autouse=True)
def _refine_scene_prompts_on():
    """These tests exercise the per-scene visual-prompt REFINEMENT path, which
    is opt-in (PLANNER_REFINE_SCENE_PROMPTS, default off to save tokens). Pin
    it on here; the default single-call path has its own dedicated test below.

    Asset decomposition is pinned OFF for the same reason in reverse: it adds one
    more LLM call to the sequence, and these tests assert against an exact list of
    mocked responses. It is a separate stage with its own suite
    (tests/unit/test_asset_decomposer.py), so letting it consume a response here
    would only obscure what these tests are actually checking."""
    from backend.app.core.config import settings
    with patch.object(settings, "PLANNER_REFINE_SCENE_PROMPTS", True), \
         patch.object(settings, "ASSET_DECOMPOSITION_ENABLED", False):
        yield


@pytest.mark.asyncio
async def test_planner_service_happy_path(db_session: Session, mock_llm):
    # 1. Setup mock job, project, and research artifacts
    job_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    project_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfb")
    workspace_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")

    job = Job(id=job_id, project_id=project_id, workspace_id=workspace_id, status=JobStatus.RESEARCH_COMPLETE)
    project = Project(
        id=project_id, user_id=job_id, workspace_id=workspace_id, 
        title="Cricket Match", script="Indian team won in 2026.", 
        duration=10.0, aspect_ratio="9:16", style="cinematic"
    )
    
    # Factual grounding artifact in DB
    artifact = ResearchArtifact(
        id=UUID("038f9d0c-a33f-7e04-8b65-68a529e71dfa"),
        job_id=job_id,
        artifact_type=ArtifactType.STATISTIC,
        source_url="https://cricket.com/stats",
        source_type=SourceType.WEB_SCRAPED,
        license_status=LicenseStatus.UNKNOWN,
        content_hash="abc"
    )
    db_session.add(job)
    db_session.add(project)
    db_session.add(artifact)
    db_session.commit()

    # 2. Mock LLM returns
    mock_llm.complete.side_effect = [
        # Main Planner completion (JSON breakdown of script)
        LLMCompletionResponse(
            content=json.dumps({
                "scenes": [
                    {
                        "scene_index": 0,
                        "scene_type": "hook",
                        "script_excerpt": "Indian team won",
                        "narration_text": "Indian team won in 2026.",
                        "visual_description": "Virat Kohli holding a trophy.",
                        "duration_seconds": 10.0,
                        "subtitle_overlay": "Indian victory!"
                    }
                ]
            }),
            raw_response={}, prompt_tokens=100, completion_tokens=50, latency_seconds=0.1
        ),
        # Scene Prompt completion
        LLMCompletionResponse(
            content=json.dumps({
                "visual_prompt": "Cinematic visual of trophy victory",
                "camera_notes": "Slow zoom in",
                "style_notes": "Warm lighting",
                "linked_artifact_ids": [str(artifact.id)]
            }),
            raw_response={}, prompt_tokens=80, completion_tokens=20, latency_seconds=0.05
        )
    ]

    service = PlannerService(db_session, mock_llm)
    scenes = await service.plan_and_persist_scenes(str(job_id))

    # Assertions
    assert len(scenes) == 1
    assert scenes[0].scene_index == 0
    assert scenes[0].duration_seconds == 10.0
    
    # Assert DB persists
    db_scene = db_session.query(Scene).filter_by(job_id=job_id).first()
    assert db_scene is not None
    assert db_scene.scene_prompt is not None
    assert db_scene.scene_prompt.visual_prompt == "Cinematic visual of trophy victory"
    assert len(db_scene.scene_prompt.research_artifacts) == 1
    assert db_scene.scene_prompt.research_artifacts[0].id == artifact.id

    # Check job state updated to planning_complete
    db_session.refresh(job)
    assert job.status == JobStatus.PLANNING_COMPLETE

    # Verify cost ledger entry generated
    ledgers = db_session.query(CostLedger).filter_by(job_id=job_id).all()
    assert len(ledgers) == 2


@pytest.mark.asyncio
async def test_planner_default_skips_per_scene_refinement(db_session: Session, mock_llm):
    """Default (PLANNER_REFINE_SCENE_PROMPTS off): exactly ONE planning LLM
    call for the breakdown, no per-scene refinement call — the token saving —
    and the ScenePrompt is built straight from the breakdown's
    visual_description."""
    from backend.app.core.config import settings

    job_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71d10")
    project_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71d11")
    job = Job(id=job_id, project_id=project_id, workspace_id=UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb"), status=JobStatus.RESEARCH_COMPLETE)
    project = Project(id=project_id, user_id=job_id, workspace_id=UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb"),
                      title="Bees", script="Bees are amazing.", duration=6.0, aspect_ratio="9:16", style="cinematic")
    db_session.add_all([job, project])
    db_session.commit()

    mock_llm.complete.side_effect = [
        LLMCompletionResponse(
            content=json.dumps({"scenes": [
                {"scene_index": 0, "scene_type": "hook", "script_excerpt": "x",
                 "narration_text": "Bees dance.", "visual_description": "A macro shot of a dancing bee.",
                 "duration_seconds": 6.0, "subtitle_overlay": "Bees dance"}
            ]}),
            raw_response={}, prompt_tokens=100, completion_tokens=50, latency_seconds=0.1
        ),
    ]

    # Decomposition is a separate concern with its own tests; switch it off here so this
    # test keeps asserting exactly what it was written to assert — that the PER-SCENE
    # refinement path stays off, i.e. planning does not degrade into 1+N calls.
    with patch.object(settings, "PLANNER_REFINE_SCENE_PROMPTS", False), \
         patch.object(settings, "ASSET_DECOMPOSITION_ENABLED", False):
        service = PlannerService(db_session, mock_llm)
        scenes = await service.plan_and_persist_scenes(str(job_id))

    assert len(scenes) == 1
    # only the breakdown call was made — no per-scene refinement
    assert mock_llm.complete.await_count == 1
    db_scene = db_session.query(Scene).filter_by(job_id=job_id).first()
    assert db_scene.scene_prompt.visual_prompt == "A macro shot of a dancing bee."
    db_session.refresh(job)
    assert job.status == JobStatus.PLANNING_COMPLETE


@pytest.mark.asyncio
async def test_planner_service_malformed_retry(db_session: Session, mock_llm):
    job_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    project_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfb")
    workspace_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")

    job = Job(id=job_id, project_id=project_id, workspace_id=workspace_id, status=JobStatus.RESEARCH_COMPLETE)
    project = Project(id=project_id, user_id=job_id, workspace_id=workspace_id, title="Test", script="Test.", duration=5.0, aspect_ratio="9:16", style="cinematic")
    db_session.add(job)
    db_session.add(project)
    db_session.commit()

    # 1st call: malformed JSON. 2nd call: valid JSON. 3rd call: ScenePrompt
    mock_llm.complete.side_effect = [
        LLMCompletionResponse(content="not-json-payload", raw_response={}, prompt_tokens=10, completion_tokens=10, latency_seconds=0.01),
        LLMCompletionResponse(
            content=json.dumps({
                "scenes": [
                    {
                        "scene_index": 0,
                        "scene_type": "hook",
                        "script_excerpt": "Test",
                        "narration_text": "Test narration.",
                        "visual_description": "General action",
                        "duration_seconds": 5.0,
                        "subtitle_overlay": "overlay"
                    }
                ]
            }),
            raw_response={}, prompt_tokens=50, completion_tokens=30, latency_seconds=0.01
        ),
        LLMCompletionResponse(
            content=json.dumps({
                "visual_prompt": "prompt details",
                "camera_notes": "",
                "style_notes": "",
                "linked_artifact_ids": []
            }),
            raw_response={}, prompt_tokens=20, completion_tokens=10, latency_seconds=0.01
        )
    ]

    service = PlannerService(db_session, mock_llm)
    scenes = await service.plan_and_persist_scenes(str(job_id))
    assert len(scenes) == 1
    assert scenes[0].duration_seconds == 5.0


@pytest.mark.asyncio
async def test_planner_service_duration_tolerance_failure(db_session: Session, mock_llm):
    job_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    project_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfb")
    workspace_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")

    job = Job(id=job_id, project_id=project_id, workspace_id=workspace_id, status=JobStatus.RESEARCH_COMPLETE)
    # Target duration is 10.0 seconds
    project = Project(id=project_id, user_id=job_id, workspace_id=workspace_id, title="Test", script="Test.", duration=10.0, aspect_ratio="9:16", style="cinematic")
    db_session.add(job)
    db_session.add(project)
    db_session.commit()

    # LLM returns total planned duration = 50.0 seconds (exceeding tolerance of ± 2.0s)
    mock_llm.complete.return_value = LLMCompletionResponse(
        content=json.dumps({
            "scenes": [
                {
                    "scene_index": 0,
                    "scene_type": "hook",
                    "script_excerpt": "Test",
                    "narration_text": "Test narration.",
                    "visual_description": "action",
                    "duration_seconds": 50.0,
                    "subtitle_overlay": "overlay"
                }
            ]
        }),
        raw_response={}, prompt_tokens=10, completion_tokens=10, latency_seconds=0.01
    )

    service = PlannerService(db_session, mock_llm)
    with pytest.raises(ValidationError) as excinfo:
        await service.plan_and_persist_scenes(str(job_id))
    assert "exceeds target" in str(excinfo.value)


@pytest.mark.asyncio
async def test_planner_service_grounding_missing_citation(db_session: Session, mock_llm):
    job_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    project_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfb")
    workspace_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")

    job = Job(id=job_id, project_id=project_id, workspace_id=workspace_id, status=JobStatus.RESEARCH_COMPLETE)
    # Narration text contains statistics ("100% success rate")
    project = Project(id=project_id, user_id=job_id, workspace_id=workspace_id, title="Stats", script="100 percent.", duration=10.0, aspect_ratio="9:16", style="cinematic")
    
    artifact = ResearchArtifact(
        id=UUID("038f9d0c-a33f-7e04-8b65-68a529e71dfa"),
        job_id=job_id,
        artifact_type=ArtifactType.STATISTIC,
        source_url="https://cricket.com/stats",
        source_type=SourceType.WEB_SCRAPED,
        license_status=LicenseStatus.UNKNOWN,
        content_hash="abc"
    )
    db_session.add(job)
    db_session.add(project)
    db_session.add(artifact)
    db_session.commit()

    mock_llm.complete.side_effect = [
        # Breakdown
        LLMCompletionResponse(
            content=json.dumps({
                "scenes": [
                    {
                        "scene_index": 0,
                        "scene_type": "hook",
                        "script_excerpt": "stats",
                        "narration_text": "India had a 100% success rate.",
                        "visual_description": "action details",
                        "duration_seconds": 10.0,
                        "subtitle_overlay": "overlay"
                    }
                ]
            }),
            raw_response={}, prompt_tokens=50, completion_tokens=30, latency_seconds=0.01
        ),
        # Prompt makes factual stats assertion but returns empty linked_artifact_ids!
        LLMCompletionResponse(
            content=json.dumps({
                "visual_prompt": "details",
                "camera_notes": "",
                "style_notes": "",
                "linked_artifact_ids": [] # Fail: empty linked ids when stats are present!
            }),
            raw_response={}, prompt_tokens=20, completion_tokens=10, latency_seconds=0.01
        )
    ]

    service = PlannerService(db_session, mock_llm)
    with pytest.raises(ValidationError) as excinfo:
        await service.plan_and_persist_scenes(str(job_id))
    assert "factual or statistical assertions but does not link" in str(excinfo.value)
