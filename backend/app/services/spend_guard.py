import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import BudgetExceededError
from backend.app.models.campaign import Campaign
from backend.app.models.project import CostLedger
from backend.app.services import pricing

logger = logging.getLogger(__name__)


class SpendGuard:
    """Rejects campaigns whose projected spend would breach a cap, before they dispatch.

    This exists because the paid lanes are quietly expensive at scale. A 500-variation
    campaign on the Replicate i2v lane is roughly 500 x 6 clips x $0.25 = ~$750 of
    video generation alone, and `fanout_campaign` will happily dispatch all of it in
    one loop. The CostLedger records that spend, but it records it AFTERWARDS — by the
    time the number is visible the money is gone.

    Two independent ceilings, because they fail differently:

      * PER-CAMPAIGN cap catches the single fat-fingered request (500 variations
        instead of 5).
      * ROLLING DAILY cap catches the slow bleed — fifty campaigns, each individually
        under the per-campaign cap, that together empty the account overnight. A
        per-campaign cap alone cannot see this.

    The free lane (CampaignLane.MOTION / Ken Burns) prices to $0 and therefore always
    passes. That is deliberate: the guard must never be a reason to avoid the lane that
    is both free and the only one that can sustain real throughput.
    """

    def __init__(self, db: Session):
        self.db = db

    def spend_last_24h(self, workspace_id: Optional[str] = None) -> Decimal:
        """Sums actual spend booked in the trailing 24 hours.

        Args:
            workspace_id: Unused today — CostLedger has no workspace column. Accepted
                so the signature survives making the cap per-workspace later.

        Returns:
            Total USD booked in the last 24h.
        """
        since = datetime.now(timezone.utc) - timedelta(hours=24)
        total = (
            self.db.query(func.sum(CostLedger.actual_cost))
            .filter(CostLedger.created_at >= since)
            .scalar()
        )
        return Decimal(str(total)) if total is not None else Decimal("0.0000")

    def check_single_video(self, duration_seconds: float, lane: str) -> Decimal:
        """Asserts one video on `lane` fits inside the rolling daily cap.

        Used when promoting a proven video to the premium lane. The per-campaign cap is
        not meaningful for a single video, but the daily cap still is: promoting fifty
        "winners" one at a time spends exactly as much as one fifty-video campaign, and
        a per-campaign cap alone would never see it.

        Args:
            duration_seconds: Target video length.
            lane: The lane to render on.

        Returns:
            Projected USD cost, when within budget.

        Raises:
            BudgetExceededError: If it would push trailing-24h spend past the daily cap.
        """
        projected = pricing.estimate_video_cost(duration_seconds, lane)

        if not settings.SPEND_GUARD_ENABLED:
            return projected

        daily_cap = Decimal(str(settings.DAILY_SPEND_CAP_USD))
        already_spent = self.spend_last_24h()
        if already_spent + projected > daily_cap:
            raise BudgetExceededError(
                f"Promoting this video to the '{lane}' lane costs ~${projected:.2f} and would "
                f"push 24h spend to ${already_spent + projected:.2f}, over the ${daily_cap:.2f} "
                f"daily cap (${already_spent:.2f} already booked).",
                details={
                    "projected_usd": float(projected),
                    "already_spent_usd": float(already_spent),
                    "daily_cap_usd": float(daily_cap),
                    "lane": lane,
                },
            )
        return projected

    def check_campaign(self, campaign: Campaign) -> Decimal:
        """Asserts a campaign's projected cost fits inside both caps.

        Args:
            campaign: The campaign about to be fanned out.

        Returns:
            The projected USD cost, when within budget.

        Raises:
            BudgetExceededError: If the campaign alone exceeds MAX_CAMPAIGN_SPEND_USD,
                or if it would push trailing-24h spend past DAILY_SPEND_CAP_USD.
        """
        projected = pricing.estimate_campaign_cost(
            variation_count=campaign.variation_count,
            duration_seconds=campaign.duration,
            lane=campaign.lane,
        )

        if not settings.SPEND_GUARD_ENABLED:
            logger.warning(
                f"spend_guard: DISABLED — dispatching campaign {campaign.id} with a projected "
                f"cost of ${projected} and no cap. Set SPEND_GUARD_ENABLED=true to re-arm."
            )
            return projected

        campaign_cap = Decimal(str(settings.MAX_CAMPAIGN_SPEND_USD))
        if projected > campaign_cap:
            raise BudgetExceededError(
                f"Campaign projected to cost ${projected:.2f}, over the ${campaign_cap:.2f} "
                f"per-campaign cap. {campaign.variation_count} variations x "
                f"{pricing.estimate_scene_count(campaign.duration)} scenes on the "
                f"'{campaign.lane}' lane. Cut the variation count, switch to the free "
                f"'motion' lane, or raise MAX_CAMPAIGN_SPEND_USD if this is intended.",
                details={
                    "projected_usd": float(projected),
                    "cap_usd": float(campaign_cap),
                    "lane": campaign.lane,
                    "variation_count": campaign.variation_count,
                },
            )

        daily_cap = Decimal(str(settings.DAILY_SPEND_CAP_USD))
        already_spent = self.spend_last_24h()
        if already_spent + projected > daily_cap:
            raise BudgetExceededError(
                f"Campaign projected at ${projected:.2f} would push 24h spend to "
                f"${already_spent + projected:.2f}, over the ${daily_cap:.2f} daily cap "
                f"(${already_spent:.2f} already booked). Wait for the window to roll, or "
                f"raise DAILY_SPEND_CAP_USD.",
                details={
                    "projected_usd": float(projected),
                    "already_spent_usd": float(already_spent),
                    "daily_cap_usd": float(daily_cap),
                },
            )

        logger.info(
            f"spend_guard: campaign {campaign.id} cleared at a projected ${projected:.2f} "
            f"(lane={campaign.lane}, 24h spend ${already_spent:.2f}/${daily_cap:.2f})."
        )
        return projected
