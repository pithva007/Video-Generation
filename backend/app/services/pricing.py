"""Single source of truth for what a generation actually costs.

Both the spend guard (which projects cost BEFORE dispatch) and the asset
orchestrator (which ledgers cost AFTER each call) read their numbers from here.
Keeping two copies of a price table is how a budget cap silently stops matching
the bill: the guard waves through a campaign it costs at $40 that actually bills
at $400. One table, both callers.

Prices are USD and approximate — providers change them. They are here to make the
ORDER OF MAGNITUDE right, which is what a cap needs. Verify against your provider
dashboards before trusting them to the cent.
"""
import logging
from decimal import Decimal

from backend.app.core.config import settings

logger = logging.getLogger(__name__)

# Per generated clip, by the generator name the orchestrator reports.
FREE = Decimal("0.0000")

_VIDEO_COST_PER_CLIP = {
    "kenburns": FREE,  # local FFmpeg pan/zoom — the only lane that is genuinely free
    "hf_space": FREE,  # free HF Space tier
    "fal_i2v": Decimal("0.0500"),
    "replicate_wan": Decimal("0.1500"),
    "wan": FREE,  # self-hosted
    "ltx": FREE,
    "cogvideox": FREE,
}

_IMAGE_COST_PER_SCENE = {
    "pollinations": FREE,  # keyless tier
    "flux": FREE,  # self-hosted
    "gemini": FREE,  # free tier
    "fal": Decimal("0.0300"),
}

_SPEECH_COST_PER_SCENE = {
    "kokoro_local": FREE,
    "piper": FREE,
    "self_hosted": FREE,
    "replicate": Decimal("0.0100"),
    "elevenlabs": Decimal("0.0200"),
}

# Scenes are only known after planning, but the cap has to fire before it. A 30s
# short-form video is typically 5-7 scenes; assume ~5s each and round up, because
# under-estimating scene count under-estimates the bill.
_ASSUMED_SECONDS_PER_SCENE = 5.0


def video_cost_per_clip(generator_name: str) -> Decimal:
    """Cost of one clip from a named video generator.

    Args:
        generator_name: The generator the orchestrator selected (e.g. "replicate_i2v").

    Returns:
        USD cost per clip. Unknown generators are priced pessimistically rather than
        as free — an unpriced paid model must never slip past the cap as $0.
    """
    if generator_name == "replicate_i2v":
        return Decimal(str(settings.REPLICATE_I2V_COST_PER_CLIP))

    cost = _VIDEO_COST_PER_CLIP.get(generator_name)
    if cost is None:
        logger.warning(
            f"pricing: no price for video generator {generator_name!r}; assuming "
            f"$0.15/clip. Add it to _VIDEO_COST_PER_CLIP so the spend cap is accurate."
        )
        return Decimal("0.1500")
    return cost


def _lane_video_generator(lane: str) -> str:
    """The generator a lane will actually reach for first, mirroring the orchestrator."""
    if lane == "motion":
        return "kenburns"
    if lane in ("i2v", "fal_i2v"):
        return "replicate_i2v" if settings.I2V_PROVIDER == "replicate" else "fal_i2v"
    # t2v honours the platform-wide VIDEO_PROVIDER.
    if settings.VIDEO_PROVIDER == "replicate":
        return "replicate_wan"
    if settings.VIDEO_PROVIDER == "hf_space":
        return "hf_space"
    return "wan"


def estimate_scene_count(duration_seconds: float) -> int:
    """Projects how many scenes a video of this length will be cut into."""
    return max(1, round(duration_seconds / _ASSUMED_SECONDS_PER_SCENE))


def estimate_video_cost(duration_seconds: float, lane: str) -> Decimal:
    """Projects the total generation cost of ONE video before any work is dispatched.

    Args:
        duration_seconds: Target video length.
        lane: The CampaignLane value ("motion", "i2v", "t2v").

    Returns:
        Projected USD cost for the whole video (images + clips + narration).
    """
    scenes = estimate_scene_count(duration_seconds)

    per_clip = video_cost_per_clip(_lane_video_generator(lane))
    per_image = _IMAGE_COST_PER_SCENE.get(settings.IMAGE_PROVIDER, Decimal("0.0300"))
    per_speech = _SPEECH_COST_PER_SCENE.get(settings.TTS_PROVIDER, Decimal("0.0200"))

    return (per_clip + per_image + per_speech) * scenes


def estimate_campaign_cost(variation_count: int, duration_seconds: float, lane: str) -> Decimal:
    """Projects the total cost of fanning a campaign out into N videos."""
    return estimate_video_cost(duration_seconds, lane) * variation_count
