import os
import subprocess
import logging
import math
from typing import List, Tuple, Optional
from backend.app.exceptions.custom_exceptions import RenderError

logger = logging.getLogger(__name__)

class FFmpegComposer:
    """Service wrapping FFmpeg and FFprobe CLI operations to composite and render videos."""

    def __init__(self, ffmpeg_path: Optional[str] = None, ffprobe_path: Optional[str] = None):
        # Fallback to system PATH if configured paths don't exist
        self.ffmpeg_path = ffmpeg_path or os.getenv("FFMPEG_PATH", "ffmpeg")
        if not os.path.exists(self.ffmpeg_path):
            self.ffmpeg_path = "ffmpeg"

        self.ffprobe_path = ffprobe_path or os.getenv("FFPROBE_PATH", "ffprobe")
        if not os.path.exists(self.ffprobe_path):
            self.ffprobe_path = "ffprobe"

    def _run_cmd(self, args: List[str], desc: str) -> subprocess.CompletedProcess:
        """Executes a command using subprocess.run with list arguments to prevent shell injection."""
        logger.debug(f"FFmpeg command [{desc}]: {' '.join(args)}")
        try:
            res = subprocess.run(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False
            )
            if res.returncode != 0:
                logger.error(f"FFmpeg command failure [{desc}] (code {res.returncode}):\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}")
                raise RenderError(
                    message=f"FFmpeg operation failed: {desc}",
                    details={"return_code": res.returncode, "stderr": res.stderr}
                )
            return res
        except Exception as e:
            if isinstance(e, RenderError):
                raise e
            logger.error(f"Failed executing FFmpeg command [{desc}]: {e}")
            raise RenderError(f"System error executing FFmpeg: {str(e)}")

    def probe_duration(self, media_path: str) -> float:
        """Returns the duration of a media file in seconds via ffprobe."""
        cmd = [
            self.ffprobe_path,
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "csv=p=0",
            media_path
        ]
        try:
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
            return float(res.stdout.strip())
        except Exception as e:
            logger.warning(f"Failed to probe duration for {media_path}: {e}")
            return 0.0

    def fit_video_to_duration(self, input_path: str, output_path: str, duration_seconds: float, fps: int = 30) -> None:
        """Loops (if too short) and trims a clip so it lasts exactly the given duration.

        Also normalizes frame rate so downstream concat-by-streamcopy sees
        uniform streams regardless of the source footage's fps.
        """
        cmd = [
            self.ffmpeg_path, "-y",
            "-stream_loop", "-1",
            "-i", input_path,
            "-t", f"{max(duration_seconds, 0.5):.3f}",
            "-r", str(fps),
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-an",
            output_path
        ]
        self._run_cmd(cmd, f"Fit video to {duration_seconds:.2f}s")

    def has_audio_stream(self, video_path: str) -> bool:
        """Uses ffprobe to detect if a video file contains any audio stream."""
        cmd = [
            self.ffprobe_path,
            "-v", "error",
            "-select_streams", "a",
            "-show_entries", "stream=codec_type",
            "-of", "csv=p=0",
            video_path
        ]
        try:
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
            return "audio" in res.stdout.strip()
        except Exception as e:
            logger.warning(f"Failed to probe audio stream for {video_path}: {e}")
            return False

    def scale_and_pad_video(self, input_path: str, output_path: str, width: int, height: int) -> None:
        """Scales and letterboxes/boxboxes a video clip to target dimensions, preserving original aspect ratio."""
        # Scale filter with pad to target resolution
        vf_filter = f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black"
        
        cmd = [
            self.ffmpeg_path, "-y",
            "-i", input_path,
            "-vf", vf_filter,
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            output_path
        ]
        self._run_cmd(cmd, f"Scale and pad video to {width}x{height}")

    def mix_voiceover_on_video(self, video_path: str, voiceover_path: str, output_path: str) -> None:
        """Combines scene video and scene voiceover audio. Replaces or mixes audio depending on stream availability."""
        has_audio = self.has_audio_stream(video_path)
        
        if has_audio:
            # Mix the video's original audio with the voiceover WAV file
            filter_graph = "[0:a][1:a]amix=inputs=2:duration=longest[a]"
            cmd = [
                self.ffmpeg_path, "-y",
                "-i", video_path,
                "-i", voiceover_path,
                "-filter_complex", filter_graph,
                "-map", "0:v",
                "-map", "[a]",
                "-c:v", "copy",
                "-c:a", "aac",
                output_path
            ]
        else:
            # Video has no audio. Map voiceover directly, padding it with
            # silence so the full video duration is preserved (-shortest then
            # ends exactly at the video stream's end, not the voiceover's).
            cmd = [
                self.ffmpeg_path, "-y",
                "-i", video_path,
                "-i", voiceover_path,
                "-map", "0:v:0",
                "-map", "1:a:0",
                "-af", "apad",
                "-c:v", "copy",
                "-c:a", "aac",
                "-shortest",
                output_path
            ]
        self._run_cmd(cmd, "Mix voiceover with scene video")

    def concatenate_scenes(self, scene_paths: List[str], output_path: str) -> None:
        """Concatenates scene clips into a single video file.

        Uses the concat demuxer (stream copy) rather than the concat filter:
        every input here already has matching codec/resolution/pixel format
        from the scale_and_pad_video + mix_voiceover_on_video steps upstream,
        so a filter-graph re-encode of N simultaneous decoders is unnecessary
        and was observed to get SIGKILLed (OOM) once scene counts grew past a
        handful of clips. Stream copy avoids decoding/encoding entirely.
        """
        if not scene_paths:
            raise RenderError("Cannot concatenate empty scene list.")

        if len(scene_paths) == 1:
            # Skip concat, copy directly
            cmd = [
                self.ffmpeg_path, "-y",
                "-i", scene_paths[0],
                "-c", "copy",
                output_path
            ]
            self._run_cmd(cmd, "Copy single scene output")
            return

        concat_list_path = os.path.join(os.path.dirname(output_path), "concat_list.txt")
        with open(concat_list_path, "w") as f:
            for path in scene_paths:
                escaped = path.replace("'", "'\\''")
                f.write(f"file '{escaped}'\n")

        cmd = [
            self.ffmpeg_path, "-y",
            "-f", "concat", "-safe", "0",
            "-i", concat_list_path,
            "-c", "copy",
            output_path
        ]
        self._run_cmd(cmd, f"Concatenate {len(scene_paths)} scenes")

    def mix_background_music(self, video_path: str, music_path: str, output_path: str, db_level: float = -18.0) -> None:
        """Mixes background music track under the concatenated video track at the specified volume."""
        # Convert dB to linear volume factor: factor = 10^(dB/20)
        volume_factor = round(math.pow(10.0, db_level / 20.0), 4)
        
        # Loop music indefinitely (-stream_loop -1), mix with amix mapping duration to the video length (first input)
        filter_graph = f"[1:a]volume={volume_factor}[bg];[0:a][bg]amix=inputs=2:duration=first[a]"
        
        cmd = [
            self.ffmpeg_path, "-y",
            "-i", video_path,
            "-stream_loop", "-1",
            "-i", music_path,
            "-filter_complex", filter_graph,
            "-map", "0:v",
            "-map", "[a]",
            "-c:v", "copy",
            "-c:a", "aac",
            output_path
        ]
        self._run_cmd(cmd, f"Mix background music at {db_level} dB (factor {volume_factor})")

    def burn_subtitles_and_encode(
        self,
        video_path: str,
        srt_path: str,
        output_path: str,
        bitrate_kbps: int = 4000,
        title: Optional[str] = None
    ) -> None:
        """Burns SRT subtitle track (and an optional fading title card) into video and performs final H.264 encode."""
        # To avoid escaping complex paths with colons/spaces in the subtitles filter,
        # we change working directories or use relative paths.
        # For reliability, we copy srt file locally or reference it directly.
        # Since we run inside a temp directory, we can use a relative file reference.
        srt_filename = os.path.basename(srt_path)
        srt_dir = os.path.dirname(srt_path)

        filters = []

        if title:
            # drawtext reads the title from a file so no filter-graph escaping
            # of user-provided text is needed. Wrap long titles so the overlay
            # never runs off the frame edges.
            wrapped_lines: List[str] = []
            line = ""
            for word in title.strip().split():
                if line and len(line) + 1 + len(word) > 18:
                    wrapped_lines.append(line)
                    line = word
                else:
                    line = f"{line} {word}".strip()
            if line:
                wrapped_lines.append(line)

            title_txt_path = os.path.join(srt_dir, "title_overlay.txt")
            with open(title_txt_path, "w", encoding="utf-8") as tf:
                tf.write("\n".join(wrapped_lines))
            # Only pin a fontfile when it exists on this system (Debian worker
            # image); elsewhere let fontconfig resolve a default, otherwise
            # drawtext hard-fails the whole render over a cosmetic overlay.
            font_file = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
            font_arg = f":fontfile={font_file}" if os.path.exists(font_file) else ""
            fade = "if(lt(t\\,0.4)\\,t/0.4\\,if(lt(t\\,3.2)\\,1\\,max(0\\,(3.8-t)/0.6)))"
            filters.append(
                "drawtext=textfile=title_overlay.txt"
                f"{font_arg}"
                ":fontcolor=white"
                ":fontsize=(w/16)"
                ":line_spacing=10"
                ":text_align=center"
                ":box=1:boxcolor=black@0.45:boxborderw=22"
                ":x=(w-text_w)/2:y=h*0.12"
                f":alpha={fade}"
            )

        # Readable lower-third subtitles: bold, outlined, lifted off the bottom edge
        sub_style = (
            "FontName=DejaVu Sans,Bold=1,Fontsize=15,PrimaryColour=&H00FFFFFF,"
            "OutlineColour=&HB0000000,BorderStyle=1,Outline=2,Shadow=0,MarginV=36,Alignment=2"
        )
        filters.append(f"subtitles={srt_filename}:force_style='{sub_style}'")

        # Run FFmpeg in the directory where the SRT lives
        cmd = [
            self.ffmpeg_path, "-y",
            "-i", video_path,
            "-vf", ",".join(filters),
            "-c:v", "libx264",
            "-b:v", f"{bitrate_kbps}k",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            output_path
        ]
        
        logger.debug(f"Executing burn subtitles in cwd={srt_dir}")
        try:
            res = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=srt_dir,
                check=False
            )
            if res.returncode != 0:
                logger.error(f"FFmpeg subtitle burn failed:\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}")
                raise RenderError(
                    message="FFmpeg subtitle burn operation failed.",
                    details={"return_code": res.returncode, "stderr": res.stderr}
                )
        except Exception as e:
            if isinstance(e, RenderError):
                raise e
            logger.error(f"Failed to burn subtitles: {e}")
            raise RenderError(f"System error during subtitle burn: {str(e)}")
