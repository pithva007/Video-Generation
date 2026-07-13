from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.providers.replicate_i2v import ReplicateI2VProvider
from backend.app.providers.video import VideoGenerationRequest


def _storage():
    storage = MagicMock(spec=["upload", "download"])
    storage.upload = AsyncMock(side_effect=lambda path, data, mime: path)
    return storage


def _request(**overrides):
    defaults = dict(
        prompt="A woman walks through a neon-lit street",
        image_url="dev/job1/image/scene_0.png",
        duration_seconds=5.0,
        aspect_ratio="9:16",
        storage_path="dev/job1/video/scene_0.mp4",
    )
    defaults.update(overrides)
    return VideoGenerationRequest(**defaults)


def _patched_run(output="https://replicate.delivery/out.mp4"):
    return patch(
        "backend.app.providers.replicate_i2v.ReplicateClient.run_prediction",
        AsyncMock(return_value=output),
    )


def _patched_fetch():
    return patch("backend.app.providers.replicate_i2v.fetch_bytes", AsyncMock(return_value=b"\x89PNG"))


def _patched_download(status=200, content=b"mp4bytes"):
    res = MagicMock(status_code=status, content=content)
    return patch("httpx.AsyncClient.get", AsyncMock(return_value=res))


# --- the consistency guarantee ---------------------------------------------

@pytest.mark.asyncio
async def test_refuses_to_run_without_a_still():
    """The whole point of the i2v lane: no image means no character consistency.

    Silently degrading to text-to-video here would redraw the subject every scene,
    which is exactly the drift the pinned still exists to prevent.
    """
    provider = ReplicateI2VProvider(_storage(), api_token="tok")

    with pytest.raises(AdapterUnavailableError, match="requires a scene still"):
        await provider.generate_video(_request(image_url=None))


@pytest.mark.asyncio
async def test_sends_the_still_under_the_configured_param_name():
    """Kling calls it start_image, Minimax calls it first_frame_image — a wrong name
    here surfaces as an opaque Replicate 422, so it must be configurable."""
    provider = ReplicateI2VProvider(_storage(), api_token="tok")

    with patch.object(settings, "REPLICATE_I2V_IMAGE_PARAM", "first_frame_image"), \
         _patched_fetch(), _patched_download(), _patched_run() as run:
        await provider.generate_video(_request())

    payload = run.await_args.kwargs["input"]
    assert "first_frame_image" in payload
    assert payload["first_frame_image"].startswith("data:image/png;base64,")
    assert "start_image" not in payload


# --- configuration ---------------------------------------------------------

@pytest.mark.asyncio
async def test_missing_token_is_unavailable():
    # Pin the setting too: the constructor falls back to settings.REPLICATE_API_TOKEN
    # when passed None, and without this the test reaches the real Replicate API.
    with patch.object(settings, "REPLICATE_API_TOKEN", None):
        provider = ReplicateI2VProvider(_storage(), api_token=None)
        with _patched_fetch():
            with pytest.raises(AdapterUnavailableError):
                await provider.generate_video(_request())


@pytest.mark.asyncio
async def test_malformed_extra_input_is_a_clear_error():
    provider = ReplicateI2VProvider(_storage(), api_token="tok")
    with patch.object(settings, "REPLICATE_I2V_EXTRA_INPUT", "{not json"):
        with _patched_fetch():
            with pytest.raises(AdapterUnavailableError, match="not valid JSON"):
                await provider.generate_video(_request())


@pytest.mark.asyncio
async def test_extra_input_is_merged_into_the_payload():
    provider = ReplicateI2VProvider(_storage(), api_token="tok")

    with patch.object(settings, "REPLICATE_I2V_EXTRA_INPUT", '{"cfg_scale": 0.7}'), \
         _patched_fetch(), _patched_download(), _patched_run() as run:
        await provider.generate_video(_request())

    assert run.await_args.kwargs["input"]["cfg_scale"] == 0.7


# --- duration snapping -----------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("requested,expected", [(3.0, 5), (5.0, 5), (7.0, 5), (9.0, 10), (12.0, 10)])
async def test_duration_snaps_to_a_supported_clip_length(requested, expected):
    """Hosted i2v models only accept discrete lengths; the renderer trims afterwards."""
    provider = ReplicateI2VProvider(_storage(), api_token="tok")

    with _patched_fetch(), _patched_download(), _patched_run() as run:
        result = await provider.generate_video(_request(duration_seconds=requested))

    assert run.await_args.kwargs["input"]["duration"] == expected
    assert result.duration_seconds == float(expected)


# --- failure paths ---------------------------------------------------------

@pytest.mark.asyncio
async def test_empty_output_is_a_service_error():
    provider = ReplicateI2VProvider(_storage(), api_token="tok")

    with _patched_fetch(), _patched_run(output=None):
        with pytest.raises(ExternalServiceError, match="no output"):
            await provider.generate_video(_request())


@pytest.mark.asyncio
async def test_failed_download_is_a_service_error():
    provider = ReplicateI2VProvider(_storage(), api_token="tok")

    with _patched_fetch(), _patched_run(), _patched_download(status=500):
        with pytest.raises(ExternalServiceError, match="Failed downloading"):
            await provider.generate_video(_request())


# --- happy path ------------------------------------------------------------

@pytest.mark.asyncio
async def test_animates_the_still_and_stores_the_clip():
    storage = _storage()
    provider = ReplicateI2VProvider(storage, api_token="tok")

    with _patched_fetch(), _patched_download(), _patched_run() as run:
        result = await provider.generate_video(_request())

    assert result.video_url == "dev/job1/video/scene_0.mp4"
    assert run.await_args.kwargs["input"]["prompt"] == "A woman walks through a neon-lit street"
    assert run.await_args.kwargs["input"]["aspect_ratio"] == "9:16"
    storage.upload.assert_awaited_once()


@pytest.mark.asyncio
async def test_unsupported_aspect_ratio_falls_back_to_vertical():
    provider = ReplicateI2VProvider(_storage(), api_token="tok")

    with _patched_fetch(), _patched_download(), _patched_run() as run:
        await provider.generate_video(_request(aspect_ratio="21:9"))

    assert run.await_args.kwargs["input"]["aspect_ratio"] == "9:16"
