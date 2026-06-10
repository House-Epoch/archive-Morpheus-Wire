from __future__ import annotations

import subprocess

from pipeline.phase6_video_media import (
    VideoMediaContext,
    extract_video_audio,
    extract_video_head,
    extract_video_tail,
    file_to_data_uri,
    video_duration_seconds,
    video_file_is_valid,
)


def test_video_duration_seconds_parses_ffprobe_stdout(tmp_path) -> None:
    calls: list[dict] = []

    def run_ffprobe(args, *, step_label, timeout):
        calls.append({"args": args, "step_label": step_label, "timeout": timeout})
        return subprocess.CompletedProcess(args, 0, stdout="12.345\n", stderr="")

    context = VideoMediaContext(
        run_ffmpeg=lambda *args, **kwargs: subprocess.CompletedProcess([], 0),
        run_ffprobe=run_ffprobe,
    )

    assert video_duration_seconds(tmp_path / "clip.mp4", context=context) == 12.345
    assert calls[0]["args"][-1] == str(tmp_path / "clip.mp4")
    assert calls[0]["step_label"] == "video duration"


def test_video_duration_seconds_returns_none_on_probe_failure(tmp_path) -> None:
    failing_context = VideoMediaContext(
        run_ffmpeg=lambda *args, **kwargs: subprocess.CompletedProcess([], 0),
        run_ffprobe=lambda args, **kwargs: subprocess.CompletedProcess(
            args, 1, stdout="", stderr="moov atom not found"
        ),
    )
    unparseable_context = VideoMediaContext(
        run_ffmpeg=lambda *args, **kwargs: subprocess.CompletedProcess([], 0),
        run_ffprobe=lambda args, **kwargs: subprocess.CompletedProcess(args, 0, stdout="N/A\n", stderr=""),
    )

    assert video_duration_seconds(tmp_path / "clip.mp4", context=failing_context) is None
    assert video_duration_seconds(tmp_path / "clip.mp4", context=unparseable_context) is None


def test_extract_video_tail_errors_on_unknown_duration_instead_of_first_seconds(tmp_path) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    tail = tmp_path / "out" / "tail.mp4"
    ffmpeg_calls: list[list[str]] = []

    context = VideoMediaContext(
        run_ffmpeg=lambda args, **kwargs: ffmpeg_calls.append(args) or subprocess.CompletedProcess(args, 0),
        run_ffprobe=lambda args, **kwargs: subprocess.CompletedProcess(args, 1, stdout="", stderr="broken"),
    )

    result = extract_video_tail(source, tail, context=context, tail_seconds=3.0, dry_run=False)

    assert result.returncode == 1
    assert "refusing to extract video tail" in result.stderr
    assert ffmpeg_calls == []


def test_video_file_is_valid_requires_size_and_positive_duration(tmp_path) -> None:
    valid_context = VideoMediaContext(
        run_ffmpeg=lambda *args, **kwargs: subprocess.CompletedProcess([], 0),
        run_ffprobe=lambda args, **kwargs: subprocess.CompletedProcess(args, 0, stdout="4.2\n", stderr=""),
    )
    truncated_context = VideoMediaContext(
        run_ffmpeg=lambda *args, **kwargs: subprocess.CompletedProcess([], 0),
        run_ffprobe=lambda args, **kwargs: subprocess.CompletedProcess(
            args, 1, stdout="", stderr="moov atom not found"
        ),
    )

    clip = tmp_path / "clip.mp4"
    assert video_file_is_valid(clip, context=valid_context) is False  # missing file

    clip.write_bytes(b"x" * 100)
    assert video_file_is_valid(clip, context=valid_context) is False  # too small

    clip.write_bytes(b"x" * 6000)
    assert video_file_is_valid(clip, context=valid_context) is True
    assert video_file_is_valid(clip, context=truncated_context) is False


def test_extract_video_tail_uses_tail_start_and_creates_parent(tmp_path) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    tail = tmp_path / "out" / "tail.mp4"
    calls: list[dict] = []

    def run_ffprobe(args, *, step_label, timeout):
        return subprocess.CompletedProcess(args, 0, stdout="20.0", stderr="")

    def run_ffmpeg(args, *, step_label, timeout, dry_run):
        calls.append({"args": args, "step_label": step_label, "timeout": timeout, "dry_run": dry_run})
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    context = VideoMediaContext(run_ffmpeg=run_ffmpeg, run_ffprobe=run_ffprobe)

    extract_video_tail(source, tail, context=context, tail_seconds=7.0, dry_run=True)

    assert tail.parent.exists()
    assert calls == [
        {
            "args": [
                "-y",
                "-i",
                str(source),
                "-ss",
                "13.000",
                "-t",
                "7.000",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
                "-avoid_negative_ts",
                "make_zero",
                str(tail),
            ],
            "step_label": "extract video tail for extension",
            "timeout": 120,
            "dry_run": True,
        }
    ]


def test_extract_video_head_uses_start_of_clip_and_creates_parent(tmp_path) -> None:
    source = tmp_path / "source.mp4"
    head = tmp_path / "out" / "head.mp4"
    calls: list[dict] = []

    def run_ffmpeg(args, *, step_label, timeout, dry_run):
        calls.append({"args": args, "step_label": step_label, "timeout": timeout, "dry_run": dry_run})
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    context = VideoMediaContext(
        run_ffmpeg=run_ffmpeg,
        run_ffprobe=lambda *args, **kwargs: subprocess.CompletedProcess([], 0),
    )

    extract_video_head(source, head, context=context, head_seconds=3.0, dry_run=True)

    assert head.parent.exists()
    assert calls[0]["args"] == [
        "-y",
        "-i",
        str(source),
        "-t",
        "3.000",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-movflags",
        "+faststart",
        "-avoid_negative_ts",
        "make_zero",
        str(head),
    ]
    assert calls[0]["step_label"] == "extract video head for transition"


def test_extract_video_audio_builds_wav_command(tmp_path) -> None:
    source = tmp_path / "source.mp4"
    audio = tmp_path / "audio" / "source.wav"
    calls: list[dict] = []

    def run_ffmpeg(args, *, step_label, timeout, dry_run):
        calls.append({"args": args, "step_label": step_label, "timeout": timeout, "dry_run": dry_run})
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    context = VideoMediaContext(
        run_ffmpeg=run_ffmpeg,
        run_ffprobe=lambda *args, **kwargs: subprocess.CompletedProcess([], 0),
    )

    extract_video_audio(source, audio, context=context)

    assert audio.parent.exists()
    assert calls[0]["args"] == [
        "-y",
        "-i",
        str(source),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-f",
        "wav",
        str(audio),
    ]
    assert calls[0]["step_label"] == "extract video audio for transcription"


def test_file_to_data_uri_uses_detected_mime_type(tmp_path) -> None:
    text_file = tmp_path / "sample.txt"
    text_file.write_text("hi", encoding="utf-8")

    assert file_to_data_uri(text_file) == "data:text/plain;base64,aGk="
