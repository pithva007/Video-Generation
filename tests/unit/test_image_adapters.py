"""Unit coverage for the image-generation adapters (pollinations, gemini, fal).

All HTTP traffic is mocked at the httpx boundary; storage is a mocked raw
StorageProvider (upload/download), exercised through the store_bytes /
fetch_bytes shims exactly as production code paths do.
"""
import base64
from io import BytesIO
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.providers.fal_adapter import FalClient, FalI2VAdapter, FalImageAdapter
from backend.app.providers.gemini_image import GeminiImageAdapter
from backend.app.providers.image import ImageGenerationRequest
from backend.app.providers.pollinations_image import PollinationsImageAdapter
from backend.app.providers.video import VideoGenerationRequest


def _mock_storage():
    storage = MagicMock(spec=["upload", "download"])
    storage.upload = AsyncMock(return_value="stored/key.png")
    storage.download = AsyncMock(return_value=BytesIO(b"ref_image_bytes"))
    return storage


def _http_response(status_code=200, content=b"", headers=None, json_body=None, text=""):
    res = MagicMock()
    res.status_code = status_code
    res.content = content
    res.headers = headers or {}
    res.text = text
    res.json.return_value = json_body if json_body is not None else {}
    return res


def _image_request(**overrides):
    defaults = dict(
        prompt="A beekeeper at golden hour",
        negative_prompt="blurry",
        aspect_ratio="9:16",
        seed=7,
        storage_path="test/images/scene_0.png",
    )
    defaults.update(overrides)
    return ImageGenerationRequest(**defaults)


# --------------------------------------------------------------------------
# Pollinations
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_pollinations_disabled_raises_unavailable():
    with patch.object(settings, "POLLINATIONS_ENABLED", False):
        adapter = PollinationsImageAdapter(_mock_storage())
        with pytest.raises(AdapterUnavailableError):
            await adapter.generate_image(_image_request())


@pytest.mark.asyncio
async def test_pollinations_success_stores_png_and_returns_seed():
    storage = _mock_storage()
    ok = _http_response(200, content=b"png_bytes", headers={"content-type": "image/png"})
    with patch.object(settings, "POLLINATIONS_ENABLED", True), \
         patch("httpx.AsyncClient.get", new=AsyncMock(return_value=ok)) as mock_get:
        adapter = PollinationsImageAdapter(storage)
        res = await adapter.generate_image(_image_request())

    assert res.image_url == "test/images/scene_0.png"
    assert res.seed == 7
    storage.upload.assert_awaited_once()
    called_url = mock_get.await_args.args[0]
    # negative prompt is folded into the GET prompt path, seed into the query
    assert "Avoid" in called_url
    assert "seed=7" in called_url


@pytest.mark.asyncio
async def test_pollinations_percent_encodes_slashes_in_prompt():
    # regression: quote() leaves "/" unescaped by default, so prompt text like
    # "24/7" or an LLM-written URL became extra path segments → 404.
    storage = _mock_storage()
    ok = _http_response(200, content=b"png", headers={"content-type": "image/png"})
    with patch.object(settings, "POLLINATIONS_ENABLED", True), \
         patch("httpx.AsyncClient.get", new=AsyncMock(return_value=ok)) as mock_get:
        adapter = PollinationsImageAdapter(storage)
        await adapter.generate_image(_image_request(prompt="bees working 24/7 in the hive"))
    prompt_path = mock_get.await_args.args[0].split("/prompt/", 1)[1].split("?", 1)[0]
    assert "/" not in prompt_path
    assert "24%2F7" in prompt_path


@pytest.mark.asyncio
async def test_pollinations_defaults_seed_and_generates_path():
    storage = _mock_storage()
    ok = _http_response(200, content=b"png", headers={"content-type": "image/jpeg"})
    with patch.object(settings, "POLLINATIONS_ENABLED", True), \
         patch("httpx.AsyncClient.get", new=AsyncMock(return_value=ok)):
        adapter = PollinationsImageAdapter(storage)
        res = await adapter.generate_image(
            _image_request(seed=-1, storage_path=None, negative_prompt="", aspect_ratio="4:3")
        )
    assert res.seed == 42  # unpinned seed becomes the deterministic default
    assert res.image_url.startswith("pollinations/")


@pytest.mark.asyncio
async def test_pollinations_http_error_and_non_image_and_network_error():
    storage = _mock_storage()
    adapter = PollinationsImageAdapter(storage)
    with patch.object(settings, "POLLINATIONS_ENABLED", True), \
         patch("backend.app.providers.pollinations_image.asyncio.sleep", new=AsyncMock()):
        with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=_http_response(500, text="boom"))):
            with pytest.raises(ExternalServiceError, match="500"):
                await adapter.generate_image(_image_request())

        html = _http_response(200, content=b"<html>", headers={"content-type": "text/html"})
        with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=html)):
            with pytest.raises(ExternalServiceError, match="non-image"):
                await adapter.generate_image(_image_request())

        with patch("httpx.AsyncClient.get", new=AsyncMock(side_effect=httpx.ConnectError("refused"))):
            with pytest.raises(ExternalServiceError, match="Network error"):
                await adapter.generate_image(_image_request())


@pytest.mark.asyncio
async def test_pollinations_rate_slot_waits_for_redis_cooldown():
    # cross-worker serialization: a second caller must wait until the Redis
    # cooldown key expires before hitting the anonymous endpoint.
    adapter = PollinationsImageAdapter(_mock_storage())
    fake_redis = MagicMock()
    fake_redis.set.side_effect = [None, None, True]  # taken, taken, claimed
    with patch.object(settings, "POLLINATIONS_MIN_INTERVAL_SECONDS", 8.0), \
         patch("backend.app.core.redis.redis_manager") as mock_mgr, \
         patch("backend.app.providers.pollinations_image.asyncio.sleep", new=AsyncMock()) as mock_sleep:
        mock_mgr.client = fake_redis
        await adapter._acquire_rate_slot()
    assert fake_redis.set.call_count == 3
    assert mock_sleep.await_count == 2

    # interval 0 (unit-test default) disables the gate entirely
    with patch.object(settings, "POLLINATIONS_MIN_INTERVAL_SECONDS", 0):
        await adapter._acquire_rate_slot()  # returns without touching redis


@pytest.mark.asyncio
async def test_pollinations_retries_through_rate_limits():
    # regression: parallel scene fan-out tripped the keyless tier's 429 and the
    # adapter gave up instantly, killing the motion lane's only image source.
    storage = _mock_storage()
    ok = _http_response(200, content=b"png", headers={"content-type": "image/png"})
    responses = [_http_response(429, text="rate limited"), _http_response(503, text="busy"), ok]
    with patch.object(settings, "POLLINATIONS_ENABLED", True), \
         patch("backend.app.providers.pollinations_image.asyncio.sleep", new=AsyncMock()) as mock_sleep, \
         patch("httpx.AsyncClient.get", new=AsyncMock(side_effect=responses)) as mock_get:
        adapter = PollinationsImageAdapter(storage)
        res = await adapter.generate_image(_image_request())
    assert res.image_url == "test/images/scene_0.png"
    assert mock_get.await_count == 3
    assert mock_sleep.await_count == 2  # backed off before each retry


# --------------------------------------------------------------------------
# Gemini
# --------------------------------------------------------------------------

def _gemini_ok_body(b64_data):
    return {"candidates": [{"content": {"parts": [{"text": "here"}, {"inlineData": {"data": b64_data}}]}}]}


@pytest.mark.asyncio
async def test_gemini_requires_api_key():
    with patch.object(settings, "GEMINI_API_KEY", None):
        adapter = GeminiImageAdapter(_mock_storage())
        with pytest.raises(AdapterUnavailableError):
            await adapter.generate_image(_image_request())


@pytest.mark.asyncio
async def test_gemini_success_without_references():
    storage = _mock_storage()
    b64 = base64.b64encode(b"gemini_png").decode()
    ok = _http_response(200, json_body=_gemini_ok_body(b64))
    with patch.object(settings, "GEMINI_API_KEY", "key"), \
         patch("httpx.AsyncClient.post", new=AsyncMock(return_value=ok)) as mock_post:
        adapter = GeminiImageAdapter(storage)
        res = await adapter.generate_image(_image_request())

    assert res.image_url == "test/images/scene_0.png"
    storage.upload.assert_awaited_once()
    body = mock_post.await_args.kwargs["json"]
    assert body["generationConfig"]["responseModalities"] == ["IMAGE"]
    assert "Avoid: blurry" in body["contents"][0]["parts"][0]["text"]


@pytest.mark.asyncio
async def test_gemini_reference_conditioning_inlines_master_image():
    storage = _mock_storage()
    b64 = base64.b64encode(b"png").decode()
    ok = _http_response(200, json_body=_gemini_ok_body(b64))
    with patch.object(settings, "GEMINI_API_KEY", "key"), \
         patch("httpx.AsyncClient.post", new=AsyncMock(return_value=ok)) as mock_post:
        adapter = GeminiImageAdapter(storage)
        res = await adapter.generate_image(
            _image_request(reference_image_urls=["identity/ref.png"], storage_path=None)
        )

    assert res.image_url.startswith("gemini/")
    parts = mock_post.await_args.kwargs["json"]["contents"][0]["parts"]
    assert "exact same person" in parts[0]["text"]
    assert parts[1]["inline_data"]["data"] == base64.b64encode(b"ref_image_bytes").decode()


@pytest.mark.asyncio
async def test_gemini_reference_load_failure_is_tolerated():
    storage = _mock_storage()
    storage.download = AsyncMock(side_effect=IOError("missing"))
    b64 = base64.b64encode(b"png").decode()
    ok = _http_response(200, json_body=_gemini_ok_body(b64))
    with patch.object(settings, "GEMINI_API_KEY", "key"), \
         patch("httpx.AsyncClient.post", new=AsyncMock(return_value=ok)) as mock_post:
        adapter = GeminiImageAdapter(storage)
        res = await adapter.generate_image(_image_request(reference_image_urls=["gone.png"]))
    # generation proceeds text-only instead of failing the scene
    assert res.image_url == "test/images/scene_0.png"
    assert len(mock_post.await_args.kwargs["json"]["contents"][0]["parts"]) == 1


@pytest.mark.asyncio
async def test_gemini_error_paths():
    storage = _mock_storage()
    with patch.object(settings, "GEMINI_API_KEY", "key"):
        adapter = GeminiImageAdapter(storage)

        with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=_http_response(429, text="quota"))):
            with pytest.raises(ExternalServiceError, match="429"):
                await adapter.generate_image(_image_request())

        # 200 but no image part (safety block shape)
        empty = _http_response(200, json_body={"candidates": [{"content": {"parts": [{"text": "no"}]}}]})
        with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=empty)):
            with pytest.raises(ExternalServiceError, match="no image part"):
                await adapter.generate_image(_image_request())

        with patch("httpx.AsyncClient.post", new=AsyncMock(side_effect=httpx.ReadTimeout("slow"))):
            with pytest.raises(ExternalServiceError, match="Network error"):
                await adapter.generate_image(_image_request())


# --------------------------------------------------------------------------
# fal.ai — queue client
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fal_client_requires_key():
    with pytest.raises(AdapterUnavailableError):
        await FalClient(None).run("fal-ai/model", {})


@pytest.mark.asyncio
async def test_fal_client_synchronous_response_shape():
    submit = _http_response(200, json_body={"images": [{"url": "https://fal/img.png"}]})
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=submit)):
        out = await FalClient("k").run("fal-ai/model", {"prompt": "x"})
    assert out["images"][0]["url"] == "https://fal/img.png"


@pytest.mark.asyncio
async def test_fal_client_polls_queue_until_completed():
    submit = _http_response(
        200, json_body={"status_url": "https://q/status", "response_url": "https://q/resp"}
    )
    in_progress = _http_response(200, json_body={"status": "IN_PROGRESS"})
    completed = _http_response(200, json_body={"status": "COMPLETED"})
    final = _http_response(200, json_body={"video": {"url": "https://fal/v.mp4"}})
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=submit)), \
         patch("httpx.AsyncClient.get", new=AsyncMock(side_effect=[in_progress, completed, final])), \
         patch("backend.app.providers.fal_adapter.asyncio.sleep", new=AsyncMock()):
        out = await FalClient("k").run("fal-ai/model", {})
    assert out["video"]["url"] == "https://fal/v.mp4"


@pytest.mark.asyncio
async def test_fal_client_error_paths():
    client = FalClient("k")

    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=_http_response(403, text="denied"))):
        with pytest.raises(ExternalServiceError, match="403"):
            await client.run("fal-ai/model", {})

    submit = _http_response(200, json_body={"status_url": "https://q/s", "response_url": "https://q/r"})
    failed = _http_response(200, json_body={"status": "FAILED"})
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=submit)), \
         patch("httpx.AsyncClient.get", new=AsyncMock(return_value=failed)):
        with pytest.raises(ExternalServiceError, match="FAILED"):
            await client.run("fal-ai/model", {})

    # response fetch failure after COMPLETED
    completed = _http_response(200, json_body={"status": "COMPLETED"})
    bad_fetch = _http_response(500, text="oops")
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=submit)), \
         patch("httpx.AsyncClient.get", new=AsyncMock(side_effect=[completed, bad_fetch])):
        with pytest.raises(ExternalServiceError, match="response fetch"):
            await client.run("fal-ai/model", {})

    # immediate timeout (elapsed > 0s on first loop turn)
    pending = _http_response(200, json_body={"status": "IN_QUEUE"})
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=submit)), \
         patch("httpx.AsyncClient.get", new=AsyncMock(return_value=pending)):
        with pytest.raises(ExternalServiceError, match="timed out"):
            await client.run("fal-ai/model", {}, timeout_seconds=0)

    with patch("httpx.AsyncClient.post", new=AsyncMock(side_effect=httpx.ConnectError("net"))):
        with pytest.raises(ExternalServiceError, match="Network error"):
            await client.run("fal-ai/model", {})


@pytest.mark.asyncio
async def test_fal_client_download():
    ok = _http_response(200, content=b"asset")
    bad = _http_response(404)
    with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=ok)):
        assert await FalClient("k").download("https://fal/x") == b"asset"
    with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=bad)):
        with pytest.raises(ExternalServiceError, match="404"):
            await FalClient("k").download("https://fal/x")


# --------------------------------------------------------------------------
# fal.ai — image + i2v adapters
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fal_image_text_to_image_payload_and_storage():
    storage = _mock_storage()
    with patch.object(settings, "FAL_KEY", "k"):
        adapter = FalImageAdapter(storage)
    adapter.client.run = AsyncMock(return_value={"images": [{"url": "https://fal/img.png"}]})
    adapter.client.download = AsyncMock(return_value=b"img_bytes")

    res = await adapter.generate_image(_image_request())

    assert res.image_url == "test/images/scene_0.png"
    model, payload = adapter.client.run.await_args.args[:2]
    assert model == settings.FAL_IMAGE_MODEL
    assert payload["image_size"] == "portrait_16_9"
    assert payload["negative_prompt"] == "blurry"
    assert payload["seed"] == 7
    storage.upload.assert_awaited_once()


@pytest.mark.asyncio
async def test_fal_image_reference_edit_uses_kontext_model_with_data_uri():
    storage = _mock_storage()
    with patch.object(settings, "FAL_KEY", "k"):
        adapter = FalImageAdapter(storage)
    adapter.client.run = AsyncMock(return_value={"image": {"url": "https://fal/i.png"}})
    adapter.client.download = AsyncMock(return_value=b"img")

    await adapter.generate_image(_image_request(reference_image_urls=["identity/ref.png"]))

    model, payload = adapter.client.run.await_args.args[:2]
    assert model == settings.FAL_IMAGE_EDIT_MODEL
    assert payload["image_url"].startswith("data:image/png;base64,")
    assert "exact same person" in payload["prompt"]


@pytest.mark.asyncio
async def test_fal_image_no_url_in_response_raises():
    with patch.object(settings, "FAL_KEY", "k"):
        adapter = FalImageAdapter(_mock_storage())
    adapter.client.run = AsyncMock(return_value={"unexpected": True})
    with pytest.raises(ExternalServiceError, match="no image URL"):
        await adapter.generate_image(_image_request())


@pytest.mark.asyncio
async def test_fal_i2v_requires_source_image():
    with patch.object(settings, "FAL_KEY", "k"):
        adapter = FalI2VAdapter(_mock_storage())
    req = VideoGenerationRequest(prompt="move", duration_seconds=4.0, aspect_ratio="9:16")
    with pytest.raises(AdapterUnavailableError, match="source image"):
        await adapter.generate_video(req)


@pytest.mark.asyncio
async def test_fal_i2v_animates_still_and_tolerates_bad_extra_input():
    storage = _mock_storage()
    with patch.object(settings, "FAL_KEY", "k"), \
         patch.object(settings, "FAL_I2V_EXTRA_INPUT", "{not json"):
        adapter = FalI2VAdapter(storage)
        adapter.client.run = AsyncMock(return_value={"video": {"url": "https://fal/v.mp4"}})
        adapter.client.download = AsyncMock(return_value=b"mp4")
        req = VideoGenerationRequest(
            prompt="subtle camera push-in", duration_seconds=4.0, aspect_ratio="9:16",
            image_url="identity/still.png", seed=11, storage_path="test/video/scene_0.mp4",
        )
        res = await adapter.generate_video(req)

    assert res.video_url == "test/video/scene_0.mp4"
    assert res.duration_seconds == 4.0
    payload = adapter.client.run.await_args.args[1]
    assert payload["image_url"].startswith("data:image/png;base64,")
    assert payload["seed"] == 11


@pytest.mark.asyncio
async def test_fal_i2v_no_video_url_raises():
    with patch.object(settings, "FAL_KEY", "k"):
        adapter = FalI2VAdapter(_mock_storage())
    adapter.client.run = AsyncMock(return_value={"videos": []})
    req = VideoGenerationRequest(
        prompt="x", duration_seconds=2.0, aspect_ratio="9:16", image_url="still.png"
    )
    with pytest.raises(ExternalServiceError, match="no video URL"):
        await adapter.generate_video(req)
