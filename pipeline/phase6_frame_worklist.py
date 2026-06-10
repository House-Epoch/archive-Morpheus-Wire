"""Phase 6 frame work-list construction helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from pipeline import phase6_video_extension
from pipeline import phase6_video_media


FrameWorkItem = tuple[int, str, Path, dict[str, Any], Path, Path, list[str]]


@dataclass(frozen=True)
class FrameWorklistContext:
    assemble_video_prompt: Callable[..., dict[str, Any]]
    validate_video_prompt_node: Callable[[Any], Any]
    first_dialogue_extension_plan: Callable[[dict[str, Any]], dict[str, Any] | None]
    project_relative_path: Callable[[Path, Path], str]
    frame_image_path: Callable[[str], str]
    log: Callable[[str], None]
    log_warn: Callable[[str], None]
    # Checkpoint-validity probe for existing clips (W6). Defaults to the
    # ffprobe-backed validator; injectable for tests.
    video_file_is_valid: Callable[[Path], bool] | None = None


def _clip_checkpoint_valid(context: FrameWorklistContext, path: Path) -> bool:
    validator = context.video_file_is_valid or phase6_video_media.video_file_is_valid
    return bool(validator(path))


@dataclass(frozen=True)
class FrameWorklistResult:
    frame_items: list[FrameWorkItem]
    image_paths_by_fid: dict[str, Path]
    missing: int
    existing_clip_skips: int
    video_updates: dict[str, str]
    video_prompt_nodes_updated: bool


def _safe_float(value: Any, fallback: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def _extension_dialogue_text(prompt_data: dict[str, Any], extension_plan: dict[str, Any]) -> str:
    return str(
        extension_plan.get("dialogue_text")
        or prompt_data.get("dialogue_text")
        or prompt_data.get("dialogue_line")
        or prompt_data.get("dialogue")
        or ""
    ).strip()


def build_phase6_frame_worklist(
    frame_ids: list[str],
    *,
    graph: Any | None,
    project_dir: Path,
    video_prompt_dir: Path,
    clips_dir: Path,
    context: FrameWorklistContext,
    dry_run: bool,
    force_regenerate_existing_clips: bool = False,
) -> FrameWorklistResult:
    frame_items: list[FrameWorkItem] = []
    image_paths_by_fid: dict[str, Path] = {}
    missing = 0
    existing_clip_skips = 0
    video_updates: dict[str, str] = {}
    video_prompt_nodes_updated = False
    total = len(frame_ids)

    for i, fid in enumerate(frame_ids, 1):
        video_prompt_file = video_prompt_dir / f"{fid}_video.json"
        existing_prompt_data: dict[str, Any] = {}
        if graph is not None:
            prompt_data = context.assemble_video_prompt(graph, fid, project_dir=project_dir)
            video_prompt_node = prompt_data.get("video_prompt_node")
            if video_prompt_node:
                try:
                    graph.video_prompt_nodes[fid] = context.validate_video_prompt_node(video_prompt_node)
                    video_prompt_nodes_updated = True
                except Exception as exc:
                    context.log_warn(f"  [{i}/{total}] {fid}: video prompt node validation failed -- {exc}")
            if video_prompt_file.exists():
                try:
                    existing_prompt_data = json.loads(video_prompt_file.read_text(encoding="utf-8"))
                except Exception as exc:
                    context.log_warn(f"  [{i}/{total}] {fid}: existing video prompt checkpoint unreadable -- {exc}")
        else:
            if not video_prompt_file.exists():
                raise RuntimeError(
                    f"Missing video prompt JSON for frame {fid}: {video_prompt_file}"
                )
            prompt_data = json.loads(video_prompt_file.read_text(encoding="utf-8"))
        image_rel = prompt_data.get("input_image_path", "") or context.frame_image_path(fid)
        image_path = Path(image_rel)
        if not image_path.is_absolute():
            image_path = project_dir / image_path
        if not image_path.exists():
            context.log_warn(f"  [{i}/{total}] {fid}: composed frame missing -- skipping")
            missing += 1
            continue
        image_paths_by_fid[fid] = image_path
        update_frame_ids = [fid]
        existing_rep_prompt = str(existing_prompt_data.get("rep_video_prompt") or "").strip()
        rep_prompt_too_long = len(existing_rep_prompt) > 1000
        # Checkpoint reuse requires the prompt file to be strictly newer than
        # the composed image (">" not ">=", so same-second regenerations are
        # not treated as current) AND the assembled base video prompt to match
        # what the checkpoint was refined from -- graph edits that change the
        # prompt without re-rendering the image must invalidate the cache.
        rep_prompt_source_unchanged = (
            str(existing_prompt_data.get("prompt") or "") == str(prompt_data.get("prompt") or "")
        )
        if (
            existing_rep_prompt
            and not rep_prompt_too_long
            and rep_prompt_source_unchanged
            and video_prompt_file.stat().st_mtime > image_path.stat().st_mtime
        ):
            prompt_data["rep_video_prompt"] = existing_rep_prompt
            prompt_data["rep_video_prompt_status"] = str(
                existing_prompt_data.get("rep_video_prompt_status") or "checkpoint_reused"
            )
            prompt_data["_rep_video_prompt_checkpoint_current"] = True
        out_path = clips_dir / f"{fid}.mp4"
        extension_plan = context.first_dialogue_extension_plan(prompt_data)
        expected_extension_path = (
            phase6_video_extension.final_dialogue_extension_clip_path(
                out_path,
                extension_plan,
                dialogue_text=_extension_dialogue_text(prompt_data, extension_plan),
                primary_clip_seconds=_safe_float(
                    extension_plan.get("primary_clip_duration_sec") if extension_plan else None,
                    _safe_float(prompt_data.get("duration"), 0.0),
                ),
                segment_seconds=_safe_float(
                    extension_plan.get("extension_segment_duration_sec") if extension_plan else None,
                    0.0,
                ),
            )
            if extension_plan
            else None
        )
        existing_clip_valid = _clip_checkpoint_valid(context, out_path)
        if out_path.exists() and out_path.stat().st_size > 5000 and not existing_clip_valid:
            context.log_warn(
                f"  [{i}/{total}] {fid}: existing clip failed validation (truncated/corrupt) -- regenerating"
            )
        if existing_clip_valid:
            if force_regenerate_existing_clips:
                prompt_data["_force_regenerate_clip"] = True
                frame_items.append((i, fid, image_path, prompt_data, video_prompt_file, out_path, update_frame_ids))
                context.log(
                    f"  [{i}/{total}] {fid}: clip exists ({out_path.stat().st_size:,}B) "
                    "-- regenerating because phase 6 is dirty"
                )
                continue
            expected_extension_valid = bool(
                expected_extension_path and _clip_checkpoint_valid(context, expected_extension_path)
            )
            if extension_plan and not expected_extension_valid:
                frame_items.append((i, fid, image_path, prompt_data, video_prompt_file, out_path, update_frame_ids))
                continue
            if extension_plan and expected_extension_path and expected_extension_valid:
                rel_path = (
                    context.project_relative_path(project_dir, expected_extension_path)
                    or str(expected_extension_path)
                )
            else:
                rel_path = context.project_relative_path(project_dir, out_path) or str(out_path)
            for update_fid in update_frame_ids:
                video_updates[update_fid] = rel_path
            existing_clip_skips += 1
            context.log(
                f"  [{i}/{total}] {fid}: clip exists ({out_path.stat().st_size:,}B) "
                "-- skipping refinement/generation"
            )
            continue
        frame_items.append((i, fid, image_path, prompt_data, video_prompt_file, out_path, update_frame_ids))

    return FrameWorklistResult(
        frame_items=frame_items,
        image_paths_by_fid=image_paths_by_fid,
        missing=missing,
        existing_clip_skips=existing_clip_skips,
        video_updates=video_updates,
        video_prompt_nodes_updated=video_prompt_nodes_updated,
    )
