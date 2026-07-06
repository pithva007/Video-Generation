"""Task 6 units: Piper TTS adapter (alternative free voice; Kokoro stays default)."""
import sys
import types
import wave
from io import BytesIO
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.providers.piper_tts import PiperTTSProvider
from backend.app.providers.speech import SpeechGenerationRequest


def _mock_storage():
    storage = MagicMock(spec=["upload", "download"])
    storage.upload = AsyncMock(side_effect=lambda p, d, m: p)
    return storage


def _request(**overrides):
    defaults = dict(text="Bees can recognize human faces", voice_profile_id="v",
                    storage_path="test/voice/s0.wav")
    defaults.update(overrides)
    return SpeechGenerationRequest(**defaults)


def _real_wav_bytes(duration=1.0, rate=16000):
    buf = BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * duration))
    return buf.getvalue()


@pytest.fixture
def piper_singleton_reset():
    PiperTTSProvider._voice_instance = None
    yield
    PiperTTSProvider._voice_instance = None


def test_resolve_voice_path_prefers_explicit_then_cache(tmp_path):
    with patch.object(settings, "PIPER_VOICE_PATH", "/models/en_US.onnx"):
        assert PiperTTSProvider(_mock_storage()).voice_path == "/models/en_US.onnx"

    cache = tmp_path / "piper"
    cache.mkdir()
    (cache / "b_voice.onnx").write_bytes(b"x")
    (cache / "a_voice.onnx").write_bytes(b"x")
    with patch.object(settings, "PIPER_VOICE_PATH", ""), \
         patch.object(settings, "MODEL_CACHE_DIR", str(tmp_path)):
        assert PiperTTSProvider(_mock_storage()).voice_path.endswith("a_voice.onnx")


@pytest.mark.asyncio
async def test_missing_model_raises_unavailable_so_kokoro_stays_the_lane(piper_singleton_reset, tmp_path):
    adapter = PiperTTSProvider(_mock_storage(), voice_path=str(tmp_path / "absent.onnx"))
    with pytest.raises(AdapterUnavailableError, match="voice model not found"):
        await adapter.generate_speech(_request())


@pytest.mark.asyncio
async def test_success_synthesizes_and_distributes_timestamps(piper_singleton_reset, tmp_path):
    model = tmp_path / "voice.onnx"
    model.write_bytes(b"onnx")

    fake_voice = MagicMock()
    def fake_synth(text, wav_file):
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(16000)
        wav_file.writeframes(b"\x00\x00" * 16000)  # 1.0s
    fake_voice.synthesize.side_effect = fake_synth

    fake_piper = types.ModuleType("piper")
    fake_voice_mod = types.ModuleType("piper.voice")
    fake_voice_mod.PiperVoice = MagicMock(load=MagicMock(return_value=fake_voice))
    fake_piper.voice = fake_voice_mod

    storage = _mock_storage()
    with patch.dict(sys.modules, {"piper": fake_piper, "piper.voice": fake_voice_mod}):
        adapter = PiperTTSProvider(storage, voice_path=str(model))
        res = await adapter.generate_speech(_request(text="Bees recognize faces"))

    assert res.audio_url == "test/voice/s0.wav"
    assert res.duration_seconds == 1.0
    assert len(res.word_timestamps) == 3
    assert res.word_timestamps[0].start_time == 0.0
    assert res.word_timestamps[-1].end_time == 1.0
    fake_voice_mod.PiperVoice.load.assert_called_once_with(str(model))
    storage.upload.assert_awaited_once()


@pytest.mark.asyncio
async def test_synthesis_error_wraps_external(piper_singleton_reset, tmp_path):
    model = tmp_path / "voice.onnx"
    model.write_bytes(b"onnx")
    fake_voice = MagicMock()
    fake_voice.synthesize.side_effect = RuntimeError("onnx crash")
    fake_piper = types.ModuleType("piper")
    fake_voice_mod = types.ModuleType("piper.voice")
    fake_voice_mod.PiperVoice = MagicMock(load=MagicMock(return_value=fake_voice))
    fake_piper.voice = fake_voice_mod

    with patch.dict(sys.modules, {"piper": fake_piper, "piper.voice": fake_voice_mod}):
        adapter = PiperTTSProvider(_mock_storage(), voice_path=str(model))
        with pytest.raises(ExternalServiceError, match="Piper TTS generation failed"):
            await adapter.generate_speech(_request())
