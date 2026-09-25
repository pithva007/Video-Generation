import asyncio
import logging
import os
import subprocess
import tempfile
import time
import uuid
import zlib
from typing import Tuple

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.providers.storage import StorageProvider, fetch_bytes, store_bytes
from backend.app.providers.video import VideoGenerationRequest, VideoGenerationResponse, VideoGenerator

logger = logging.getLogger(__name__)

_DIMS = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}
_DIRECTIONS = ("zoom_in", "zoom_out", "pan_right", "pan_left")


class KenBurnsAdapter(VideoGenerator):
    """The zero-GPU motion lane: animates a consistent still with FFmpeg zoompan.

    Because the input frame IS the IdentityKit-consistent image, character
    consistency is guaranteed by construction, video cost is ~$0, and render
    speed is CPU-bound — this is the lane that makes 50 videos/minute
    economically possible. Also the universal last-resort fallback when every
    AI video provider in the chain fails but a scene image exists.
    """

    def __init__(self, storage: StorageProvider):
        self.storage = storage
        self.ffmpeg_path = settings.FFMPEG_PATH if os.path.exists(settings.FFMPEG_PATH) else "ffmpeg"

    def _pick_direction(self, request: VideoGenerationRequest) -> str:
        """Deterministic per-scene direction that guarantees motion diversity
        across both scenes (within one video) and variations (across a campaign).

        Design:
          - The variation_key (project.id) determines both a starting offset
            AND a step size (1 or 3 — both coprime to 4, so they cycle through
            all 4 directions before repeating). This doubles the number of
            distinct 6-scene sequences from 4 to 8, making collisions across
            campaign variations very unlikely in practice.
          - scene_index steps forward from the variation's starting point,
            guaranteeing consecutive scenes within one video are always
            different directions (coprime step means no immediate repeat).
          - seed is folded in so the IdentityKit's pinned identity also
            influences the starting point.
          - Fallback: no scene_index → hash (seed, prompt) for legacy callers.
        """
        seed = request.seed if request.seed and request.seed >= 0 else 0
        if request.scene_index is not None:
            vk = request.variation_key or ""
            vk_hash = zlib.crc32(f"{seed}:{vk}".encode("utf-8")) & 0xFFFFFFFF
            # Starting offset in the direction cycle
            start_offset = vk_hash % len(_DIRECTIONS)
            # Step size: 1 or 3 (both coprime to 4 → visit all 4 directions
            # before repeating; 2 would skip half). Pick by bit 2 of vk_hash.
            step = 3 if (vk_hash >> 2) & 1 else 1
            basis = start_offset + step * int(request.scene_index)
        else:
            # Legacy: no scene_index — hash seed+prompt for a stable direction
            basis = zlib.crc32(f"{seed}:{request.prompt}".encode("utf-8")) & 0xFFFFFFFF
        return _DIRECTIONS[basis % len(_DIRECTIONS)]

    @staticmethod
    def _eased_progress(frames: int) -> str:
        """Quadratic ease-in-out over the clip: motion accelerates from rest
        and settles into the end frame instead of the robotic linear crawl."""
        p = f"(on/{max(frames, 1)})"
        return f"if(lt({p},0.5),2*{p}*{p},1-pow(-2*{p}+2,2)/2)"

    def _build_filter(self, direction: str, width: int, height: int, frames: int, fps: int) -> str:
        max_zoom = 1.28
        eased = self._eased_progress(frames)
        zoom_span = round(max_zoom - 1.0, 4)
        center_x = "iw/2-(iw/zoom/2)"
        center_y = "ih/2-(ih/zoom/2)"

        if direction == "zoom_in":
            z, x, y = f"min(1+{zoom_span}*{eased},{max_zoom})", center_x, center_y
        elif direction == "zoom_out":
            z, x, y = f"max({max_zoom}-{zoom_span}*{eased},1.001)", center_x, center_y
        elif direction == "pan_right":
            z, x, y = "1.12", f"(iw-iw/zoom)*{eased}", center_y
        else:  # pan_left
            z, x, y = "1.12", f"(iw-iw/zoom)*(1-{eased})", center_y

        # Pre-upscale 2x before zoompan to avoid the classic zoompan jitter.
        graph = (
            f"scale={width * 2}:{height * 2}:force_original_aspect_ratio=increase,"
            f"crop={width * 2}:{height * 2},"
            f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={width}x{height}:fps={fps}"
        )
        if settings.KENBURNS_GRAIN:
            # temporal+uniform noise reads as film grain and masks the
            # "animated still" flatness
            graph += ",noise=alls=5:allf=t+u"
        return graph

    def _render_sync(self, image_bytes: bytes, duration: float, aspect_ratio: str, direction: str) -> Tuple[bytes, str]:
        width, height = _DIMS.get(aspect_ratio, (1080, 1920))
        fps = 30
        frames = max(int(fps * duration), fps)

        with tempfile.TemporaryDirectory() as tmp:
            img_path = os.path.join(tmp, "frame.png")
            out_path = os.path.join(tmp, "clip.mp4")
            with open(img_path, "wb") as f:
                f.write(image_bytes)

            cmd = [
                self.ffmpeg_path, "-y",
                "-loop", "1", "-i", img_path,
                "-t", f"{max(duration, 0.5):.3f}",
                "-vf", self._build_filter(direction, width, height, frames, fps),
                "-c:v", "libx264", "-preset", "veryfast",
                "-pix_fmt", "yuv420p", "-an",
                out_path,
            ]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
            if res.returncode != 0:
                raise ExternalServiceError(
                    "FFmpeg Ken Burns render failed.",
                    details={"return_code": res.returncode, "stderr": res.stderr[-2000:]},
                )
            with open(out_path, "rb") as f:
                return f.read(), direction

    async def generate_video(self, request: VideoGenerationRequest) -> VideoGenerationResponse:
        if not request.image_url:
            raise AdapterUnavailableError("KenBurnsAdapter requires a source image (request.image_url).")

        start = time.time()
        try:
            image_bytes = await fetch_bytes(self.storage, request.image_url)
        except Exception as exc:
            raise ExternalServiceError(f"Ken Burns: failed downloading source image '{request.image_url}': {exc}")

        direction = self._pick_direction(request)
        video_bytes, direction = await asyncio.to_thread(
            self._render_sync, image_bytes, request.duration_seconds, request.aspect_ratio, direction
        )

        storage_path = request.storage_path or f"kenburns/{uuid.uuid4()}.mp4"
        await store_bytes(self.storage, storage_path, video_bytes, "video/mp4")
        logger.info(f"Ken Burns clip rendered ({direction}, {request.duration_seconds:.1f}s) → {storage_path}")

        return VideoGenerationResponse(
            video_url=storage_path,
            generation_id=str(uuid.uuid4()),
            seed=request.seed,
            duration_seconds=request.duration_seconds,
            latency_seconds=time.time() - start,
        )
