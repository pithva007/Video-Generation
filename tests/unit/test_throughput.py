"""The 50-videos/minute goal is set by the image stage, and the intuition is wrong.

Ken Burns and Kokoro are local and parallelise, so the free lane *feels* like it should
scale with workers. It does not: Pollinations serialises every image behind one
fleet-wide Redis lock. These tests pin that reality so nobody re-derives the optimistic
answer by looking only at the video stage.
"""
from unittest.mock import patch

import pytest

from backend.app.core.config import settings
from backend.app.services.throughput import (
    estimate_ceiling,
    explain_target,
    image_ceiling_per_minute,
)


@pytest.fixture
def pollinations():
    with patch.object(settings, "IMAGE_PROVIDER", "pollinations"), \
         patch.object(settings, "POLLINATIONS_MIN_INTERVAL_SECONDS", 8.0):
        yield


@pytest.fixture
def fal():
    with patch.object(settings, "IMAGE_PROVIDER", "fal"):
        yield


# --- the global lock -------------------------------------------------------

def test_adding_workers_does_not_raise_the_pollinations_ceiling(pollinations):
    """The whole point. A global lock means extra workers add queue, not throughput."""
    two, _, _ = image_ceiling_per_minute(worker_concurrency=2)
    sixty_four, _, _ = image_ceiling_per_minute(worker_concurrency=64)

    assert two == sixty_four == pytest.approx(7.5), (
        "throughput scaled with workers behind a fleet-wide lock; the model is lying"
    )


def test_pollinations_names_the_rate_limit_as_the_bottleneck(pollinations):
    _, bottleneck, detail = image_ceiling_per_minute(worker_concurrency=2)
    assert bottleneck == "image:global_rate_limit"
    assert "no matter how many workers" in detail


def test_concurrent_providers_do_scale_with_workers(fal):
    """fal has no global lock, so the fleet multiplies throughput."""
    two, bottleneck, _ = image_ceiling_per_minute(worker_concurrency=2)
    thirty_two, _, _ = image_ceiling_per_minute(worker_concurrency=32)

    assert thirty_two == pytest.approx(two * 16)
    assert bottleneck == "image:worker_concurrency"


# --- the headline number ---------------------------------------------------

def test_free_lane_is_roughly_40x_short_of_fifty_per_minute(pollinations):
    ceiling = estimate_ceiling(duration_seconds=30.0, worker_concurrency=2)

    assert ceiling.scenes_per_video == 6
    assert ceiling.videos_per_minute == pytest.approx(1.25)
    assert ceiling.videos_per_hour == pytest.approx(75.0)


def test_target_verdict_is_explicit_about_being_unreachable(pollinations):
    verdict = explain_target(target_videos_per_minute=50.0, duration_seconds=30.0)

    assert "NOT reachable" in verdict
    assert "300 images/min" in verdict, "the verdict must state what the target actually demands"
    assert "40x short" in verdict


def test_fal_at_high_concurrency_reaches_the_target(fal):
    with patch.object(settings, "CAMPAIGN_DISPATCH_SPACING_SECONDS", 0):
        ceiling = estimate_ceiling(duration_seconds=30.0, worker_concurrency=32)
        assert ceiling.videos_per_minute >= 50.0

        with patch.object(settings, "WORKER_CONCURRENCY", 32):
            assert "Reachable" in explain_target(50.0, 30.0)


# --- the second, hidden ceiling --------------------------------------------

def test_dispatch_stagger_becomes_the_bottleneck_once_images_are_fast(fal):
    """Fixing the image stage and then stalling at 30/min is the trap this catches.

    The 2s stagger is invisible while images take 8s each. It binds the moment they
    do not.
    """
    with patch.object(settings, "CAMPAIGN_DISPATCH_SPACING_SECONDS", 2):
        ceiling = estimate_ceiling(duration_seconds=30.0, worker_concurrency=64)

    assert ceiling.bottleneck == "dispatch:stagger"
    assert ceiling.videos_per_minute == pytest.approx(30.0), (
        "a 2s stagger caps fan-out at 30/min no matter how fast generation gets"
    )
    assert "CAMPAIGN_DISPATCH_SPACING_SECONDS" in ceiling.detail


def test_image_stage_still_wins_when_it_is_the_slower_one(pollinations):
    """With Pollinations at 1.25/min, a 30/min stagger is not the binding constraint."""
    with patch.object(settings, "CAMPAIGN_DISPATCH_SPACING_SECONDS", 2):
        ceiling = estimate_ceiling(duration_seconds=30.0, worker_concurrency=2)

    assert ceiling.bottleneck == "image:global_rate_limit"
    assert ceiling.videos_per_minute == pytest.approx(1.25)


# --- scene count sensitivity -----------------------------------------------

def test_shorter_videos_raise_the_ceiling(pollinations):
    """Fewer scenes per video means fewer images per video, so more videos per minute."""
    short = estimate_ceiling(duration_seconds=15.0, worker_concurrency=2)
    long = estimate_ceiling(duration_seconds=60.0, worker_concurrency=2)

    assert short.videos_per_minute > long.videos_per_minute
    assert short.scenes_per_video < long.scenes_per_video


def test_disabled_rate_gate_is_reported_as_unbounded_not_as_fast(pollinations):
    """The gate is off in unit tests. That is not free throughput — real traffic 429s."""
    with patch.object(settings, "POLLINATIONS_MIN_INTERVAL_SECONDS", 0.0):
        rate, bottleneck, detail = image_ceiling_per_minute(worker_concurrency=2)

    assert rate == float("inf")
    assert "429" in detail, "an unbounded model must warn that real traffic will be rate-limited"
