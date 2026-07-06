"""Unit coverage for the TTS adapters (elevenlabs, kokoro_local) and the
free HF Space LTX-Video provider. Network/model layers are mocked; the
adapters' request shaping, fallback ordering and storage writes are real.
"""
import sys
import types
from io import BytesIO
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.providers.elevenlabs_tts import ElevenLabsTTSAdapter
from backend.app.providers.hf_space_video import HFSpaceVideoProvider
from backend.app.providers.kokoro_local import KokoroLocalProvider
from backend.app.providers.speech import SpeechGenerationRequest
from backend.app.providers.video import VideoGenerationRequest


def _mock_storage():
    storage = MagicMock(spec=["upload", "download"])
    storage.upload = AsyncMock(side_effect=lambda path, data, mime: path)
    storage.download = AsyncMock(return_value=BytesIO(b"bytes"))
    return storage


def _speech_request(**overrides):
    defaults = dict(
        text="Bees can recognize human faces.",
        voice_profile_id="pinned_voice_123",
        storage_path="test/voice/scene_0.mp3",
    )
    defaults.update(overrides)
    return SpeechGenerationRequest(**defaults)


# --------------------------------------------------------------------------
# ElevenLabs
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_elevenlabs_requires_api_key():
    with patch.object(settings, "ELEVENLABS_API_KEY", None):
        adapter = ElevenLabsTTSAdapter(_mock_storage())
        with pytest.raises(AdapterUnavailableError):
            await adapter.generate_speech(_speech_request())


@pytest.mark.asyncio
async def test_elevenlabs_success_pins_kit_voice():
    storage = _mock_storage()
    res_ok = MagicMock(status_code=200, content=b"mp3_bytes")
    with patch.object(settings, "ELEVENLABS_API_KEY", "xi_key"), \
         patch("httpx.AsyncClient.post", new=AsyncMock(return_value=res_ok)) as mock_post, \
         patch.object(ElevenLabsTTSAdapter, "_probe_duration", return_value=2.5):
        adapter = ElevenLabsTTSAdapter(storage)
        res = await adapter.generate_speech(_speech_request())

    assert res.audio_url == "test/voice/scene_0.mp3"
    assert res.duration_seconds == 2.5
    assert res.word_timestamps == []  # whisper aligns downstream
    # the kit-pinned voice_id ends up in the URL, not the generic default
    assert "/text-to-speech/pinned_voice_123" in mock_post.await_args.args[0]
    storage.upload.assert_awaited_once()


@pytest.mark.asyncio
async def test_elevenlabs_generic_voice_falls_back_to_configured_default():
    res_ok = MagicMock(status_code=200, content=b"mp3")
    with patch.object(settings, "ELEVENLABS_API_KEY", "xi_key"), \
         patch.object(settings, "ELEVENLABS_VOICE_ID", "workspace_default_voice"), \
         patch("httpx.AsyncClient.post", new=AsyncMock(return_value=res_ok)) as mock_post, \
         patch.object(ElevenLabsTTSAdapter, "_probe_duration", return_value=1.0):
        adapter = ElevenLabsTTSAdapter(_mock_storage())
        await adapter.generate_speech(_speech_request(voice_profile_id="default", storage_path=None))
    assert "/text-to-speech/workspace_default_voice" in mock_post.await_args.args[0]


@pytest.mark.asyncio
async def test_elevenlabs_http_and_network_errors():
    with patch.object(settings, "ELEVENLABS_API_KEY", "xi_key"):
        adapter = ElevenLabsTTSAdapter(_mock_storage())
        bad = MagicMock(status_code=401, text="unauthorized")
        with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=bad)):
            with pytest.raises(ExternalServiceError, match="401"):
                await adapter.generate_speech(_speech_request())
        with patch("httpx.AsyncClient.post", new=AsyncMock(side_effect=httpx.ConnectError("net"))):
            with pytest.raises(ExternalServiceError, match="Network error"):
                await adapter.generate_speech(_speech_request())


def test_elevenlabs_probe_duration_estimates_on_ffprobe_failure():
    adapter = ElevenLabsTTSAdapter(_mock_storage())
    with patch("backend.app.providers.elevenlabs_tts.subprocess.run", side_effect=OSError("no ffprobe")):
        # 32000 bytes / 16000.0 = 2.0s estimate
        assert adapter._probe_duration(b"x" * 32000) == 2.0


def test_elevenlabs_probe_duration_parses_ffprobe_output():
    adapter = ElevenLabsTTSAdapter(_mock_storage())
    proc = MagicMock(stdout="3.21\n")
    with patch("backend.app.providers.elevenlabs_tts.subprocess.run", return_value=proc):
        assert adapter._probe_duration(b"mp3") == 3.21


# --------------------------------------------------------------------------
# Kokoro (local ONNX)
# --------------------------------------------------------------------------

@pytest.fixture
def kokoro_singleton_reset():
    KokoroLocalProvider._kokoro_instance = None
    yield
    KokoroLocalProvider._kokoro_instance = None


@pytest.mark.asyncio
async def test_kokoro_missing_model_files_is_unavailable(kokoro_singleton_reset, tmp_path):
    adapter = KokoroLocalProvider(
        _mock_storage(),
        model_path=str(tmp_path / "missing.onnx"),
        voices_path=str(tmp_path / "missing.bin"),
    )
    with pytest.raises(AdapterUnavailableError, match="model files not found"):
        await adapter.generate_speech(_speech_request())


@pytest.mark.asyncio
async def test_kokoro_success_synthesizes_and_distributes_word_timestamps(kokoro_singleton_reset, tmp_path):
    model = tmp_path / "kokoro.onnx"
    voices = tmp_path / "voices.bin"
    model.write_bytes(b"onnx")
    voices.write_bytes(b"voices")

    # 2 seconds of 16kHz audio → duration 2.0
    fake_engine = MagicMock()
    fake_engine.create.return_value = ([0.0] * 32000, 16000)
    fake_kokoro_mod = types.ModuleType("kokoro_onnx")
    fake_kokoro_mod.Kokoro = MagicMock(return_value=fake_engine)

    def fake_sf_write(buf, samples, rate, format):
        buf.write(b"RIFF_fake_wav")
    fake_sf_mod = types.ModuleType("soundfile")
    fake_sf_mod.write = fake_sf_write

    storage = _mock_storage()
    with patch.dict(sys.modules, {"kokoro_onnx": fake_kokoro_mod, "soundfile": fake_sf_mod}):
        adapter = KokoroLocalProvider(storage, model_path=str(model), voices_path=str(voices))
        res = await adapter.generate_speech(
            _speech_request(text="Bees can recognize faces", storage_path="test/voice/s0.wav")
        )

    assert res.audio_url == "test/voice/s0.wav"
    assert res.duration_seconds == 2.0
    # 4 words spread evenly across the measured 2s
    assert len(res.word_timestamps) == 4
    assert res.word_timestamps[0].start_time == 0.0
    assert res.word_timestamps[-1].end_time == 2.0
    fake_kokoro_mod.Kokoro.assert_called_once_with(str(model), str(voices))
    storage.upload.assert_awaited_once()

    # singleton reuse: second call must NOT rebuild the ONNX session
    with patch.dict(sys.modules, {"kokoro_onnx": fake_kokoro_mod, "soundfile": fake_sf_mod}):
        await adapter.generate_speech(_speech_request(text="Again", storage_path="test/voice/s1.wav"))
    fake_kokoro_mod.Kokoro.assert_called_once()


@pytest.mark.asyncio
async def test_kokoro_engine_failure_wraps_external_error(kokoro_singleton_reset, tmp_path):
    model = tmp_path / "kokoro.onnx"
    voices = tmp_path / "voices.bin"
    model.write_bytes(b"onnx")
    voices.write_bytes(b"voices")
    fake_engine = MagicMock()
    fake_engine.create.side_effect = RuntimeError("onnx blew up")
    fake_mod = types.ModuleType("kokoro_onnx")
    fake_mod.Kokoro = MagicMock(return_value=fake_engine)

    with patch.dict(sys.modules, {"kokoro_onnx": fake_mod}):
        adapter = KokoroLocalProvider(_mock_storage(), model_path=str(model), voices_path=str(voices))
        with pytest.raises(ExternalServiceError, match="Kokoro local generation failed"):
            await adapter.generate_speech(_speech_request())


# --------------------------------------------------------------------------
# HF Space (LTX-Video on free ZeroGPU)
# --------------------------------------------------------------------------

def _video_request(**overrides):
    defaults = dict(prompt="honey dripping macro shot", duration_seconds=4.0,
                    aspect_ratio="9:16", seed=5, storage_path="test/video/s0.mp4")
    defaults.update(overrides)
    return VideoGenerationRequest(**defaults)


@pytest.mark.asyncio
async def test_hf_space_requires_configured_spaces():
    adapter = HFSpaceVideoProvider(_mock_storage(), hf_token=None, space_ids="")
    with pytest.raises(AdapterUnavailableError, match="HF_VIDEO_SPACES"):
        await adapter.generate_video(_video_request())


@pytest.mark.asyncio
async def test_hf_space_success_uploads_clip_and_clamps_duration(tmp_path):
    clip = tmp_path / "ltx_out.mp4"
    clip.write_bytes(b"mp4_bytes")
    storage = _mock_storage()

    fake_client = MagicMock()
    fake_client.predict.return_value = ({"video": str(clip)}, 99)

    adapter = HFSpaceVideoProvider(storage, hf_token="hf_x", space_ids="Lightricks/ltx-video-distilled")
    with patch.object(HFSpaceVideoProvider, "_get_client", return_value=fake_client):
        res = await adapter.generate_video(_video_request(duration_seconds=30.0))

    assert res.video_url == "test/video/s0.mp4"
    assert res.seed == 99
    assert res.duration_seconds == 8.5  # clamped to the Space's slider maximum
    kwargs = fake_client.predict.call_args.kwargs
    assert kwargs["height_ui"] == 832.0 and kwargs["width_ui"] == 480.0  # 9:16
    assert kwargs["seed_ui"] == 5
    storage.upload.assert_awaited_once()


@pytest.mark.asyncio
async def test_hf_space_16_9_dimensions_and_fallback_across_spaces(tmp_path):
    clip = tmp_path / "out.mp4"
    clip.write_bytes(b"mp4")
    storage = _mock_storage()

    failing = MagicMock()
    failing.predict.side_effect = RuntimeError("ZeroGPU quota exceeded")
    working = MagicMock()
    working.predict.return_value = (str(clip), None)  # plain-path result shape

    adapter = HFSpaceVideoProvider(storage, hf_token=None, space_ids="dead/space, live/space")
    with patch.object(HFSpaceVideoProvider, "_get_client", side_effect=[failing, working]):
        res = await adapter.generate_video(_video_request(aspect_ratio="16:9", seed=-1))

    assert res.seed == 42  # unpinned seed default
    kwargs = working.predict.call_args.kwargs
    assert kwargs["height_ui"] == 480.0 and kwargs["width_ui"] == 832.0


@pytest.mark.asyncio
async def test_hf_space_all_spaces_failing_raises_last_error():
    dead = MagicMock()
    dead.predict.side_effect = RuntimeError("space is down")
    adapter = HFSpaceVideoProvider(_mock_storage(), hf_token=None, space_ids="a/b,c/d")
    with patch.object(HFSpaceVideoProvider, "_get_client", return_value=dead):
        with pytest.raises(ExternalServiceError, match="All configured HF Spaces failed"):
            await adapter.generate_video(_video_request())


@pytest.mark.asyncio
async def test_hf_space_timeout_falls_through():
    import asyncio as aio

    async def fake_wait_for(coro, timeout):
        coro.close()  # dispose the un-run predict coroutine cleanly
        raise aio.TimeoutError

    adapter = HFSpaceVideoProvider(_mock_storage(), hf_token=None, space_ids="slow/space")
    with patch.object(HFSpaceVideoProvider, "_get_client", return_value=MagicMock()), \
         patch("backend.app.providers.hf_space_video.asyncio.wait_for", new=fake_wait_for):
        with pytest.raises(ExternalServiceError, match="All configured HF Spaces failed"):
            await adapter.generate_video(_video_request())


@pytest.mark.asyncio
async def test_hf_space_empty_video_output_falls_through():
    fake_client = MagicMock()
    fake_client.predict.return_value = ({"video": None}, 1)
    adapter = HFSpaceVideoProvider(_mock_storage(), hf_token=None, space_ids="a/b")
    with patch.object(HFSpaceVideoProvider, "_get_client", return_value=fake_client):
        with pytest.raises(ExternalServiceError, match="All configured HF Spaces failed"):
            await adapter.generate_video(_video_request())
