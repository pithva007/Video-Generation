"""Honest answer to "how many videos per minute can this configuration actually do?"

This module exists because the intuitive answer is wrong by more than an order of
magnitude. The free lane looks fast — Ken Burns is local FFmpeg and Kokoro is local
CPU, both of which parallelise across workers — so it is natural to assume that adding
workers scales it. It does not. The image stage on the keyless Pollinations tier is
serialised behind a SINGLE global Redis key (one generation every
POLLINATIONS_MIN_INTERVAL_SECONDS, across every worker in the fleet), and that one
constraint sets the ceiling for the entire pipeline.

Adding workers behind a global lock does not add throughput. It adds queue.
"""
import logging
import math
from dataclasses import dataclass
from typing import Optional

from backend.app.core.config import settings
from backend.app.services.pricing import estimate_scene_count

logger = logging.getLogger(__name__)

# Providers that serialise every call behind one shared, fleet-wide lock. For these,
# throughput is a property of the RATE LIMIT, not of how many workers you run.
_GLOBALLY_SERIALISED_IMAGE_PROVIDERS = {"pollinations"}

# Rough per-image wall-clock for providers that DO run concurrently. These are bounded
# by worker concurrency rather than by a lock, so the fleet multiplies them.
_CONCURRENT_IMAGE_SECONDS = {
    "fal": 3.0,  # FLUX schnell is genuinely fast
    "gemini": 4.0,
    "flux": 8.0,  # self-hosted; depends entirely on your GPU
}


@dataclass
class ThroughputCeiling:
    """What the current configuration can actually sustain, and what is holding it back."""

    videos_per_minute: float
    bottleneck: str
    detail: str
    images_per_minute: float
    scenes_per_video: int

    @property
    def videos_per_hour(self) -> float:
        return self.videos_per_minute * 60


def image_ceiling_per_minute(worker_concurrency: int) -> tuple[float, str, str]:
    """Images per minute the image stage can sustain, and why.

    Args:
        worker_concurrency: Total concurrent image tasks across the whole fleet.

    Returns:
        (images_per_minute, bottleneck_name, human_readable_detail)
    """
    provider = settings.IMAGE_PROVIDER

    if provider in _GLOBALLY_SERIALISED_IMAGE_PROVIDERS:
        interval = settings.POLLINATIONS_MIN_INTERVAL_SECONDS
        if interval <= 0:
            # Gate disabled (unit tests). Real traffic would simply 429.
            return math.inf, "none", "Pollinations rate gate disabled — real traffic will 429."
        rate = 60.0 / interval
        return (
            rate,
            "image:global_rate_limit",
            (
                f"Pollinations serialises EVERY image behind one fleet-wide Redis key "
                f"({interval:.0f}s apart), so the ceiling is {rate:.1f} images/min no matter how "
                f"many workers run. More workers only lengthen the queue. This is a property of "
                f"the keyless anonymous tier, not of our code."
            ),
        )

    seconds_each = _CONCURRENT_IMAGE_SECONDS.get(provider, 5.0)
    rate = (60.0 / seconds_each) * max(1, worker_concurrency)
    return (
        rate,
        "image:worker_concurrency",
        (
            f"{provider} runs concurrently (~{seconds_each:.0f}s/image), so throughput scales with "
            f"workers: {worker_concurrency} concurrent x {60.0 / seconds_each:.0f}/min = "
            f"{rate:.0f} images/min. Raise worker concurrency to go faster."
        ),
    )


def dispatch_ceiling_per_minute() -> tuple[float, str]:
    """Videos per minute the campaign fan-out loop can even QUEUE.

    fanout_campaign staggers dispatches by CAMPAIGN_DISPATCH_SPACING_SECONDS to avoid
    slamming rate-limited providers on burst. That stagger is invisible today because
    the image stage is 40x slower than it — but it becomes the binding constraint the
    moment you move to a fast image provider, and it is easy to fix the image stage and
    then be baffled why throughput stalls at 30/min.

    Returns:
        (videos_per_minute, human_readable_detail)
    """
    spacing = settings.CAMPAIGN_DISPATCH_SPACING_SECONDS
    if spacing <= 0:
        return math.inf, "Dispatch stagger disabled — campaigns fan out as fast as the broker accepts."

    rate = 60.0 / spacing
    return rate, (
        f"fanout_campaign sleeps {spacing}s between dispatches, capping fan-out at "
        f"{rate:.0f} videos/min regardless of how fast generation is. Lower "
        f"CAMPAIGN_DISPATCH_SPACING_SECONDS to raise this."
    )


def estimate_ceiling(
    duration_seconds: float = 30.0,
    worker_concurrency: Optional[int] = None,
) -> ThroughputCeiling:
    """Projects the sustained videos-per-minute ceiling for the current configuration.

    Models the two stages that can actually bind: image generation, and the campaign
    dispatch stagger. Ken Burns (local FFmpeg) and Kokoro (local CPU) are omitted on
    purpose — both parallelise across workers and neither is close to being the narrowest
    point while an 8-second global image lock is in play. If you move to a fast image
    provider AND drop the stagger, re-measure: the bottleneck will have moved to CPU and
    this model will need a third stage.

    Args:
        duration_seconds: Target video length, which sets the scene count.
        worker_concurrency: Concurrent image tasks fleet-wide. Defaults to
            WORKER_CONCURRENCY.

    Returns:
        The ceiling, plus the name of the stage holding it.
    """
    concurrency = worker_concurrency or settings.WORKER_CONCURRENCY
    scenes = estimate_scene_count(duration_seconds)

    images_min, image_bottleneck, image_detail = image_ceiling_per_minute(concurrency)
    image_videos_min = images_min / scenes if scenes else 0.0

    dispatch_videos_min, dispatch_detail = dispatch_ceiling_per_minute()

    # The pipeline is only as fast as its narrowest stage. Reporting the image ceiling
    # alone would promise throughput the dispatch loop will never actually queue.
    if dispatch_videos_min < image_videos_min:
        return ThroughputCeiling(
            videos_per_minute=dispatch_videos_min,
            bottleneck="dispatch:stagger",
            detail=dispatch_detail,
            images_per_minute=images_min,
            scenes_per_video=scenes,
        )

    return ThroughputCeiling(
        videos_per_minute=image_videos_min,
        bottleneck=image_bottleneck,
        detail=image_detail,
        images_per_minute=images_min,
        scenes_per_video=scenes,
    )


def explain_target(target_videos_per_minute: float = 50.0, duration_seconds: float = 30.0) -> str:
    """States plainly whether a throughput target is reachable, and what it would take.

    Args:
        target_videos_per_minute: The goal.
        duration_seconds: Target video length.

    Returns:
        A human-readable verdict.
    """
    ceiling = estimate_ceiling(duration_seconds)
    if ceiling.videos_per_minute >= target_videos_per_minute:
        return (
            f"Reachable: this config sustains ~{ceiling.videos_per_minute:.1f} videos/min "
            f"(target {target_videos_per_minute:.0f})."
        )

    needed_images = target_videos_per_minute * ceiling.scenes_per_video
    shortfall = target_videos_per_minute / ceiling.videos_per_minute if ceiling.videos_per_minute else math.inf

    return (
        f"NOT reachable. Target {target_videos_per_minute:.0f} videos/min needs "
        f"{needed_images:.0f} images/min; this config sustains {ceiling.images_per_minute:.1f} "
        f"({shortfall:.0f}x short), giving ~{ceiling.videos_per_minute:.2f} videos/min. "
        f"Bottleneck: {ceiling.bottleneck}. {ceiling.detail}"
    )
