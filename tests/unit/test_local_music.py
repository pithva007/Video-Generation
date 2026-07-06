"""Task 5 units: deterministic selection + loop/trim for the local music library."""
from io import BytesIO
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.providers.local_music import LocalMusicLibraryAdapter
from backend.app.providers.music import MusicGenerationRequest


def _mock_storage():
    storage = MagicMock(spec=["upload", "download"])
    storage.upload = AsyncMock(side_effect=lambda p, d, m: p)
    return storage


def _request(**overrides):
    defaults = dict(prompt="bed", duration_seconds=15.0, style="cinematic",
                    seed=7, storage_path="test/music/bg_track.mp3")
    defaults.update(overrides)
    return MusicGenerationRequest(**defaults)


def _library(tmp_path, style_files=(), root_files=()):
    style_dir = tmp_path / "cinematic"
    style_dir.mkdir(parents=True, exist_ok=True)
    for name in style_files:
        (style_dir / name).write_bytes(b"mp3")
    for name in root_files:
        (tmp_path / name).write_bytes(b"mp3")
    return str(tmp_path)


def test_pick_track_prefers_style_folder_and_is_seed_deterministic(tmp_path):
    lib = _library(tmp_path, style_files=("a.mp3", "b.mp3", "c.mp3"), root_files=("root.mp3",))
    adapter = LocalMusicLibraryAdapter(_mock_storage(), library_dir=lib)
    picked = adapter._pick_track(_request(seed=7))
    assert picked.endswith("cinematic/b.mp3")  # 7 % 3 == 1 → sorted()[1]
    # same seed → same track, different seed → can differ but stays in style pool
    assert adapter._pick_track(_request(seed=7)) == picked
    assert "cinematic/" in adapter._pick_track(_request(seed=8))


def test_pick_track_falls_back_to_root_pool(tmp_path):
    lib = _library(tmp_path, root_files=("only.mp3",))
    adapter = LocalMusicLibraryAdapter(_mock_storage(), library_dir=lib)
    assert adapter._pick_track(_request(style="unknown_style")).endswith("only.mp3")


def test_empty_library_raises_unavailable_for_silent_fallback(tmp_path):
    adapter = LocalMusicLibraryAdapter(_mock_storage(), library_dir=str(tmp_path))
    with pytest.raises(AdapterUnavailableError, match="No local music tracks"):
        adapter._pick_track(_request())


@pytest.mark.asyncio
async def test_generate_music_loops_trims_and_uploads(tmp_path):
    lib = _library(tmp_path, style_files=("bed.mp3",))
    storage = _mock_storage()
    adapter = LocalMusicLibraryAdapter(storage, library_dir=lib)

    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        # the adapter reads back the ffmpeg output file — write one
        with open(cmd[-1], "wb") as f:
            f.write(b"trimmed_mp3")
        return MagicMock(returncode=0, stderr="")

    with patch("backend.app.providers.local_music.subprocess.run", side_effect=fake_run):
        res = await adapter.generate_music(_request(duration_seconds=15.0))

    assert res.audio_url == "test/music/bg_track.mp3"
    assert res.generation_id == "gen_localmusic_bed"
    cmd = captured["cmd"]
    # loops infinitely, trims to the job duration, fades out the tail
    assert "-stream_loop" in cmd and cmd[cmd.index("-stream_loop") + 1] == "-1"
    assert "-t" in cmd and cmd[cmd.index("-t") + 1] == "15.000"
    assert any("afade=t=out:st=13.500:d=1.5" in a for a in cmd)
    storage.upload.assert_awaited_once()


@pytest.mark.asyncio
async def test_generate_music_wraps_ffmpeg_failure(tmp_path):
    lib = _library(tmp_path, style_files=("bed.mp3",))
    adapter = LocalMusicLibraryAdapter(_mock_storage(), library_dir=lib)
    with patch("backend.app.providers.local_music.subprocess.run",
               return_value=MagicMock(returncode=1, stderr="bad file")):
        with pytest.raises(ExternalServiceError, match="loop/trim failed"):
            await adapter.generate_music(_request())
