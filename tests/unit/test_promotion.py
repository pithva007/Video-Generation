"""Promotion is the payoff of the two-lane strategy: fan out cheap, pay only for winners."""
import uuid
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import (
    BudgetExceededError,
    NotFoundError,
    ValidationError,
)
from backend.app.models.campaign import Campaign, CampaignLane
from backend.app.models.job import Job
from backend.app.models.project import Project
from backend.app.services.promotion import PromotionService


@pytest.fixture(autouse=True)
def _cheap_free_providers():
    """Pin the free image/TTS lanes so tests price only the video lane."""
    with patch.object(settings, "IMAGE_PROVIDER", "pollinations"), \
         patch.object(settings, "TTS_PROVIDER", "kokoro_local"):
        yield


def _project(db_session: Session, campaign_id=None, duration=30.0) -> Project:
    project = Project(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        title="Winning hook",
        script="This one actually held attention.",
        duration=duration,
        aspect_ratio="9:16",
        style="cinematic",
        campaign_id=campaign_id,
    )
    db_session.add(project)
    db_session.commit()
    return project


def _mock_dispatch():
    """Stops the pipeline from actually being submitted to Celery."""
    chain = MagicMock()
    chain.apply_async.return_value = MagicMock(id="task-123")
    return patch("backend.app.workers.orchestrator.build_pipeline_chain", return_value=chain)


# --- guard rails -----------------------------------------------------------

def test_promoting_to_a_free_lane_is_rejected(db_session: Session):
    """Promotion means 'spend money on a proven video'. To a free lane it is a no-op."""
    project = _project(db_session)
    with pytest.raises(ValidationError, match="not a premium lane"):
        PromotionService(db_session).promote(str(project.id), lane=CampaignLane.MOTION.value)


def test_promoting_an_unknown_project_raises(db_session: Session):
    with pytest.raises(NotFoundError):
        PromotionService(db_session).promote(str(uuid.uuid4()))


def test_promotion_respects_the_daily_spend_cap(db_session: Session):
    """Fifty winners promoted one at a time is a campaign nobody costed."""
    project = _project(db_session)

    with patch.object(settings, "I2V_PROVIDER", "replicate"), \
         patch.object(settings, "REPLICATE_I2V_COST_PER_CLIP", 0.25), \
         patch.object(settings, "DAILY_SPEND_CAP_USD", 1.0), \
         _mock_dispatch():
        with pytest.raises(BudgetExceededError, match="daily cap"):
            PromotionService(db_session).promote(str(project.id))

    db_session.refresh(project)
    assert project.lane_override is None, "a rejected promotion must not leave the lane switched"


# --- the happy path --------------------------------------------------------

def test_promotion_switches_the_lane_and_queues_a_rerender(db_session: Session):
    project = _project(db_session)

    with patch.object(settings, "I2V_PROVIDER", "replicate"), \
         patch.object(settings, "REPLICATE_I2V_COST_PER_CLIP", 0.25), \
         patch.object(settings, "DAILY_SPEND_CAP_USD", 100.0), \
         _mock_dispatch():
        job, cost = PromotionService(db_session).promote(str(project.id))

    db_session.refresh(project)
    assert project.lane_override == CampaignLane.I2V.value
    assert cost == Decimal("1.5000")  # 6 scenes x $0.25
    assert db_session.get(Job, job.id) is not None


def test_promotion_reuses_the_existing_script(db_session: Session):
    """The creative is what got promoted. Re-planning it would change the proven thing."""
    project = _project(db_session)
    original_script = project.script

    with patch.object(settings, "DAILY_SPEND_CAP_USD", 100.0), _mock_dispatch():
        PromotionService(db_session).promote(str(project.id))

    db_session.refresh(project)
    assert project.script == original_script
    assert project.title == "Winning hook"


# --- lane resolution -------------------------------------------------------

def test_lane_override_outranks_the_campaign_lane(db_session: Session):
    """A promoted project must escape its campaign's cheap lane, not inherit it."""
    campaign = Campaign(
        id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        topic="t",
        variation_count=500,
        duration=30.0,
        aspect_ratio="9:16",
        style="cinematic",
        lane=CampaignLane.MOTION.value,  # the campaign fanned out FREE
    )
    db_session.add(campaign)
    db_session.commit()

    project = _project(db_session, campaign_id=campaign.id)

    with patch.object(settings, "DAILY_SPEND_CAP_USD", 100.0), _mock_dispatch():
        PromotionService(db_session).promote(str(project.id))

    db_session.refresh(project)
    # The orchestrator reads lane_override last, so it wins over campaign.lane.
    assert project.lane_override == CampaignLane.I2V.value
    assert campaign.lane == CampaignLane.MOTION.value, "promoting one video must not move the campaign"
