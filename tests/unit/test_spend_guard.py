"""The premium lanes are cheap per clip and brutal at scale.

These tests pin the property that matters: a campaign that would run up a large bill
is rejected BEFORE any paid work is dispatched, not recorded in the ledger after the
money is gone.
"""
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

import pytest
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import BudgetExceededError
from backend.app.models.campaign import Campaign, CampaignLane
from backend.app.models.job import Job, JobStatus
from backend.app.models.project import CostLedger, CostStage, Project
from backend.app.services import pricing
from backend.app.services.spend_guard import SpendGuard


def _campaign(lane=CampaignLane.I2V.value, variations=5, duration=30.0) -> Campaign:
    return Campaign(
        id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        topic="Compound interest",
        variation_count=variations,
        duration=duration,
        aspect_ratio="9:16",
        style="cinematic",
        lane=lane,
    )


# --- pricing ---------------------------------------------------------------

def test_free_lane_costs_nothing():
    """Ken Burns is local FFmpeg. If this ever prices above zero, the cap is broken."""
    with patch.object(settings, "IMAGE_PROVIDER", "pollinations"), \
         patch.object(settings, "TTS_PROVIDER", "kokoro_local"):
        assert pricing.estimate_video_cost(30.0, CampaignLane.MOTION.value) == Decimal("0.0000")


def test_replicate_i2v_lane_is_priced_per_clip():
    with patch.object(settings, "I2V_PROVIDER", "replicate"), \
         patch.object(settings, "REPLICATE_I2V_COST_PER_CLIP", 0.25), \
         patch.object(settings, "IMAGE_PROVIDER", "pollinations"), \
         patch.object(settings, "TTS_PROVIDER", "kokoro_local"):
        # 30s / 5s = 6 scenes x $0.25
        assert pricing.estimate_video_cost(30.0, CampaignLane.I2V.value) == Decimal("1.5000")


def test_unknown_generator_is_priced_pessimistically():
    """An unpriced PAID model must never slip past the cap as if it were free."""
    assert pricing.video_cost_per_clip("some_new_paid_model") > Decimal("0.0000")


def test_orchestrator_and_guard_price_the_same_clip_identically():
    """The guard's estimate and the ledger's actual must come from one table.

    Two copies of a price list is how a cap silently stops matching the bill.
    """
    with patch.object(settings, "I2V_PROVIDER", "replicate"), \
         patch.object(settings, "REPLICATE_I2V_COST_PER_CLIP", 0.25):
        guard_side = pricing.estimate_video_cost(5.0, CampaignLane.I2V.value)
        ledger_side = pricing.video_cost_per_clip("replicate_i2v")

        # One 5s scene: the guard's per-video estimate is the ledger's per-clip cost
        # (plus free image/tts on the default free providers).
        with patch.object(settings, "IMAGE_PROVIDER", "pollinations"), \
             patch.object(settings, "TTS_PROVIDER", "kokoro_local"):
            assert pricing.estimate_video_cost(5.0, CampaignLane.I2V.value) == ledger_side
        assert guard_side >= ledger_side


# --- per-campaign cap ------------------------------------------------------

def test_free_lane_always_clears_the_guard(db_session: Session):
    """The guard must never discourage the lane that is free AND the only fast one."""
    guard = SpendGuard(db_session)
    with patch.object(settings, "MAX_CAMPAIGN_SPEND_USD", 0.01), \
         patch.object(settings, "IMAGE_PROVIDER", "pollinations"), \
         patch.object(settings, "TTS_PROVIDER", "kokoro_local"):
        cost = guard.check_campaign(_campaign(lane=CampaignLane.MOTION.value, variations=500))

    assert cost == Decimal("0.0000")


def test_oversized_paid_campaign_is_rejected_before_dispatch(db_session: Session):
    """The headline case: 500 variations on a paid lane must not quietly bill ~$750."""
    guard = SpendGuard(db_session)

    with patch.object(settings, "I2V_PROVIDER", "replicate"), \
         patch.object(settings, "REPLICATE_I2V_COST_PER_CLIP", 0.25), \
         patch.object(settings, "MAX_CAMPAIGN_SPEND_USD", 25.0), \
         patch.object(settings, "IMAGE_PROVIDER", "pollinations"), \
         patch.object(settings, "TTS_PROVIDER", "kokoro_local"):
        with pytest.raises(BudgetExceededError, match="per-campaign cap") as exc:
            guard.check_campaign(_campaign(lane=CampaignLane.I2V.value, variations=500))

    # 500 x 6 clips x $0.25 = $750
    assert exc.value.details["projected_usd"] == pytest.approx(750.0)
    assert exc.value.status_code == 402


def test_modest_paid_campaign_clears(db_session: Session):
    guard = SpendGuard(db_session)

    with patch.object(settings, "I2V_PROVIDER", "replicate"), \
         patch.object(settings, "REPLICATE_I2V_COST_PER_CLIP", 0.25), \
         patch.object(settings, "MAX_CAMPAIGN_SPEND_USD", 25.0), \
         patch.object(settings, "IMAGE_PROVIDER", "pollinations"), \
         patch.object(settings, "TTS_PROVIDER", "kokoro_local"):
        cost = guard.check_campaign(_campaign(lane=CampaignLane.I2V.value, variations=5))

    assert cost == Decimal("7.5000")  # 5 x 6 x $0.25


# --- rolling daily cap -----------------------------------------------------

def _book_spend(db_session: Session, amount: str, hours_ago: float = 1.0) -> None:
    project = Project(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        title="t",
        script="s",
        duration=30.0,
        aspect_ratio="9:16",
        style="cinematic",
    )
    job = Job(id=uuid.uuid4(), project_id=project.id, workspace_id=project.workspace_id, status=JobStatus.COMPLETED)
    db_session.add_all([project, job])
    db_session.commit()

    db_session.add(
        CostLedger(
            job_id=job.id,
            stage=CostStage.video_gen,
            estimated_cost=Decimal(amount),
            actual_cost=Decimal(amount),
            unit="api_calls",
            created_at=datetime.now(timezone.utc) - timedelta(hours=hours_ago),
        )
    )
    db_session.commit()


def test_daily_cap_catches_the_slow_bleed(db_session: Session):
    """Many small campaigns, each under the per-campaign cap, must not drain the account."""
    _book_spend(db_session, "95.00", hours_ago=2)
    guard = SpendGuard(db_session)

    with patch.object(settings, "I2V_PROVIDER", "replicate"), \
         patch.object(settings, "REPLICATE_I2V_COST_PER_CLIP", 0.25), \
         patch.object(settings, "MAX_CAMPAIGN_SPEND_USD", 25.0), \
         patch.object(settings, "DAILY_SPEND_CAP_USD", 100.0), \
         patch.object(settings, "IMAGE_PROVIDER", "pollinations"), \
         patch.object(settings, "TTS_PROVIDER", "kokoro_local"):
        # $7.50 on its own is well under the $25 per-campaign cap...
        with pytest.raises(BudgetExceededError, match="daily cap"):
            guard.check_campaign(_campaign(lane=CampaignLane.I2V.value, variations=5))


def test_spend_outside_the_window_does_not_count(db_session: Session):
    """The daily cap is a rolling 24h window, not an all-time total."""
    _book_spend(db_session, "95.00", hours_ago=30)  # yesterday
    guard = SpendGuard(db_session)

    assert guard.spend_last_24h() == Decimal("0.0000")


def test_empty_ledger_reads_as_zero_not_none(db_session: Session):
    """SUM over no rows returns NULL; treating that as None would crash the comparison."""
    assert SpendGuard(db_session).spend_last_24h() == Decimal("0.0000")


# --- disable switch --------------------------------------------------------

def test_guard_can_be_disabled_but_says_so_loudly(db_session: Session, caplog):
    guard = SpendGuard(db_session)

    with patch.object(settings, "SPEND_GUARD_ENABLED", False), \
         patch.object(settings, "MAX_CAMPAIGN_SPEND_USD", 0.01), \
         patch.object(settings, "I2V_PROVIDER", "replicate"), \
         patch.object(settings, "IMAGE_PROVIDER", "pollinations"), \
         patch.object(settings, "TTS_PROVIDER", "kokoro_local"):
        cost = guard.check_campaign(_campaign(lane=CampaignLane.I2V.value, variations=500))

    assert cost > Decimal("0.0000"), "a disabled guard must still report the projected cost"
    assert any("DISABLED" in r.message for r in caplog.records)
