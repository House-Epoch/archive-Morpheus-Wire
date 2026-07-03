from __future__ import annotations

import subprocess

from pipeline.phase6_video_clips import (
    VideoClipContext,
    extend_video_clip,
    generate_transition_clip,
    generate_video_clip,
)


def _context(tmp_path, *, responses=None, video_file_is_valid=None, log=None, log_warn=None):
    calls: list[dict] = []
    sleeps: list[float] = []
    queued = list(responses or [subprocess.CompletedProcess([], 0, stdout="ok", stderr="")])

    def stream_subprocess(cmd, *, cwd, timeout, label, env):
        calls.append({"cmd": cmd, "cwd": cwd, "timeout": timeout, "label": label, "env": env})
        return queued.pop(0)

    context = VideoClipContext(
        project_dir=tmp_path,
        skills_dir=tmp_path / "skills",
        env={"PROJECT_DIR": str(tmp_path), "SKILLS_DIR": str(tmp_path / "skills")},
        stream_subprocess=stream_subprocess,
        log=log or (lambda *args: None),
        log_warn=log_warn or (lambda message: None),
        yellow="yellow",
        video_gen_retries=3,
        sleep=sleeps.append,
        python_executable="python",
        video_file_is_valid=video_file_is_valid,
    )
    return context, calls, sleeps


def test_generate_video_clip_builds_command_and_retries_retryable_failure(tmp_path) -> None:
    context, calls, sleeps = _context(
        tmp_path,
        responses=[
            subprocess.CompletedProcess([], 1, stdout="failure_type: UPSTREAM_TRANSIENT", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="ok", stderr=""),
        ],
    )

    result = generate_video_clip(
        "f_001",
        tmp_path / "frames" / "f_001.png",
        "video prompt",
        6,
        tmp_path / "videos" / "f_001.mp4",
        "  dialogue line  ",
        context=context,
        reference_images=["frames/f_000.png"],
        prompt_sheet_video_text="sheet video text",
    )

    assert [call["label"] for call in calls] == ["video_f_001", "video_f_001"]
    assert sleeps == [5]
    assert calls[0]["cmd"] == [
        "python",
        str(tmp_path / "skills" / "sw_generate_video"),
        "--prompt",
        "video prompt",
        "--image",
        str(tmp_path / "frames" / "f_001.png"),
        "--out",
        str(tmp_path / "videos" / "f_001.mp4"),
        "--frame-id",
        "f_001",
        "--duration",
        "6",
        "--dialogue-text",
        "dialogue line",
        "--ref-images",
        "frames/f_000.png",
        "--prompt-sheet-video-text",
        "sheet video text",
    ]
    assert result is not None
    assert result.returncode == 0


def test_generate_video_clip_skips_only_validated_existing_clip(tmp_path) -> None:
    out_path = tmp_path / "videos" / "f_001.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(b"x" * 6000)
    context, calls, _sleeps = _context(tmp_path, video_file_is_valid=lambda path: True)

    result = generate_video_clip(
        "f_001",
        tmp_path / "frames" / "f_001.png",
        "prompt",
        4,
        out_path,
        "",
        context=context,
    )

    assert result is None
    assert calls == []


def test_generate_video_clip_regenerates_when_existing_clip_fails_validation(tmp_path) -> None:
    """W6: a >5KB truncated MP4 must not be a permanent checkpoint."""
    out_path = tmp_path / "videos" / "f_001.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(b"x" * 6000)
    warnings: list[str] = []
    context, calls, _sleeps = _context(
        tmp_path,
        video_file_is_valid=lambda path: False,
        log_warn=warnings.append,
    )

    result = generate_video_clip(
        "f_001",
        tmp_path / "frames" / "f_001.png",
        "prompt",
        4,
        out_path,
        "",
        context=context,
    )

    assert result is not None
    assert result.returncode == 0
    assert len(calls) == 1
    assert any("failed validation" in message for message in warnings)


def test_generate_video_clip_dry_run_returns_command_without_streaming(tmp_path) -> None:
    context, calls, _sleeps = _context(tmp_path)

    result = generate_video_clip(
        "f_002",
        tmp_path / "frames" / "f_002.png",
        "prompt",
        4,
        tmp_path / "videos" / "f_002.mp4",
        "",
        context=context,
        dry_run=True,
    )

    assert calls == []
    assert result is not None
    assert result.returncode == 0
    assert "--dialogue-text" not in result.args


def test_generate_transition_clip_builds_seedance_command(tmp_path) -> None:
    context, calls, _sleeps = _context(tmp_path)

    result = generate_transition_clip(
        "f_001__f_002",
        tmp_path / "video" / "transitions" / "sources" / "f_001__f_002_tail.mp4",
        tmp_path / "video" / "transitions" / "sources" / "f_001__f_002_head.mp4",
        "transition prompt",
        tmp_path / "video" / "transitions" / "f_001__f_002.mp4",
        context=context,
        duration=-1,
        resolution="480p",
        generate_audio=True,
    )

    assert calls[0]["label"] == "transition_f_001__f_002"
    assert calls[0]["cmd"] == [
        "python",
        str(tmp_path / "skills" / "sw_generate_transition"),
        "--prompt",
        "transition prompt",
        "--prev-video",
        str(tmp_path / "video" / "transitions" / "sources" / "f_001__f_002_tail.mp4"),
        "--next-video",
        str(tmp_path / "video" / "transitions" / "sources" / "f_001__f_002_head.mp4"),
        "--out",
        str(tmp_path / "video" / "transitions" / "f_001__f_002.mp4"),
        "--transition-id",
        "f_001__f_002",
        "--duration",
        "-1",
        "--resolution",
        "480p",
        "--model",
        "bytedance/seedance-2.0-fast",
        "--generate-audio",
    ]
    assert result is not None
    assert result.returncode == 0


def test_extend_video_clip_clamps_duration_and_streams_command(tmp_path) -> None:
    context, calls, _sleeps = _context(tmp_path)

    result = extend_video_clip(
        "f_003",
        tmp_path / "videos" / "source.mp4",
        "extension prompt",
        99,
        tmp_path / "videos" / "extended.mp4",
        context=context,
        dry_run=False,
    )

    assert calls[0]["label"] == "video_extend_f_003"
    assert calls[0]["cmd"] == [
        "python",
        str(tmp_path / "skills" / "sw_extend_video"),
        "--video",
        str(tmp_path / "videos" / "source.mp4"),
        "--out",
        str(tmp_path / "videos" / "extended.mp4"),
        "--prompt",
        "extension prompt",
        "--duration",
        "10",
        "--frame-id",
        "f_003",
    ]
    assert result is not None
    assert result.returncode == 0
