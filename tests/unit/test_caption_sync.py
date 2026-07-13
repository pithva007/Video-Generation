"""Captions must follow the speech, not a uniform grid.

The renderer used to space every caption word evenly across its clip, so a long
word got exactly as much screen time as "a" and word-level captions drifted
against the narration. These tests pin the real behaviour: when the TTS engine
reports word timings, they are what reach the screen.
"""
import base64
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.exceptions.custom_exceptions import ExternalServiceError
from backend.app.providers.elevenlabs_tts import ElevenLabsTTSAdapter, fold_characters_to_words
from backend.app.providers.speech import SpeechGenerationRequest
from backend.app.services.render_orchestrator import map_words_to_timeline


# --- character -> word folding --------------------------------------------

def test_folding_collapses_characters_into_words():
    words = fold_characters_to_words(
        characters=list("hi there"),
        starts=[0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7],
        ends=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8],
    )

    assert [w.word for w in words] == ["hi", "there"]
    assert words[0].start_time == pytest.approx(0.0)
    assert words[0].end_time == pytest.approx(0.2)
    assert words[1].start_time == pytest.approx(0.3)
    assert words[1].end_time == pytest.approx(0.8)


def test_folding_preserves_real_word_durations():
    """The whole point: a long word must not get the same screen time as a short one."""
    # "a" spoken quickly, then "extraordinarily" spoken slowly.
    chars = list("a extraordinarily")
    starts = [0.0, 0.1] + [0.2 + i * 0.1 for i in range(15)]
    ends = [0.1, 0.2] + [0.3 + i * 0.1 for i in range(15)]

    words = fold_characters_to_words(chars, starts, ends)

    short = next(w for w in words if w.word == "a")
    long = next(w for w in words if w.word == "extraordinarily")
    short_dur = short.end_time - short.start_time
    long_dur = long.end_time - long.start_time

    assert long_dur > short_dur * 5, (
        "folding flattened the durations; captions would desync exactly as before"
    )


def test_folding_keeps_punctuation_attached():
    words = fold_characters_to_words(
        characters=list("stop! now"),
        starts=[i * 0.1 for i in range(9)],
        ends=[(i + 1) * 0.1 for i in range(9)],
    )
    assert [w.word for w in words] == ["stop!", "now"]


def test_folding_rejects_misaligned_arrays():
    """Ragged arrays would silently produce garbage timings; return nothing instead."""
    assert fold_characters_to_words(["a", "b"], [0.0], [0.1, 0.2]) == []
    assert fold_characters_to_words([], [], []) == []


def test_folding_handles_leading_and_repeated_whitespace():
    words = fold_characters_to_words(
        characters=list("  a  b "),
        starts=[i * 0.1 for i in range(7)],
        ends=[(i + 1) * 0.1 for i in range(7)],
    )
    assert [w.word for w in words] == ["a", "b"]


# --- ElevenLabs adapter ----------------------------------------------------

def _timestamped_response(characters, starts, ends, audio=b"ID3audio"):
    res = MagicMock()
    res.status_code = 200
    res.json.return_value = {
        "audio_base64": base64.b64encode(audio).decode(),
        "alignment": {
            "characters": characters,
            "character_start_times_seconds": starts,
            "character_end_times_seconds": ends,
        },
    }
    return res


@pytest.mark.asyncio
async def test_elevenlabs_returns_real_word_timestamps():
    """Previously this adapter returned word_timestamps=[] and threw the alignment away."""
    storage = MagicMock()
    adapter = ElevenLabsTTSAdapter(storage)
    adapter.api_key = "test-key"

    response = _timestamped_response(
        list("hi there"),
        [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7],
        [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8],
    )

    with patch("httpx.AsyncClient.post", AsyncMock(return_value=response)), \
         patch("backend.app.providers.elevenlabs_tts.store_bytes", AsyncMock()):
        result = await adapter.generate_speech(
            SpeechGenerationRequest(text="hi there", voice_profile_id="default")
        )

    assert [w.word for w in result.word_timestamps] == ["hi", "there"]
    # Duration comes from the alignment itself — no ffprobe subprocess needed.
    assert result.duration_seconds == pytest.approx(0.8)


@pytest.mark.asyncio
async def test_elevenlabs_calls_the_with_timestamps_endpoint():
    storage = MagicMock()
    adapter = ElevenLabsTTSAdapter(storage)
    adapter.api_key = "test-key"

    post = AsyncMock(return_value=_timestamped_response(list("hi"), [0.0, 0.1], [0.1, 0.2]))
    with patch("httpx.AsyncClient.post", post), \
         patch("backend.app.providers.elevenlabs_tts.store_bytes", AsyncMock()):
        await adapter.generate_speech(SpeechGenerationRequest(text="hi", voice_profile_id="v1"))

    assert post.call_args.args[0].endswith("/text-to-speech/v1/with-timestamps")


@pytest.mark.asyncio
async def test_elevenlabs_survives_a_null_alignment():
    """Alignment can come back null; the scene still needs a duration to cut to."""
    storage = MagicMock()
    adapter = ElevenLabsTTSAdapter(storage)
    adapter.api_key = "test-key"

    res = MagicMock()
    res.status_code = 200
    res.json.return_value = {"audio_base64": base64.b64encode(b"x" * 32000).decode(), "alignment": None}

    with patch("httpx.AsyncClient.post", AsyncMock(return_value=res)), \
         patch("backend.app.providers.elevenlabs_tts.store_bytes", AsyncMock()):
        result = await adapter.generate_speech(
            SpeechGenerationRequest(text="hi", voice_profile_id="default")
        )

    assert result.word_timestamps == []
    assert result.duration_seconds > 0, "a null alignment must not yield a zero-length scene"


# --- timeline mapping (the code that actually places captions on screen) ---

def test_timeline_uses_real_tts_timings_when_present():
    """Real alignments must reach the screen unflattened, offset onto the global timeline."""
    scene_specs = [
        # scene 0: "a" is quick, "extraordinarily" is slow — the real shape of speech.
        ("a extraordinarily", 3.0, 3.0, [
            {"word": "a", "start_time": 0.0, "end_time": 0.2},
            {"word": "extraordinarily", "start_time": 0.2, "end_time": 3.0},
        ]),
        # scene 1: starts after scene 0, so its timings must be shifted, not restarted.
        ("second scene", 2.0, 2.0, [
            {"word": "second", "start_time": 0.0, "end_time": 1.0},
            {"word": "scene", "start_time": 1.0, "end_time": 2.0},
        ]),
    ]

    words = map_words_to_timeline(scene_specs, fade_used=0.0)

    assert [w.word for w in words] == ["a", "extraordinarily", "second", "scene"]

    short = words[0].end_time - words[0].start_time
    long = words[1].end_time - words[1].start_time
    assert long > short * 10, "real durations were flattened; captions would desync"

    # Scene 1 must be pushed out by scene 0's duration, not replayed from zero.
    assert words[2].start_time == pytest.approx(3.0)
    assert words[3].end_time == pytest.approx(5.0)


def test_timeline_accounts_for_crossfade_overlap():
    """Crossfades overlap scenes, so scene i cannot start at the naive cumulative sum."""
    scene_specs = [
        ("one", 2.0, 2.0, [{"word": "one", "start_time": 0.0, "end_time": 2.0}]),
        ("two", 2.0, 2.0, [{"word": "two", "start_time": 0.0, "end_time": 2.0}]),
    ]

    words = map_words_to_timeline(scene_specs, fade_used=0.25)

    # Scene 1 starts at 2.0 - 0.25, because the crossfade eats a quarter second.
    assert words[1].start_time == pytest.approx(1.75)


def test_timeline_falls_back_to_uniform_spacing_without_tts_timings():
    """The free lanes (kokoro/piper) supply no real alignment; captions still render."""
    scene_specs = [("one two three four", 4.0, 4.0, None)]

    words = map_words_to_timeline(scene_specs, fade_used=0.0)

    assert [w.word for w in words] == ["one", "two", "three", "four"]
    durations = [round(w.end_time - w.start_time, 3) for w in words]
    assert durations == [1.0, 1.0, 1.0, 1.0], "fallback must still tile the clip exactly"


def test_timeline_mixes_lanes_without_corrupting_offsets():
    """A scene with real timings followed by one without must still chain correctly."""
    scene_specs = [
        ("hi", 1.0, 1.0, [{"word": "hi", "start_time": 0.0, "end_time": 1.0}]),
        ("a b", 2.0, 2.0, None),
    ]

    words = map_words_to_timeline(scene_specs, fade_used=0.0)

    assert words[1].word == "a"
    assert words[1].start_time == pytest.approx(1.0), "fallback scene ignored the preceding offset"
    assert words[2].end_time == pytest.approx(3.0)


@pytest.mark.asyncio
async def test_elevenlabs_malformed_payload_is_a_service_error():
    storage = MagicMock()
    adapter = ElevenLabsTTSAdapter(storage)
    adapter.api_key = "test-key"

    res = MagicMock()
    res.status_code = 200
    res.json.return_value = {"unexpected": "shape"}

    with patch("httpx.AsyncClient.post", AsyncMock(return_value=res)):
        with pytest.raises(ExternalServiceError, match="malformed"):
            await adapter.generate_speech(
                SpeechGenerationRequest(text="hi", voice_profile_id="default")
            )
