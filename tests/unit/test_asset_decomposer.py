"""One prompt cannot serve both a diffusion model and a video model.

The failure this prevents is concrete and was observed in a real render: asking the
image model for holographic/UI/text elements makes it emit garbled pseudo-lettering,
which reads as "AI generated" at a glance and destroys the realism the pipeline exists
to buy. These tests pin the separation, including the code-level safety net for when
the LLM ignores the instruction.
"""
import json
from unittest.mock import AsyncMock

import pytest

from backend.app.exceptions.custom_exceptions import ExternalServiceError
from backend.app.providers.llm import LLMCompletionResponse
from backend.app.services.asset_decomposer import AssetDecomposer, _DIGITAL_LEAKS, _strip_leaks


def _llm(payload) -> AsyncMock:
    llm = AsyncMock()
    llm.complete.return_value = LLMCompletionResponse(
        content=json.dumps(payload) if not isinstance(payload, str) else payload,
        raw_response={},
        prompt_tokens=1,
        completion_tokens=1,
        latency_seconds=0.0,
    )
    return llm


def _one(**scene) -> dict:
    """Wraps a single decomposed scene in the batched response envelope."""
    scene.setdefault("scene_index", 0)
    return {"scenes": [scene]}


async def _decompose(llm, concept="A man reviews his bank statement"):
    """Runs the batched decomposer on one scene and returns just that scene."""
    out = await AssetDecomposer(llm).decompose_scenes(
        scenes=[{
            "scene_index": 0,
            "visual_description": concept,
            "narration_text": "Hidden fees are eating your savings.",
            "duration_seconds": 5.0,
        }],
        style="cinematic",
        aspect_ratio="9:16",
    )
    return out[0]


# --- the core separation ---------------------------------------------------

@pytest.mark.asyncio
async def test_image_and_video_get_different_prompts():
    llm = _llm(_one(
        image_prompt="Man in navy suit at a desk. Soft window light, 35mm lens, shallow depth of field.",
        video_prompt="Man at desk, slow blink and a subtle frown. Slow dolly-in, medium shot.",
        overlay_instructions=[],
    ))

    assets = await _decompose(llm)

    assert assets.image_prompt != assets.video_prompt
    assert "35mm" in assets.image_prompt       # lens language -> still model only
    assert "dolly-in" in assets.video_prompt   # camera verbs -> video model only
    assert "dolly" not in assets.image_prompt.lower()


@pytest.mark.asyncio
async def test_digital_elements_are_routed_to_overlays_not_the_still():
    llm = _llm(_one(
        image_prompt="Man in navy suit at a desk. Soft window light, 35mm lens.",
        video_prompt="Man at desk, looking down. Slow push forward, medium shot.",
        overlay_instructions=[
            "Floating data streams around the subject",
            "Glowing AI interface fading in at 3 seconds",
        ],
    ))

    assets = await _decompose(llm)

    assert len(assets.overlay_instructions) == 2
    for banned in ("data stream", "interface", "glowing"):
        assert banned not in assets.image_prompt.lower()


# --- batching (the token constraint) ---------------------------------------

@pytest.mark.asyncio
async def test_every_scene_is_decomposed_in_a_single_llm_call():
    """Per-scene calls would make planning cost 1+N per video and drain the free tier."""
    llm = _llm({"scenes": [
        {"scene_index": 0, "image_prompt": "Desk, window light.", "video_prompt": "Slow push in."},
        {"scene_index": 1, "image_prompt": "Chart on paper, overhead.", "video_prompt": "Slow pan left."},
        {"scene_index": 2, "image_prompt": "Man closing laptop.", "video_prompt": "Static shot."},
    ]})

    out = await AssetDecomposer(llm).decompose_scenes(
        scenes=[
            {"scene_index": i, "visual_description": f"scene {i}", "narration_text": "x", "duration_seconds": 3.0}
            for i in range(3)
        ],
        style="cinematic",
        aspect_ratio="9:16",
    )

    assert llm.complete.await_count == 1, "decomposition must not cost one call per scene"
    assert set(out) == {0, 1, 2}
    assert out[1].video_prompt == "Slow pan left."


@pytest.mark.asyncio
async def test_a_scene_the_llm_skipped_is_omitted_so_the_caller_can_fall_back():
    llm = _llm({"scenes": [
        {"scene_index": 0, "image_prompt": "Desk.", "video_prompt": "Push in."},
        {"scene_index": 1, "image_prompt": "", "video_prompt": ""},  # unusable
    ]})

    out = await AssetDecomposer(llm).decompose_scenes(
        scenes=[
            {"scene_index": 0, "visual_description": "a", "narration_text": "x", "duration_seconds": 3.0},
            {"scene_index": 1, "visual_description": "b", "narration_text": "y", "duration_seconds": 3.0},
        ],
        style="cinematic",
        aspect_ratio="9:16",
    )

    assert set(out) == {0}, "an unusable scene must be omitted, not silently half-filled"


# --- the safety net (LLMs leak) --------------------------------------------

@pytest.mark.asyncio
async def test_holographic_language_leaking_into_the_still_is_stripped():
    """The system prompt forbids this, but models leak — enforce the contract in code.

    A single "holographic" in the still prompt costs the realism of the entire scene.
    """
    llm = _llm(_one(
        image_prompt="Man in navy suit at a desk, holographic charts floating above his hands. Soft window light, 35mm lens.",
        video_prompt="Man at desk. Slow dolly-in, medium shot.",
        overlay_instructions=[],
    ))

    assets = await _decompose(llm)

    assert "holographic" not in assets.image_prompt.lower()
    assert "35mm lens" in assets.image_prompt, "stripping a leak must not gut the usable prompt"


@pytest.mark.asyncio
async def test_on_screen_text_leaking_into_the_still_is_stripped():
    """Diffusion models cannot render legible type. Asked for text, they emit gibberish."""
    llm = _llm(_one(
        image_prompt="Bank statement on a desk, on-screen text reading 'HIDDEN FEES'. Overhead shot, natural light.",
        video_prompt="Slow push forward over the desk.",
        overlay_instructions=[],
    ))

    assets = await _decompose(llm)

    assert "on-screen text" not in assets.image_prompt.lower()
    assert "hidden fees" not in assets.image_prompt.lower()


def test_stripping_removes_the_whole_clause_not_just_the_word():
    """Deleting the bare word leaves the steering language behind.

    "a glowing hologram of a rising chart" -> "a glowing of a rising chart" is still
    nonsense AND still points the model at the thing we were trying to avoid.
    """
    cleaned = _strip_leaks(
        "Man at a desk, a glowing hologram of a rising chart above him, warm window light.",
        _DIGITAL_LEAKS,
        "digital",
    )

    assert "hologram" not in cleaned
    assert "glowing" not in cleaned, "the clause survived; only the keyword was removed"
    assert "warm window light" in cleaned


def test_stripping_never_returns_an_empty_prompt():
    """A prompt stripped to nothing is worse than a leaky one — the model gets no subject."""
    assert _strip_leaks("Holographic interface.", _DIGITAL_LEAKS, "digital").strip()


# --- failure paths ---------------------------------------------------------

@pytest.mark.asyncio
async def test_no_usable_scenes_is_a_service_error():
    llm = _llm({"scenes": [{"scene_index": 0, "image_prompt": "", "video_prompt": ""}]})
    with pytest.raises(ExternalServiceError, match="no usable scenes"):
        await _decompose(llm)


@pytest.mark.asyncio
async def test_non_json_output_is_a_service_error():
    llm = _llm("not json at all")
    with pytest.raises(ExternalServiceError, match="non-JSON"):
        await _decompose(llm)


@pytest.mark.asyncio
async def test_overlays_default_to_empty_and_are_never_invented():
    llm = _llm(_one(
        image_prompt="Man at a desk. Window light, 35mm lens.",
        video_prompt="Slow dolly-in.",
    ))

    assets = await _decompose(llm)
    assert assets.overlay_instructions == []


@pytest.mark.asyncio
async def test_a_non_list_overlay_field_is_coerced_not_crashed():
    llm = _llm(_one(
        image_prompt="Man at a desk. Window light.",
        video_prompt="Slow dolly-in.",
        overlay_instructions="A single logo at the end",
    ))

    assets = await _decompose(llm)
    assert assets.overlay_instructions == ["A single logo at the end"]
