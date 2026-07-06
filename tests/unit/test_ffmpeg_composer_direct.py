import pytest
import subprocess
import os
import time
from unittest.mock import patch, MagicMock
from backend.app.services.ffmpeg_composer import FFmpegComposer
from backend.app.exceptions.custom_exceptions import RenderError

def test_composer_init():
    # Test initialization with custom and fallback paths
    with patch("os.path.exists", return_value=True):
        composer = FFmpegComposer(ffmpeg_path="/bin/ffmpeg", ffprobe_path="/bin/ffprobe")
        assert composer.ffmpeg_path == "/bin/ffmpeg"
        assert composer.ffprobe_path == "/bin/ffprobe"

    with patch("os.path.exists", return_value=False):
        composer = FFmpegComposer()
        assert composer.ffmpeg_path == "ffmpeg"
        assert composer.ffprobe_path == "ffprobe"

def test_run_cmd_success():
    composer = FFmpegComposer()
    mock_res = MagicMock(returncode=0, stdout="out", stderr="")
    with patch("subprocess.run", return_value=mock_res) as mock_run:
        res = composer._run_cmd(["ffmpeg", "-version"], "check version")
        assert res.returncode == 0
        mock_run.assert_called_once_with(
            ["ffmpeg", "-version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False
        )

def test_run_cmd_failure():
    composer = FFmpegComposer()
    mock_res = MagicMock(returncode=1, stdout="out", stderr="some error")
    with patch("subprocess.run", return_value=mock_res):
        with pytest.raises(RenderError) as exc_info:
            composer._run_cmd(["ffmpeg", "-bad"], "bad cmd")
        assert "FFmpeg operation failed" in str(exc_info.value)
        assert exc_info.value.details["return_code"] == 1
        assert exc_info.value.details["stderr"] == "some error"

def test_run_cmd_exception():
    composer = FFmpegComposer()
    with patch("subprocess.run", side_effect=OSError("binary not found")):
        with pytest.raises(RenderError) as exc_info:
            composer._run_cmd(["ffmpeg"], "exception cmd")
        assert "System error executing FFmpeg" in str(exc_info.value)

def test_has_audio_stream():
    composer = FFmpegComposer()
    mock_res = MagicMock(returncode=0, stdout="audio\n", stderr="")
    with patch("subprocess.run", return_value=mock_res) as mock_run:
        assert composer.has_audio_stream("video.mp4") is True
        mock_run.assert_called_once()
        assert "video.mp4" in mock_run.call_args[0][0]

    # Test false path
    mock_res_no_audio = MagicMock(returncode=0, stdout="\n", stderr="")
    with patch("subprocess.run", return_value=mock_res_no_audio):
        assert composer.has_audio_stream("video.mp4") is False

    # Test exception path
    with patch("subprocess.run", side_effect=Exception("probe failed")):
        assert composer.has_audio_stream("video.mp4") is False

def test_scale_and_pad_video():
    composer = FFmpegComposer()
    with patch.object(composer, "_run_cmd") as mock_run_cmd:
        composer.scale_and_pad_video("in.mp4", "out.mp4", 1920, 1080)
        mock_run_cmd.assert_called_once()
        args = mock_run_cmd.call_args[0][0]
        assert any("scale=1920:1080" in str(arg) for arg in args)
        assert "out.mp4" in args


def test_mix_voiceover_on_video():
    composer = FFmpegComposer()
    # Path 1: has audio
    with patch.object(composer, "has_audio_stream", return_value=True), \
         patch.object(composer, "_run_cmd") as mock_run_cmd:
        composer.mix_voiceover_on_video("video.mp4", "voice.wav", "out.mp4")
        mock_run_cmd.assert_called_once()
        args = mock_run_cmd.call_args[0][0]
        assert "-filter_complex" in args
        assert "amix=inputs=2" in args[args.index("-filter_complex") + 1]

    # Path 2: no audio
    with patch.object(composer, "has_audio_stream", return_value=False), \
         patch.object(composer, "_run_cmd") as mock_run_cmd:
        composer.mix_voiceover_on_video("video.mp4", "voice.wav", "out.mp4")
        mock_run_cmd.assert_called_once()
        args = mock_run_cmd.call_args[0][0]
        assert "-shortest" in args

def test_concatenate_scenes(tmp_path):
    composer = FFmpegComposer()
    out_path = str(tmp_path / "out.mp4")
    # Empty scenes raises RenderError
    with pytest.raises(RenderError):
        composer.concatenate_scenes([], out_path)

    # One scene calls copy directly
    with patch.object(composer, "_run_cmd") as mock_run_cmd:
        composer.concatenate_scenes(["scene1.mp4"], out_path)
        mock_run_cmd.assert_called_once()
        args = mock_run_cmd.call_args[0][0]
        assert "copy" in args

    # Multiple scenes use the concat DEMUXER with stream copy (not the concat
    # filter — a filter-graph re-encode of N decoders was OOM-killed at scale).
    with patch.object(composer, "_run_cmd") as mock_run_cmd:
        composer.concatenate_scenes(["scene1.mp4", "scene2.mp4"], out_path)
        mock_run_cmd.assert_called_once()
        args = mock_run_cmd.call_args[0][0]
        assert "-f" in args and args[args.index("-f") + 1] == "concat"
        assert "-safe" in args
        assert "-c" in args and args[args.index("-c") + 1] == "copy"
        # The scene list file is written next to the output, one entry per scene
        concat_list = tmp_path / "concat_list.txt"
        assert concat_list.exists()
        listed = concat_list.read_text().strip().splitlines()
        assert listed == ["file 'scene1.mp4'", "file 'scene2.mp4'"]

def test_mix_background_music():
    composer = FFmpegComposer()
    with patch.object(composer, "_run_cmd") as mock_run_cmd:
        composer.mix_background_music("video.mp4", "music.mp3", "out.mp4", db_level=-20.0)
        mock_run_cmd.assert_called_once()
        args = mock_run_cmd.call_args[0][0]
        assert "-stream_loop" in args
        assert "volume=0.1" in args[args.index("-filter_complex") + 1]

def test_burn_subtitles_and_encode():
    composer = FFmpegComposer()
    
    # Path 1: success
    with patch("subprocess.run", return_value=MagicMock(returncode=0)) as mock_run:
        composer.burn_subtitles_and_encode("video.mp4", "/path/to/sub.srt", "out.mp4")
        mock_run.assert_called_once()
        assert mock_run.call_args[1]["cwd"] == "/path/to"

    # Path 2: failure
    with patch("subprocess.run", return_value=MagicMock(returncode=1, stdout="", stderr="burn error")):
        with pytest.raises(RenderError) as exc_info:
            composer.burn_subtitles_and_encode("video.mp4", "/path/to/sub.srt", "out.mp4")
        assert "burn operation failed" in str(exc_info.value)

    # Path 3: exception
    with patch("subprocess.run", side_effect=Exception("system crash")):
        with pytest.raises(RenderError) as exc_info:
            composer.burn_subtitles_and_encode("video.mp4", "/path/to/sub.srt", "out.mp4")
        assert "System error during subtitle burn" in str(exc_info.value)
