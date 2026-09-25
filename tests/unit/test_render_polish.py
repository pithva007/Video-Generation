"""Task 3 render-polish units: Ken Burns v2 motion, audio ducking graph,
and crossfade concatenation math.
"""
from io import BytesIO
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import RenderError
from backend.app.providers.kenburns_adapter import _DIRECTIONS, KenBurnsAdapter
from backend.app.providers.video import VideoGenerationRequest
from backend.app.services.ffmpeg_composer import FFmpegComposer


def _mock_storage():
    storage = MagicMock(spec=["upload", "download"])
    storage.upload = AsyncMock(side_effect=lambda p, d, m: p)
    storage.download = AsyncMock(return_value=BytesIO(b"png"))
    return storage


def _kb_request(scene_index, seed=1234, prompt="a beehive at dawn"):
    return VideoGenerationRequest(
        prompt=prompt, duration_seconds=4.0, aspect_ratio="9:16",
        seed=seed, image_url="scenes/still.png", scene_index=scene_index,
    )


# --------------------------------------------------------------------------
# Ken Burns v2
# --------------------------------------------------------------------------

def test_kenburns_consecutive_scenes_never_repeat_direction():
    adapter = KenBurnsAdapter(_mock_storage())
    for seed in (0, 1, 7, 42, 2**30, 1737712217):
        directions = [adapter._pick_direction(_kb_request(i, seed=seed)) for i in range(8)]
        for a, b in zip(directions, directions[1:]):
            assert a != b, f"seed {seed} repeated {a} on consecutive scenes"
        # deterministic: same inputs give the same walk
        assert directions == [adapter._pick_direction(_kb_request(i, seed=seed)) for i in range(8)]


def test_kenburns_legacy_callers_without_scene_index_still_work():
    adapter = KenBurnsAdapter(_mock_storage())
    d = adapter._pick_direction(
        VideoGenerationRequest(prompt="x", duration_seconds=3.0, aspect_ratio="9:16",
                               seed=5, image_url="s.png")
    )
    assert d in _DIRECTIONS


def test_kenburns_campaign_variations_get_distinct_direction_sequences():
    """Different variation_keys (project IDs) must produce diverse motion
    sequences even when they share the same IdentityKit seed.

    With 4 directions and two coprime step sizes (1 and 3), there are 8
    possible distinct 6-scene sequences. With 10 random variation keys we
    can only guarantee that most are different, not all 10 (pigeonhole). The
    test asserts the two real invariants:
      1. At least half the sequences are distinct (no clustering on one pattern).
      2. Within every variation, consecutive scenes never repeat the same direction.
    """
    import uuid
    adapter = KenBurnsAdapter(_mock_storage())
    seed = 42  # typical IdentityKit default seed

    sequences = []
    for _ in range(10):
        vk = str(uuid.uuid4())
        seq = tuple(
            adapter._pick_direction(
                VideoGenerationRequest(
                    prompt="test", duration_seconds=3.0, aspect_ratio="9:16",
                    seed=seed, image_url="s.png", scene_index=i, variation_key=vk,
                )
            )
            for i in range(6)
        )
        sequences.append(seq)
        # Consecutive scenes within one variation must never repeat
        for a, b in zip(seq, seq[1:]):
            assert a != b, f"variation {vk!r} repeated direction {a!r} on consecutive scenes"

    # At least 50% of the sequences must be distinct (8 possible → very
    # unlikely all 10 collapse to ≤5 patterns with random UUIDs)
    distinct = len(set(sequences))
    assert distinct >= 5, (
        f"Ken Burns variation diversity is too low: only {distinct}/10 sequences "
        f"are distinct. Expected at least 5 across 8 possible patterns."
    )


def test_kenburns_filter_uses_eased_motion_and_wider_zoom():
    adapter = KenBurnsAdapter(_mock_storage())
    with patch.object(settings, "KENBURNS_GRAIN", False):
        graph = adapter._build_filter("zoom_in", 1080, 1920, frames=120, fps=30)
    # quadratic ease-in-out replaces the linear on/frames ramp
    assert "pow(-2*(on/120)+2,2)/2" in graph
    assert "1.28" in graph
    assert "noise=" not in graph
    # pans ease too
    with patch.object(settings, "KENBURNS_GRAIN", False):
        pan = adapter._build_filter("pan_right", 1080, 1920, frames=120, fps=30)
    assert "if(lt((on/120),0.5)" in pan


def test_kenburns_grain_flag_appends_noise_pass():
    adapter = KenBurnsAdapter(_mock_storage())
    with patch.object(settings, "KENBURNS_GRAIN", True):
        graph = adapter._build_filter("zoom_out", 1080, 1920, frames=90, fps=30)
    assert graph.endswith("noise=alls=5:allf=t+u")


# --------------------------------------------------------------------------
# audio ducking + loudness
# --------------------------------------------------------------------------

def test_mix_background_music_ducks_and_normalizes():
    composer = FFmpegComposer()
    with patch.object(composer, "_run_cmd") as mock_run:
        composer.mix_background_music("video.mp4", "music.mp3", "out.mp4", db_level=-14.0)
    mock_run.assert_called_once()  # ducking succeeds → no fallback
    args = mock_run.call_args[0][0]
    graph = args[args.index("-filter_complex") + 1]
    # voice keys a sidechain compressor over the music bed
    assert "sidechaincompress=threshold=0.03:ratio=8:attack=20:release=300" in graph
    # single stereo mix bounded by the video's own duration
    assert "amix=inputs=2:duration=first" in graph
    # final mix normalized toward the short-form -14 LUFS target
    assert "loudnorm=I=-14:TP=-1.5:LRA=11" in graph
    assert "-stream_loop" in args  # music loops under long narrations


def test_mix_background_music_falls_back_on_silent_mix_nan():
    # loudnorm NaNs on a pure-silence mix; the fallback must be the
    # loudnorm-free, sidechain-free fixed-volume graph so the render survives.
    composer = FFmpegComposer()
    with patch.object(composer, "_run_cmd", side_effect=[RenderError("NaN/Inf"), None]) as mock_run:
        composer.mix_background_music("video.mp4", "music.mp3", "out.mp4", db_level=-14.0)
    assert mock_run.call_count == 2
    fb_args = mock_run.call_args_list[1][0][0]
    fallback_graph = fb_args[fb_args.index("-filter_complex") + 1]
    assert "loudnorm" not in fallback_graph
    assert "sidechaincompress" not in fallback_graph
    assert "amix=inputs=2:duration=first" in fallback_graph


# --------------------------------------------------------------------------
# crossfade concat
# --------------------------------------------------------------------------

def test_crossfade_offsets_accumulate_minus_overlap():
    composer = FFmpegComposer()
    with patch.object(composer, "probe_duration", side_effect=[4.0, 3.0, 5.0]), \
         patch.object(composer, "_run_cmd") as mock_run:
        composer.concatenate_with_crossfade(["s0.mp4", "s1.mp4", "s2.mp4"], "out.mp4", fade_duration=0.25)
    args = mock_run.call_args[0][0]
    graph = args[args.index("-filter_complex") + 1]
    # scene 1 starts at 4.0-0.25; scene 2 at 4.0+3.0-0.5
    assert "xfade=transition=fade:duration=0.25:offset=3.750" in graph
    assert "xfade=transition=fade:duration=0.25:offset=6.500" in graph
    assert graph.count("acrossfade=d=0.25") == 2
    assert "-map" in args and "[v]" in args and "[a]" in args


def test_crossfade_rejects_unsafe_inputs():
    composer = FFmpegComposer()
    with pytest.raises(RenderError, match="at least two"):
        composer.concatenate_with_crossfade(["only.mp4"], "out.mp4")
    # a clip shorter than 2x the fade would produce negative overlap
    with patch.object(composer, "probe_duration", side_effect=[4.0, 0.3]):
        with pytest.raises(RenderError, match="too short"):
            composer.concatenate_with_crossfade(["a.mp4", "b.mp4"], "out.mp4")
