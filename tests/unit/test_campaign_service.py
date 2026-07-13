"""Unit coverage for the Phase B campaign fan-out layer:
services/campaign_service.py + workers/campaign_tasks.py.

The LLM is mocked at the LLMProvider interface; prompt files, JSON tolerance,
identity-kit persistence, capacity gating and the FAILED bookkeeping paths are
exercised for real against the test database.
"""
import json
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import ExternalServiceError, NotFoundError, ValidationError
from backend.app.models.campaign import Campaign, CampaignStatus, IdentityKit
from backend.app.models.job import Job, JobStatus
from backend.app.models.project import Project
from backend.app.models.user import User
from backend.app.models.workspace import Organization, Workspace
from backend.app.providers.llm import LLMCompletionResponse
from backend.app.schemas.campaign import CampaignCreate, IdentityCreate
from backend.app.services.campaign_service import CampaignService, _extract_json, _load_prompt


def _llm_reply(content: str) -> LLMCompletionResponse:
    return LLMCompletionResponse(
        content=content, raw_response={}, prompt_tokens=10, completion_tokens=20, latency_seconds=0.1
    )


def _mock_llm(*replies):
    llm = MagicMock()
    llm.complete = AsyncMock(side_effect=[_llm_reply(r) for r in replies])
    return llm


@pytest.fixture
def seeded_workspace(db_session: Session):
    org = Organization(id=uuid4(), name="Org")
    ws = Workspace(id=uuid4(), organization_id=org.id, name="WS")
    user = User(id=uuid4(), email=f"{uuid4()}@t.dev", hashed_password="x", is_active=True)
    db_session.add_all([org, ws, user])
    db_session.commit()
    return ws, user


def _campaign_payload(**overrides) -> CampaignCreate:
    defaults = dict(topic="3 amazing facts about honey bees", variation_count=3,
                    duration=15.0, aspect_ratio="9:16", style="cinematic", lane="motion")
    defaults.update(overrides)
    return CampaignCreate(**defaults)


def _seed_campaign(db_session, ws, user, **overrides) -> Campaign:
    fields = dict(workspace_id=ws.id, user_id=user.id, topic="honey bees",
                  variation_count=2, duration=15.0, aspect_ratio="9:16",
                  style="cinematic", lane="motion", status=CampaignStatus.CREATED.value)
    fields.update(overrides)
    campaign = Campaign(**fields)
    db_session.add(campaign)
    db_session.commit()
    return campaign


# --------------------------------------------------------------------------
# prompt loading + JSON tolerance helpers
# --------------------------------------------------------------------------

def test_load_prompt_returns_system_and_user_sections():
    sys_p, user_p = _load_prompt("identity_prompt.md", "IDENTITY_SYSTEM_PROMPT")
    assert sys_p and user_p
    assert "{topic}" in user_p


def test_load_prompt_missing_file_and_section():
    with pytest.raises(ValidationError, match="not found"):
        _load_prompt("no_such_prompt.md", "ANY")
    with pytest.raises(ValidationError, match="missing"):
        _load_prompt("identity_prompt.md", "NOT_A_SECTION")


def test_extract_json_plain_fenced_and_prosed():
    assert _extract_json('{"a": 1}') == {"a": 1}
    assert _extract_json('```json\n[{"a": 1}]\n```') == [{"a": 1}]
    assert _extract_json('Sure! Here you go: [{"a": 1}]') == [{"a": 1}]
    with pytest.raises(json.JSONDecodeError):
        _extract_json("no json here at all")


# --------------------------------------------------------------------------
# create_campaign
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_create_campaign_rejects_over_max_variations(db_session, seeded_workspace):
    ws, user = seeded_workspace
    service = CampaignService(db_session, _mock_llm())
    with patch.object(settings, "CAMPAIGN_MAX_VARIATIONS", 2):
        with pytest.raises(ValidationError, match="CAMPAIGN_MAX_VARIATIONS"):
            await service.create_campaign(_campaign_payload(variation_count=3), str(user.id), str(ws.id))


@pytest.mark.asyncio
async def test_create_campaign_unknown_identity_kit_raises(db_session, seeded_workspace):
    ws, user = seeded_workspace
    service = CampaignService(db_session, _mock_llm())
    with pytest.raises(NotFoundError, match="Identity kit"):
        await service.create_campaign(
            _campaign_payload(identity_kit_id=uuid4()), str(user.id), str(ws.id)
        )


@pytest.mark.asyncio
async def test_create_campaign_builds_identity_kit_and_dispatches(db_session, seeded_workspace):
    ws, user = seeded_workspace
    kit_json = json.dumps({
        "character_card": "Maya, 30s beekeeper, green flannel",
        "style_bible": "warm golden-hour, 35mm",
        "negative_prompt": "text, watermark",
    })
    llm = _mock_llm(kit_json)
    service = CampaignService(db_session, llm)

    with patch("backend.app.workers.campaign_tasks.fanout_campaign_task") as mock_task:
        campaign = await service.create_campaign(
            _campaign_payload(identity=IdentityCreate(name="Maya")), str(user.id), str(ws.id)
        )

    assert campaign.status == CampaignStatus.CREATED.value
    kit = db_session.get(IdentityKit, campaign.identity_kit_id)
    assert kit.character_card.startswith("Maya")
    assert kit.voice_id == settings.DEFAULT_VOICE_ID
    assert 1 <= kit.seed < 2**31
    mock_task.delay.assert_called_once_with(str(campaign.id))


@pytest.mark.asyncio
async def test_create_campaign_t2v_lane_skips_identity_kit(db_session, seeded_workspace):
    ws, user = seeded_workspace
    llm = _mock_llm()
    service = CampaignService(db_session, llm)
    with patch("backend.app.workers.campaign_tasks.fanout_campaign_task"):
        campaign = await service.create_campaign(_campaign_payload(lane="t2v"), str(user.id), str(ws.id))
    assert campaign.identity_kit_id is None
    llm.complete.assert_not_awaited()


@pytest.mark.asyncio
async def test_build_identity_kit_unparseable_llm_reply_raises(db_session, seeded_workspace):
    ws, user = seeded_workspace
    service = CampaignService(db_session, _mock_llm("I will not answer in JSON."))
    with pytest.raises(ExternalServiceError, match="non-parseable JSON"):
        await service._build_identity_kit(_campaign_payload(), str(ws.id))


# --------------------------------------------------------------------------
# generate_variations
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_generate_variations_returns_distinct_hooks(db_session, seeded_workspace):
    ws, user = seeded_workspace
    campaign = _seed_campaign(db_session, ws, user, variation_count=2)
    reply = json.dumps([
        {"title": "Bees remember you", "hook_label": "curiosity_gap", "script": "Script one."},
        {"title": "Honey never spoils", "hook_label": "shock_stat", "script": "Script two."},
        {"title": "Extra beyond count", "hook_label": "extra", "script": "Script three."},
    ])
    service = CampaignService(db_session, _mock_llm(reply))
    items = await service.generate_variations(campaign)
    assert [i["hook_label"] for i in items] == ["curiosity_gap", "shock_stat"]  # truncated to count


@pytest.mark.asyncio
async def test_generate_variations_retries_then_succeeds(db_session, seeded_workspace):
    ws, user = seeded_workspace
    campaign = _seed_campaign(db_session, ws, user)
    good = json.dumps([{"title": "T", "hook_label": "listicle", "script": "S."}])
    llm = _mock_llm("not json at all", good)
    service = CampaignService(db_session, llm)
    items = await service.generate_variations(campaign)
    assert items[0]["hook_label"] == "listicle"
    assert llm.complete.await_count == 2
    # the retry prompt hardens the JSON instruction
    retry_prompt = llm.complete.await_args_list[1].args[0].user_prompt
    assert "ONLY the raw JSON array" in retry_prompt


@pytest.mark.asyncio
async def test_generate_variations_falls_back_to_single_variation(db_session, seeded_workspace):
    ws, user = seeded_workspace
    campaign = _seed_campaign(db_session, ws, user)
    service = CampaignService(db_session, _mock_llm("nope", "[]"))
    items = await service.generate_variations(campaign)
    assert len(items) == 1
    assert items[0]["hook_label"] == "fallback"


# --------------------------------------------------------------------------
# fanout_campaign
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fanout_campaign_unknown_id_raises(db_session):
    service = CampaignService(db_session, _mock_llm())
    with pytest.raises(NotFoundError):
        await service.fanout_campaign(str(uuid4()))


@pytest.mark.asyncio
async def test_fanout_campaign_dispatches_project_per_variation(db_session, seeded_workspace):
    ws, user = seeded_workspace
    campaign = _seed_campaign(db_session, ws, user, variation_count=2)
    variations = [
        {"title": "Hook A", "hook_label": "curiosity_gap", "script": "Script A."},
        {"title": "Hook B", "hook_label": "shock_stat", "script": "Script B."},
    ]
    service = CampaignService(db_session, _mock_llm())
    with patch.object(CampaignService, "_ensure_reference_image", new=AsyncMock()), \
         patch.object(CampaignService, "generate_variations", new=AsyncMock(return_value=variations)), \
         patch.object(CampaignService, "_create_and_dispatch_job") as mock_dispatch, \
         patch.object(settings, "CAMPAIGN_DISPATCH_SPACING_SECONDS", 30):
        dispatched = await service.fanout_campaign(str(campaign.id))

    assert dispatched == 2
    db_session.refresh(campaign)
    assert campaign.status == CampaignStatus.DISPATCHED.value
    projects = db_session.query(Project).filter_by(campaign_id=campaign.id).all()
    assert sorted(p.hook_label for p in projects) == ["curiosity_gap", "shock_stat"]
    # stagger: first at 0s, second at spacing
    countdowns = [c.kwargs["countdown"] for c in mock_dispatch.call_args_list]
    assert countdowns == [0, 30]


@pytest.mark.asyncio
async def test_fanout_rejects_an_oversized_paid_campaign_before_spending(db_session, seeded_workspace):
    """The guard must fire ahead of _ensure_reference_image, which already costs money
    on the premium image lanes — and before a single project row is written."""
    from backend.app.exceptions.custom_exceptions import BudgetExceededError

    ws, user = seeded_workspace
    campaign = _seed_campaign(db_session, ws, user, variation_count=500)
    campaign.lane = "i2v"
    campaign.duration = 30.0
    db_session.commit()

    service = CampaignService(db_session, _mock_llm())
    with patch.object(CampaignService, "_ensure_reference_image", new=AsyncMock()) as mock_ref, \
         patch.object(CampaignService, "generate_variations", new=AsyncMock()) as mock_vars, \
         patch.object(CampaignService, "_create_and_dispatch_job") as mock_dispatch, \
         patch.object(settings, "I2V_PROVIDER", "replicate"), \
         patch.object(settings, "REPLICATE_I2V_COST_PER_CLIP", 0.25), \
         patch.object(settings, "MAX_CAMPAIGN_SPEND_USD", 25.0), \
         patch.object(settings, "IMAGE_PROVIDER", "pollinations"), \
         patch.object(settings, "TTS_PROVIDER", "kokoro_local"):
        with pytest.raises(BudgetExceededError, match="per-campaign cap"):
            await service.fanout_campaign(str(campaign.id))

    # Nothing paid may have run, and nothing may have been queued.
    mock_ref.assert_not_awaited()
    mock_vars.assert_not_awaited()
    mock_dispatch.assert_not_called()
    assert db_session.query(Project).filter_by(campaign_id=campaign.id).count() == 0


@pytest.mark.asyncio
async def test_fanout_campaign_failure_marks_campaign_failed(db_session, seeded_workspace):
    ws, user = seeded_workspace
    campaign = _seed_campaign(db_session, ws, user)
    service = CampaignService(db_session, _mock_llm())
    with patch.object(CampaignService, "_ensure_reference_image",
                      new=AsyncMock(side_effect=ExternalServiceError("image chain down"))):
        with pytest.raises(ExternalServiceError):
            await service.fanout_campaign(str(campaign.id))
    db_session.refresh(campaign)
    assert campaign.status == CampaignStatus.FAILED.value
    assert "image chain down" in campaign.failure_reason


# --------------------------------------------------------------------------
# _ensure_reference_image
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_ensure_reference_image_skips_t2v_and_existing_refs(db_session, seeded_workspace):
    ws, user = seeded_workspace
    service = CampaignService(db_session, _mock_llm())

    t2v = _seed_campaign(db_session, ws, user, lane="t2v")
    with patch("backend.app.services.consistency.generate_consistent_image", new=AsyncMock()) as gen:
        await service._ensure_reference_image(t2v)
        gen.assert_not_awaited()

    kit = IdentityKit(workspace_id=ws.id, character_card="c", style_bible="s",
                      reference_image_url="already/there.png")
    db_session.add(kit)
    db_session.commit()
    ready = _seed_campaign(db_session, ws, user, identity_kit_id=kit.id)
    with patch("backend.app.services.consistency.generate_consistent_image", new=AsyncMock()) as gen:
        await service._ensure_reference_image(ready)
        gen.assert_not_awaited()


@pytest.mark.asyncio
async def test_ensure_reference_image_generates_and_pins_master(db_session, seeded_workspace):
    ws, user = seeded_workspace
    kit = IdentityKit(workspace_id=ws.id, character_card="Maya the beekeeper",
                      style_bible="golden hour", negative_prompt="text")
    db_session.add(kit)
    db_session.commit()
    campaign = _seed_campaign(db_session, ws, user, identity_kit_id=kit.id)

    service = CampaignService(db_session, _mock_llm())
    gen = AsyncMock(return_value=("identity/ref.png", "pollinations"))
    with patch("backend.app.services.campaign_service.settings", settings), \
         patch("backend.app.api.dependencies.get_storage_provider", return_value=MagicMock()), \
         patch("backend.app.services.consistency.generate_consistent_image", new=gen):
        await service._ensure_reference_image(campaign)

    db_session.refresh(kit)
    assert kit.reference_image_url == "identity/ref.png"
    prompt = gen.await_args.args[1]
    assert "Maya the beekeeper" in prompt


@pytest.mark.asyncio
async def test_ensure_reference_image_tolerates_no_provider(db_session, seeded_workspace):
    ws, user = seeded_workspace
    kit = IdentityKit(workspace_id=ws.id, character_card="c", style_bible="s")
    db_session.add(kit)
    db_session.commit()
    campaign = _seed_campaign(db_session, ws, user, identity_kit_id=kit.id)

    service = CampaignService(db_session, _mock_llm())
    with patch("backend.app.api.dependencies.get_storage_provider", return_value=MagicMock()), \
         patch("backend.app.services.consistency.generate_consistent_image",
               new=AsyncMock(return_value=(None, None))):
        await service._ensure_reference_image(campaign)  # must not raise
    db_session.refresh(kit)
    assert kit.reference_image_url is None


# --------------------------------------------------------------------------
# _create_and_dispatch_job
# --------------------------------------------------------------------------

def _seed_project(db_session, ws, user) -> Project:
    project = Project(id=uuid4(), user_id=user.id, workspace_id=ws.id, title="Var",
                      script="s", duration=15.0, aspect_ratio="9:16", style="cinematic")
    db_session.add(project)
    db_session.commit()
    return project


def test_create_and_dispatch_job_submits_pipeline(db_session, seeded_workspace):
    ws, user = seeded_workspace
    project = _seed_project(db_session, ws, user)
    service = CampaignService(db_session, _mock_llm())

    chain = MagicMock()
    chain.apply_async.return_value = MagicMock(id="celery-task-id")
    with patch("backend.app.workers.orchestrator.build_pipeline_chain", return_value=chain), \
         patch("backend.app.services.campaign_service.CapacityService") as mock_cap:
        mock_cap.return_value.can_accept_job.return_value = True
        job = service._create_and_dispatch_job(project, countdown=45)

    assert job.status == JobStatus.QUEUED
    assert job.celery_task_id == "celery-task-id"
    chain.apply_async.assert_called_once_with(countdown=45)
    mock_cap.return_value.increment_in_flight.assert_called_once_with("queue.video_gen")


def test_create_and_dispatch_job_capacity_limited_queues_without_dispatch(db_session, seeded_workspace):
    ws, user = seeded_workspace
    project = _seed_project(db_session, ws, user)
    service = CampaignService(db_session, _mock_llm())

    with patch("backend.app.workers.orchestrator.build_pipeline_chain") as mock_chain, \
         patch("backend.app.services.campaign_service.CapacityService") as mock_cap:
        mock_cap.return_value.can_accept_job.return_value = False
        job = service._create_and_dispatch_job(project)

    assert job.status == JobStatus.QUEUED
    assert job.queued_reason == "capacity_limited"
    assert job.celery_task_id is None
    mock_chain.assert_not_called()


# --------------------------------------------------------------------------
# fanout_campaign_task (celery worker shell)
# --------------------------------------------------------------------------

def test_fanout_campaign_task_success(db_session):
    from backend.app.workers import campaign_tasks

    with patch.object(campaign_tasks, "SessionLocal", return_value=db_session), \
         patch("backend.app.api.dependencies.get_llm_provider", return_value=_mock_llm()), \
         patch.object(CampaignService, "fanout_campaign", new=AsyncMock(return_value=3)):
        out = campaign_tasks.fanout_campaign_task.apply(args=[str(uuid4())]).get()
    assert out["status"] == "success"
    assert out["dispatched"] == 3


def test_fanout_campaign_task_failure_raises_after_retry(db_session):
    from backend.app.workers import campaign_tasks

    with patch.object(campaign_tasks, "SessionLocal", return_value=db_session), \
         patch("backend.app.api.dependencies.get_llm_provider", return_value=_mock_llm()), \
         patch.object(CampaignService, "fanout_campaign",
                      new=AsyncMock(side_effect=ExternalServiceError("llm down"))):
        result = campaign_tasks.fanout_campaign_task.apply(args=[str(uuid4())])
    with pytest.raises(ExternalServiceError, match="llm down"):
        result.get()
