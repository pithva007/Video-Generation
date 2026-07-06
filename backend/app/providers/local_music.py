"""Local music library adapter — a free, reliable music bed with zero APIs.

Users drop their own CC0/royalty-free tracks into
``assets/music/{style}/*.mp3`` (or flat ``assets/music/*.mp3``); the adapter
picks one deterministically from the kit seed, loops/trims it to the job
duration with FFmpeg, and uploads through the storage shims. See
``assets/music/README.md`` for vetted CC0 sources. No files are bundled with
the repository — licensing stays the user's explicit choice.
"""
import asyncio
import glob
import logging
import os
import subprocess
import tempfile
import time
import uuid
import zlib

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.providers.music import MusicGenerationRequest, MusicGenerationResponse, MusicGenerator
from backend.app.providers.storage import StorageProvider, store_bytes

logger = logging.getLogger(__name__)

_AUDIO_EXTENSIONS = ("mp3", "wav", "m4a", "ogg")


class LocalMusicLibraryAdapter(MusicGenerator):
    """Concrete MusicGenerator over a local folder of user-supplied tracks."""

    def __init__(self, storage: StorageProvider, library_dir: str = ""):
        self.storage = storage
        self.library_dir = library_dir or settings.MUSIC_LIBRARY_DIR
        self.ffmpeg_path = settings.FFMPEG_PATH if os.path.exists(settings.FFMPEG_PATH) else "ffmpeg"

    def _candidate_tracks(self, style: str) -> list:
        """Tracks under {library}/{style}/ first, else the library root."""
        for base in ([os.path.join(self.library_dir, style)] if style else []) + [self.library_dir]:
            found = []
            for ext in _AUDIO_EXTENSIONS:
                found += glob.glob(os.path.join(base, f"*.{ext}"))
            if found:
                return sorted(found)  # sorted → index-by-seed is deterministic
        return []

    def _pick_track(self, request: MusicGenerationRequest) -> str:
        tracks = self._candidate_tracks((request.style or "").strip().lower())
        if not tracks:
            raise AdapterUnavailableError(
                f"No local music tracks found under {self.library_dir} (see assets/music/README.md)."
            )
        basis = request.seed if request.seed and request.seed >= 0 else zlib.crc32(request.prompt.encode("utf-8"))
        return tracks[basis % len(tracks)]

    def _loop_trim_sync(self, track_path: str, duration: float) -> bytes:
        """Loops (if shorter) and trims the track to the job duration, with a
        short fade-out so the bed never cuts off mid-note."""
        duration = max(duration, 1.0)
        fade_start = max(duration - 1.5, 0.0)
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            cmd = [
                self.ffmpeg_path, "-y",
                "-stream_loop", "-1",
                "-i", track_path,
                "-t", f"{duration:.3f}",
                "-af", f"afade=t=out:st={fade_start:.3f}:d=1.5",
                "-acodec", "libmp3lame", "-q:a", "4",
                tmp_path,
            ]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False, timeout=120)
            if res.returncode != 0:
                raise ExternalServiceError(
                    "FFmpeg music loop/trim failed.",
                    details={"return_code": res.returncode, "stderr": res.stderr[-2000:]},
                )
            with open(tmp_path, "rb") as f:
                return f.read()
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)

    async def generate_music(self, request: MusicGenerationRequest) -> MusicGenerationResponse:
        start = time.time()
        track_path = self._pick_track(request)
        logger.info(f"Local music library: selected '{os.path.basename(track_path)}' (seed={request.seed}).")

        audio_bytes = await asyncio.to_thread(self._loop_trim_sync, track_path, request.duration_seconds)

        storage_path = request.storage_path or f"music/{uuid.uuid4()}.mp3"
        uploaded = await store_bytes(self.storage, storage_path, audio_bytes, "audio/mpeg")

        return MusicGenerationResponse(
            audio_url=uploaded,
            generation_id=f"gen_localmusic_{os.path.splitext(os.path.basename(track_path))[0]}",
            duration_seconds=request.duration_seconds,
            latency_seconds=round(time.time() - start, 3),
        )
