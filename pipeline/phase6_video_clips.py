"""Phase 6 single-clip video generation helpers."""

from __future__ import annotations

import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from pipeline import phase6_video_media


RETRYABLE_VIDEO_TOKENS = (
    "502 bad gateway",
    "503 service unavailable",
    "429",
    "upstream_transient",
    "temporarily unavailable",
    "please retry",
    "timeout",
)

FRAME_EXTENSION_IMAGE_MODEL = "google/nano-banana-pro"
TRANSITION_CLIP_MODEL = "bytedance/seedance-2.0-fast"


@dataclass(frozen=True)
class VideoClipContext:
    project_dir: Path
    skills_dir: Path
    env: dict[str, str]
    stream_subprocess: Callable[..., subprocess.CompletedProcess]
    log: Callable[..., None]
    log_warn: Callable[[str], None]
    yellow: str = ""
    video_gen_retries: int = 3
    sleep: Callable[[float], None] = time.sleep
    python_executable: str = sys.executable
    # Checkpoint-validity probe for existing video outputs (W6). Defaults to
    # the ffprobe-backed validator; injectable for tests.
    video_file_is_valid: Callable[[Path], bool] | None = None


def _existing_video_checkpoint_valid(context: VideoClipContext, path: Path) -> bool:
    validator = context.video_file_is_valid or phase6_video_media.video_file_is_valid
    return bool(validator(path))


def generate_video_clip(
    frame_id: str,
    image_path: Path,
    prompt: str,
    duration: int,
    out_path: Path,
    dialogue_text: str,
    *,
    context: VideoClipContext,
    reference_images: list[str] | None = None,
    prompt_sheet_video_text: str = "",
    dry_run: bool = False,
) -> subprocess.CompletedProcess | None:
    """Generate a single video clip from a composed frame."""
    if out_path.exists() and out_path.stat().st_size > 5000:
        if _existing_video_checkpoint_valid(context, out_path):
            context.log(f"  {frame_id}: clip exists ({out_path.stat().st_size:,}B) - skipping")
            return None
        context.log_warn(
            f"  {frame_id}: existing clip failed validation (truncated/corrupt) - regenerating"
        )

    cmd = [
        context.python_executable,
        str(context.skills_dir / "sw_generate_video"),
        "--prompt",
        prompt,
        "--image",
        str(image_path),
        "--out",
        str(out_path),
        "--frame-id",
        frame_id,
        "--duration",
        str(duration),
    ]
    if dialogue_text.strip():
        cmd.extend(["--dialogue-text", dialogue_text.strip()])
    if reference_images:
        cmd.extend(["--ref-images", ",".join(reference_images)])
    if prompt_sheet_video_text.strip():
        cmd.extend(["--prompt-sheet-video-text", prompt_sheet_video_text.strip()])

    if dry_run:
        context.log(f"  [DRY-RUN] Would generate clip for {frame_id}", context.yellow)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    result: subprocess.CompletedProcess | None = None
    retries = max(1, int(context.video_gen_retries))
    for attempt in range(1, retries + 1):
        result = context.stream_subprocess(
            cmd,
            cwd=context.project_dir,
            timeout=None,
            label=f"video_{frame_id}",
            env=context.env,
        )
        if result.returncode == 0:
            return result
        combined = f"{result.stdout}\n{result.stderr}".lower()
        retryable = any(token in combined for token in RETRYABLE_VIDEO_TOKENS)
        if attempt >= retries or not retryable:
            return result
        backoff = min(45, 5 * attempt)
        context.log_warn(
            f"  {frame_id}: video generation attempt {attempt}/{retries} failed "
            f"with retryable upstream error - retrying in {backoff}s"
        )
        context.sleep(backoff)

    return result


def generate_transition_clip(
    transition_id: str,
    previous_video_path: Path,
    next_video_path: Path,
    prompt: str,
    out_path: Path,
    *,
    context: VideoClipContext,
    duration: int = -1,
    resolution: str = "480p",
    model: str = TRANSITION_CLIP_MODEL,
    generate_audio: bool = True,
    dry_run: bool = False,
) -> subprocess.CompletedProcess | None:
    """Generate a Seedance transition clip from adjacent clip excerpts."""
    if out_path.exists() and out_path.stat().st_size > 5000:
        if _existing_video_checkpoint_valid(context, out_path):
            context.log(f"  {transition_id}: transition exists ({out_path.stat().st_size:,}B) - skipping")
            return None
        context.log_warn(
            f"  {transition_id}: existing transition failed validation (truncated/corrupt) - regenerating"
        )

    cmd = [
        context.python_executable,
        str(context.skills_dir / "sw_generate_transition"),
        "--prompt",
        prompt,
        "--prev-video",
        str(previous_video_path),
        "--next-video",
        str(next_video_path),
        "--out",
        str(out_path),
        "--transition-id",
        transition_id,
        "--duration",
        str(duration),
        "--resolution",
        resolution,
        "--model",
        model,
    ]
    if generate_audio:
        cmd.append("--generate-audio")

    if dry_run:
        context.log(f"  [DRY-RUN] Would generate transition {transition_id}", context.yellow)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    return context.stream_subprocess(
        cmd,
        cwd=context.project_dir,
        timeout=None,
        label=f"transition_{transition_id}",
        env=context.env,
    )


def extend_video_clip(
    frame_id: str,
    video_path: Path,
    prompt: str,
    duration: int,
    out_path: Path,
    *,
    context: VideoClipContext,
    dry_run: bool,
) -> subprocess.CompletedProcess | None:
    """Extend an existing dialogue clip."""
    if out_path.exists() and out_path.stat().st_size > 5000:
        if _existing_video_checkpoint_valid(context, out_path):
            context.log(f"  {frame_id}: extended clip exists ({out_path.stat().st_size:,}B) - skipping")
            return None
        context.log_warn(
            f"  {frame_id}: existing extended clip failed validation (truncated/corrupt) - regenerating"
        )
    cmd = [
        context.python_executable,
        str(context.skills_dir / "sw_extend_video"),
        "--video",
        str(video_path),
        "--out",
        str(out_path),
        "--prompt",
        prompt,
        "--duration",
        str(max(2, min(10, int(duration)))),
        "--frame-id",
        frame_id,
    ]
    if dry_run:
        context.log(f"  [DRY-RUN] Would extend clip for {frame_id}", context.yellow)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
    return context.stream_subprocess(
        cmd,
        cwd=context.project_dir,
        timeout=None,
        label=f"video_extend_{frame_id}",
        env=context.env,
    )


def generate_frame_extension_image(
    frame_id: str,
    source_image_path: Path,
    prompt: str,
    out_path: Path,
    *,
    context: VideoClipContext,
    reference_images: list[str] | None = None,
    dry_run: bool = False,
) -> subprocess.CompletedProcess | None:
    """Generate a replacement still image for a capped dialogue frame extension."""
    # Still image (PNG), not a video container -- ffprobe duration validation
    # does not apply here, so the size heuristic remains the skip check.
    if out_path.exists() and out_path.stat().st_size > 5000:
        context.log(f"  {frame_id}: frame-extension image exists ({out_path.stat().st_size:,}B) - skipping")
        return None

    refs: list[str] = []
    seen: set[str] = set()
    for ref in [str(source_image_path), *(reference_images or [])]:
        ref_text = str(ref or "").strip()
        if not ref_text or ref_text in seen:
            continue
        seen.add(ref_text)
        refs.append(ref_text)

    cmd = [
        context.python_executable,
        str(context.skills_dir / "sw_fresh_generation"),
        "--prompt",
        prompt,
        "--out",
        str(out_path),
        "--size",
        "landscape_16_9",
        "--model",
        FRAME_EXTENSION_IMAGE_MODEL,
    ]
    if refs:
        cmd.extend(["--ref-images", ",".join(refs)])

    if dry_run:
        context.log(f"  [DRY-RUN] Would generate frame-extension image for {frame_id}", context.yellow)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    return context.stream_subprocess(
        cmd,
        cwd=context.project_dir,
        timeout=None,
        label=f"frame_ext_image_{frame_id}",
        env=context.env,
    )
