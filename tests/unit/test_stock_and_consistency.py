"""Unit coverage for the Pexels stock source and the consistency-engine
image chain (services/consistency.py).
"""
from io import BytesIO
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.models.campaign import IdentityKit
from backend.app.providers.asset_source import (
    AssetSourceRequest,
    PexelsAssetSourceProvider,
)
from backend.app.providers.image import ImageGenerationResponse
from backend.app.services import consistency
from backend.app.services.consistency import (
    _build_image_chain,
    apply_kit_to_prompt,
    generate_consistent_image,
    load_identity_kit,
    strip_urls_from_prompt,
)


def _mock_storage():
    storage = MagicMock(spec=["upload", "download"])
    storage.upload = AsyncMock(return_value="stored.png")
    storage.download = AsyncMock(return_value=BytesIO(b"x"))
    return storage


# --------------------------------------------------------------------------
# Pexels
# --------------------------------------------------------------------------

def _pexels_photo_payload():
    return {"photos": [
        {"alt": "bee on flower", "src": {"original": "https://images.pexels.com/p1.jpg"},
         "url": "https://www.pexels.com/photo/1", "width": 4000, "height": 6000},
    ]}


def _pexels_video_payload():
    return {"videos": [
        {"url": "https://www.pexels.com/video/1", "width": 1080, "height": 1920,
         "video_files": [
             {"width": 360, "height": 640, "link": "https://videos.pexels.com/tiny.mp4"},
             {"width": 1080, "height": 1920, "link": "https://videos.pexels.com/hd.mp4"},
             {"width": 2160, "height": 3840, "link": "https://videos.pexels.com/4k.mp4"},
         ]},
    ]}


@pytest.mark.asyncio
async def test_pexels_without_key_returns_mock_assets():
    provider = PexelsAssetSourceProvider(api_key="")
    res = await provider.find_assets(AssetSourceRequest(keywords=["bees"]))
    types = sorted(a.asset_type for a in res.assets)
    assert types == ["image", "video_clip"]
    assert all(a.license_status == "licensed" for a in res.assets)


@pytest.mark.asyncio
async def test_pexels_maps_photos_and_picks_best_1080p_video_rendition():
    provider = PexelsAssetSourceProvider(api_key="pexels_key")

    async def fake_get(self, url, headers=None, params=None):
        assert headers["Authorization"] == "pexels_key"
        assert params["orientation"] == "portrait"
        body = _pexels_photo_payload() if "/v1/search" in url else _pexels_video_payload()
        return MagicMock(status_code=200, json=MagicMock(return_value=body))

    with patch("httpx.AsyncClient.get", new=fake_get):
        res = await provider.find_assets(
            AssetSourceRequest(keywords=["bees"], max_results_per_keyword=3, orientation="portrait")
        )

    images = [a for a in res.assets if a.asset_type == "image"]
    videos = [a for a in res.assets if a.asset_type == "video_clip"]
    assert images[0].url == "https://images.pexels.com/p1.jpg"
    assert "bee on flower" in images[0].title
    # the 1080p rendition wins over both the 360p and the >2048px 4K one
    assert videos[0].url == "https://videos.pexels.com/hd.mp4"


@pytest.mark.asyncio
async def test_pexels_non_200_and_network_errors_yield_empty_lists():
    provider = PexelsAssetSourceProvider(api_key="pexels_key")

    bad = MagicMock(status_code=429, text="rate limited")
    with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=bad)):
        res = await provider.find_assets(AssetSourceRequest(keywords=["bees"]))
    assert res.assets == []

    # per-keyword network failures are swallowed per-search (logged, empty)
    with patch("httpx.AsyncClient.get", new=AsyncMock(side_effect=OSError("net down"))):
        res = await provider.find_assets(AssetSourceRequest(keywords=["bees"]))
    assert res.assets == []


@pytest.mark.asyncio
async def test_pexels_deduplicates_by_url():
    provider = PexelsAssetSourceProvider(api_key="key")
    payload = _pexels_photo_payload()

    async def fake_get(self, url, headers=None, params=None):
        body = payload if "/v1/search" in url else {"videos": []}
        return MagicMock(status_code=200, json=MagicMock(return_value=body))

    with patch("httpx.AsyncClient.get", new=fake_get):
        res = await provider.find_assets(AssetSourceRequest(keywords=["bees", "honey bees"]))
    # same photo returned for both keywords → one asset
    assert len(res.assets) == 1


# --------------------------------------------------------------------------
# consistency engine
# --------------------------------------------------------------------------

def _kit(**overrides) -> IdentityKit:
    fields = dict(character_card="Maya, 30s beekeeper", style_bible="golden hour 35mm",
                  negative_prompt="text", seed=1234, reference_image_url="identity/ref.png")
    fields.update(overrides)
    return IdentityKit(**fields)


def test_strip_urls_from_prompt_removes_llm_written_asset_links():
    # regression: the planner LLM wrote research stock URLs into visual
    # prompts, which 404'd pollinations (raw slashes) and polluted every
    # provider's prompt with un-renderable text.
    dirty = (
        "Aerial shot of a bee hive, using video clip from "
        "https://videos.pexels.com/video-files/6486435/6486435-hd_1080_2048_30fps.mp4\n"
        "Warm golden light."
    )
    cleaned = strip_urls_from_prompt(dirty)
    assert "http" not in cleaned and "pexels" not in cleaned
    assert cleaned.startswith("Aerial shot of a bee hive")
    assert "Warm golden light." in cleaned
    # prompts without URLs pass through intact
    assert strip_urls_from_prompt("Macro shot, 50mm lens") == "Macro shot, 50mm lens"


@pytest.mark.asyncio
async def test_generate_consistent_image_sanitizes_prompt_before_dispatch():
    adapter = MagicMock()
    adapter.generate_image = AsyncMock(return_value=ImageGenerationResponse(
        image_url="s.png", generation_id="1", seed=1, latency_seconds=0.1))
    with patch.object(consistency, "_build_image_chain", return_value=[("pollinations", adapter)]):
        await generate_consistent_image(
            _mock_storage(), "Bees, from https://images.pexels.com/x.jpeg", "", "9:16", "s.png", kit=None
        )
    sent = adapter.generate_image.await_args.args[0].prompt
    assert "http" not in sent


def test_apply_kit_to_prompt_injects_card_verbatim():
    assert apply_kit_to_prompt("A shot of hives", None) == "A shot of hives"
    out = apply_kit_to_prompt("A shot of hives", _kit())
    assert out.startswith("A shot of hives")
    assert "Maya, 30s beekeeper" in out
    assert "golden hour 35mm" in out


def test_load_identity_kit_paths(db_session):
    project = MagicMock(identity_kit_id=None)
    assert load_identity_kit(db_session, project) is None


def test_build_image_chain_orders_reference_capable_first():
    storage = _mock_storage()
    with patch.object(settings, "IMAGE_PROVIDER", "auto"), \
         patch.object(settings, "GEMINI_API_KEY", "g"), \
         patch.object(settings, "FAL_KEY", "f"), \
         patch.object(settings, "FLUX_API_URL", "http://flux"), \
         patch.object(settings, "POLLINATIONS_ENABLED", True):
        names = [name for name, _ in _build_image_chain(storage, has_reference=True)]
    assert names == ["gemini", "fal", "flux", "pollinations"]


def test_build_image_chain_respects_pinned_provider():
    storage = _mock_storage()
    with patch.object(settings, "IMAGE_PROVIDER", "pollinations"), \
         patch.object(settings, "GEMINI_API_KEY", "g"), \
         patch.object(settings, "FAL_KEY", "f"), \
         patch.object(settings, "POLLINATIONS_ENABLED", True):
        names = [name for name, _ in _build_image_chain(storage, has_reference=False)]
    assert names == ["pollinations"]


@pytest.mark.asyncio
async def test_generate_consistent_image_no_chain_returns_none_pair():
    with patch.object(settings, "IMAGE_PROVIDER", "auto"), \
         patch.object(settings, "GEMINI_API_KEY", None), \
         patch.object(settings, "FAL_KEY", None), \
         patch.object(settings, "FLUX_API_URL", None), \
         patch.object(settings, "POLLINATIONS_ENABLED", False):
        out = await generate_consistent_image(_mock_storage(), "p", "", "9:16", "path.png", kit=None)
    assert out == (None, None)


@pytest.mark.asyncio
async def test_generate_consistent_image_falls_through_chain_and_reports_winner():
    failing = MagicMock()
    failing.generate_image = AsyncMock(side_effect=ExternalServiceError("quota"))
    winning = MagicMock()
    winning.generate_image = AsyncMock(return_value=ImageGenerationResponse(
        image_url="scenes/s0.png", generation_id="1", seed=1234, latency_seconds=0.2))

    kit = _kit()
    with patch.object(consistency, "_build_image_chain",
                      return_value=[("gemini", failing), ("pollinations", winning)]):
        path, provider = await generate_consistent_image(
            _mock_storage(), "prompt", "neg", "9:16", "scenes/s0.png", kit=kit
        )

    assert (path, provider) == ("scenes/s0.png", "pollinations")
    # the kit's pinned seed and reference travel with the request
    req = winning.generate_image.await_args.args[0]
    assert req.seed == 1234
    assert req.reference_image_urls == ["identity/ref.png"]


@pytest.mark.asyncio
async def test_generate_consistent_image_all_failing_returns_none_pair():
    dead = MagicMock()
    dead.generate_image = AsyncMock(side_effect=AdapterUnavailableError("no key"))
    with patch.object(consistency, "_build_image_chain", return_value=[("fal", dead)]):
        out = await generate_consistent_image(_mock_storage(), "p", "", "9:16", "s.png", kit=None)
    assert out == (None, None)
