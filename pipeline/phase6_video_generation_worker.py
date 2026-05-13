"""Phase 6 video generation queue item helpers."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from pipeline.phase6_video_refine import GenerationQueueItem


@dataclass(frozen=True)
class VideoGenerationWorkerContext:
    project_dir: Path
    dry_run: bool
    max_segments: int
    extension_segment_seconds: float
    cyan: str
    yellow: str
    red: str
    generate_video_clip: Callable[..., subprocess.CompletedProcess | None]
    dialogue_transcription_can_track: Callable[..., bool]
    build_transcript_dialogue_extension_plan: Callable[..., dict[str, Any] | None]
    extend_dialogue_clip_from_remaining_text: Callable[..., subprocess.CompletedProcess | None]
    project_relative_path: Callable[[Path, Path], str]
    log: Callable[[str], None]
    log_warn: Callable[[str], None]
    log_err: Callable[[str], None]


@dataclass(frozen=True)
class VideoGenerationWorkerResult:
    fid: str
    status: str
    color: str
    stats_delta: dict[str, int]
    video_updates: dict[str, str]


def process_generation_item(
    item: GenerationQueueItem,
    *,
    context: VideoGenerationWorkerContext,
    total: int,
) -> VideoGenerationWorkerResult:
    (
        idx,
        fid,
        image_path,
        video_prompt,
        dialogue_text,
        dur,
        out_path,
        extension_plan,
        update_frame_ids,
        ref_images,
        prompt_sheet_video_text,
    ) = item
    context.log(f"  [{idx}/{total}] {fid} ({dur}s) -> generating clip")
    result = context.generate_video_clip(
        fid,
        image_path,
        video_prompt,
        dur,
        out_path,
        dialogue_text,
        ref_images,
        prompt_sheet_video_text,
        context.dry_run,
    )
    final_video_path = out_path
    extension_failed = False
    dialogue_completion_plan = extension_plan
    stats_delta = {"generated": 0, "gen_skipped": 0, "gen_failed": 0, "extended": 0, "extension_failed": 0}
    video_updates: dict[str, str] = {}

    if (
        dialogue_completion_plan is None
        and dialogue_text.strip()
        and context.dialogue_transcription_can_track(dry_run=context.dry_run)
    ):
        dialogue_completion_plan = context.build_transcript_dialogue_extension_plan(
            dialogue_text=dialogue_text,
            fallback_prompt=video_prompt,
            duration=dur,
        )
    if (result is None or result.returncode == 0) and dialogue_completion_plan and out_path.exists():
        requested_count = int(dialogue_completion_plan.get("extension_count") or 1)
        if requested_count > context.max_segments:
            context.log_warn(
                f"  {fid}: dialogue extension needs {requested_count} segment(s); "
                f"capping chained extension at {context.max_segments}"
            )
        extension_duration = int(
            dialogue_completion_plan.get("extension_segment_duration_sec")
            or context.extension_segment_seconds
        )
        extension_prompt = str(dialogue_completion_plan.get("extension_prompt") or video_prompt).strip()
        extended_out_path = out_path.with_name(f"{out_path.stem}_extended{out_path.suffix}")
        context.log(
            f"  [{idx}/{total}] {fid} (+{max(2, min(10, extension_duration))}s) "
            "-> verifying/extending dialogue clip"
        )
        ext_result = context.extend_dialogue_clip_from_remaining_text(
            fid,
            out_path,
            dialogue_completion_plan,
            fallback_prompt=extension_prompt,
            original_dialogue_text=dialogue_text,
            duration=extension_duration,
            out_path=extended_out_path,
            dry_run=context.dry_run,
        )
        if ext_result is None or ext_result.returncode == 0:
            final_video_path = extended_out_path if extended_out_path.exists() else out_path
            if extended_out_path.exists() or context.dry_run:
                stats_delta["extended"] += 1
        else:
            extension_failed = True
            stats_delta["extension_failed"] += 1
            context.log_err(f"  {fid} dialogue extension failed (exit={ext_result.returncode})")

    status = "complete"
    color = context.cyan
    if result is None:
        stats_delta["gen_skipped"] += 1
        if final_video_path.exists():
            rel_path = context.project_relative_path(context.project_dir, final_video_path) or str(final_video_path)
            for update_fid in update_frame_ids:
                video_updates[update_fid] = rel_path
        if extension_failed:
            status = "skipped (extension failed)"
            color = context.yellow
        else:
            status = "skipped" if not dialogue_completion_plan else "dialogue verified/extended"
            color = context.yellow if not dialogue_completion_plan else context.cyan
    elif result.returncode == 0:
        stats_delta["generated"] += 1
        if final_video_path.exists():
            rel_path = context.project_relative_path(context.project_dir, final_video_path) or str(final_video_path)
            for update_fid in update_frame_ids:
                video_updates[update_fid] = rel_path
        if extension_failed:
            status = "generated (extension failed)"
            color = context.yellow
    else:
        stats_delta["gen_failed"] += 1
        status = f"failed (exit={result.returncode})"
        color = context.red
        context.log_err(f"  {fid} clip generation failed (exit={result.returncode})")

    return VideoGenerationWorkerResult(
        fid=fid,
        status=status,
        color=color,
        stats_delta=stats_delta,
        video_updates=video_updates,
    )
