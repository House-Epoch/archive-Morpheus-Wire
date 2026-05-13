"""Phase 6 REP video prompt refinement helpers."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from pipeline.phase6_frame_worklist import FrameWorkItem


GenerationQueueItem = tuple[
    int,
    str,
    Path,
    str,
    str,
    int,
    Path,
    dict[str, Any] | None,
    list[str],
    list[str],
    str,
]


@dataclass(frozen=True)
class VideoRefineContext:
    project_dir: Path
    frame_ids: list[str]
    image_paths_by_fid: dict[str, Path]
    manifest_context: str
    refine_enabled: bool
    dry_run: bool
    run_async: Callable[[Any], Any]
    refine_rep_video_prompt: Callable[..., Any]
    build_video_request_projection: Callable[[dict[str, Any]], dict[str, Any]]
    refine_status_kind: Callable[[str], str]
    first_dialogue_extension_plan: Callable[[dict[str, Any]], dict[str, Any] | None]
    log: Callable[[str], None]
    log_warn: Callable[[str], None]


@dataclass(frozen=True)
class VideoRefineResult:
    generation_item: GenerationQueueItem
    stats_key: str
    rep_prompt_text: str


def neighbor_frame_image(
    fid: str,
    offset: int,
    *,
    frame_ids: list[str],
    image_paths_by_fid: dict[str, Path],
) -> Path | None:
    frame_positions = {frame_id: pos for pos, frame_id in enumerate(frame_ids)}
    pos = frame_positions.get(fid)
    if pos is None:
        return None
    neighbor_pos = pos + offset
    if neighbor_pos < 0 or neighbor_pos >= len(frame_ids):
        return None
    return image_paths_by_fid.get(frame_ids[neighbor_pos])


def refine_phase6_video_item(
    item: FrameWorkItem,
    *,
    context: VideoRefineContext,
    total: int,
) -> VideoRefineResult:
    idx, fid, image_path, prompt_data, video_prompt_file, out_path, update_frame_ids = item
    prompt_state = dict(prompt_data)
    prompt_state["refined_by"] = ""
    checkpoint_current = bool(prompt_state.pop("_rep_video_prompt_checkpoint_current", False))
    bundle_prompt_ready = bool(str(prompt_state.get("video_bundle_prompt") or "").strip())
    stats_key = "refine_failed"

    if context.dry_run:
        prompt_state["refined_by"] = "skipped:dry_run"
        stats_key = "refine_skipped"
    elif bundle_prompt_ready:
        prompt_state["refined_by"] = "skipped:video_bundle_prompt"
        prompt_state["rep_video_prompt_status"] = str(
            prompt_state.get("rep_video_prompt_status") or "skipped:video_bundle_prompt"
        )
        stats_key = "refine_skipped"
        context.log(f"  [{idx}/{total}] {fid}: video bundle prompt ready -- skipping per-frame REP prompt")
    elif checkpoint_current and str(prompt_state.get("rep_video_prompt") or "").strip():
        prompt_state["refined_by"] = "skipped:rep_video_prompt_checkpoint"
        prompt_state["rep_video_prompt_status"] = str(
            prompt_state.get("rep_video_prompt_status") or "checkpoint_reused"
        )
        stats_key = "refine_skipped"
        context.log(f"  [{idx}/{total}] {fid}: REP video prompt checkpoint current -- reusing")
    elif not context.refine_enabled:
        prompt_state["refined_by"] = "skipped:no_api_key"
        stats_key = "refine_skipped"
        context.log_warn(f"  [{idx}/{total}] {fid}: REP video prompt skipped (no_api_key) -- using graph prompt")
    else:
        try:
            prompt_state = context.run_async(
                context.refine_rep_video_prompt(
                    prompt_state,
                    context.project_dir,
                    manifest_context=context.manifest_context,
                    previous_image_path=neighbor_frame_image(
                        fid,
                        -1,
                        frame_ids=context.frame_ids,
                        image_paths_by_fid=context.image_paths_by_fid,
                    ),
                    next_image_path=neighbor_frame_image(
                        fid,
                        1,
                        frame_ids=context.frame_ids,
                        image_paths_by_fid=context.image_paths_by_fid,
                    ),
                )
            )
        except Exception as exc:
            prompt_state["refined_by"] = f"failed:{type(exc).__name__}"
            prompt_state["rep_video_prompt_status"] = f"failed:{type(exc).__name__}"
            context.log_warn(f"  [{idx}/{total}] {fid}: REP video prompt raised {type(exc).__name__} -- using graph prompt")

        refined_by = str(prompt_state.get("refined_by", ""))
        status_kind = context.refine_status_kind(refined_by)
        if status_kind == "refined":
            stats_key = "refined"
        elif status_kind == "skipped":
            stats_key = "refine_skipped"
        else:
            stats_key = "refine_failed"

        if status_kind == "skipped":
            reason = refined_by.split(":", 1)[1] if ":" in refined_by else refined_by or "unknown"
            context.log_warn(f"  [{idx}/{total}] {fid}: REP video prompt skipped ({reason}) -- using graph prompt")
        elif status_kind == "failed":
            reason = refined_by.split(":", 1)[1] if ":" in refined_by else refined_by or "unknown"
            context.log_warn(f"  [{idx}/{total}] {fid}: REP video prompt failed ({reason}) -- using graph prompt")

    projected_payload = context.build_video_request_projection(prompt_state)
    video_prompt = projected_payload.get("motion_prompt", "") or prompt_state.get("prompt", "")
    dialogue_text = projected_payload.get("dialogue_text", "")
    rep_prompt_text = str(prompt_state.get("rep_video_prompt") or "").strip()
    bundle_context = prompt_state.get("video_bundle_compiled_context") or {}
    bundle_frames = bundle_context.get("frames") or []
    bundle_duration = 0.0
    if len(prompt_state.get("video_bundle_frame_ids") or []) > 1:
        for frame_payload in bundle_frames:
            try:
                bundle_duration += float(frame_payload.get("suggested_duration") or 0)
            except (TypeError, ValueError):
                continue
        if bundle_duration <= 0:
            bundle_duration = float(prompt_state.get("duration", 5)) * len(prompt_state.get("video_bundle_frame_ids") or [])
    dur = max(2, min(10, math.ceil(float(bundle_duration or prompt_state.get("duration", 5)))))
    prompt_state["duration"] = dur
    if not context.dry_run:
        video_prompt_file.write_text(
            json.dumps(prompt_state, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    if prompt_state.get("dialogue_fit_status") == "capped_to_model_max":
        context.log_warn(
            f"  [{idx}/{total}] {fid}: dialogue wants "
            f"{prompt_state.get('recommended_duration', dur)}s, capped to 10s"
        )

    extension_plan = context.first_dialogue_extension_plan(prompt_state)
    generation_item: GenerationQueueItem = (
        idx,
        fid,
        image_path,
        video_prompt,
        dialogue_text,
        dur,
        out_path,
        extension_plan,
        list(update_frame_ids or [fid]),
        list(projected_payload.get("reference_images") or prompt_state.get("reference_images") or []),
        str(projected_payload.get("prompt_sheet_video_text") or prompt_state.get("prompt_sheet_video_text") or ""),
    )
    return VideoRefineResult(
        generation_item=generation_item,
        stats_key=stats_key,
        rep_prompt_text=rep_prompt_text,
    )
