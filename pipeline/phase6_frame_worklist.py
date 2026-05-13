"""Phase 6 frame work-list construction helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


FrameWorkItem = tuple[int, str, Path, dict[str, Any], Path, Path, list[str]]


@dataclass(frozen=True)
class FrameWorklistContext:
    assemble_video_prompt: Callable[..., dict[str, Any]]
    apply_video_bundle_to_prompt: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]
    validate_video_prompt_node: Callable[[Any], Any]
    first_dialogue_extension_plan: Callable[[dict[str, Any]], dict[str, Any] | None]
    project_relative_path: Callable[[Path, Path], str]
    frame_image_path: Callable[[str], str]
    log: Callable[[str], None]
    log_warn: Callable[[str], None]


@dataclass(frozen=True)
class FrameWorklistResult:
    frame_items: list[FrameWorkItem]
    image_paths_by_fid: dict[str, Path]
    missing: int
    existing_clip_skips: int
    video_updates: dict[str, str]
    video_prompt_nodes_updated: bool


def build_phase6_frame_worklist(
    frame_ids: list[str],
    *,
    graph: Any | None,
    project_dir: Path,
    video_prompt_dir: Path,
    clips_dir: Path,
    bundle_by_frame: dict[str, dict[str, Any]],
    bundle_anchor_by_id: dict[str, str],
    bundle_clip_rel_by_id: dict[str, str],
    context: FrameWorklistContext,
    dry_run: bool,
) -> FrameWorklistResult:
    frame_items: list[FrameWorkItem] = []
    image_paths_by_fid: dict[str, Path] = {}
    missing = 0
    existing_clip_skips = 0
    video_updates: dict[str, str] = {}
    video_prompt_nodes_updated = False
    queued_video_pushes: set[str] = set()
    total = len(frame_ids)

    for i, fid in enumerate(frame_ids, 1):
        video_prompt_file = video_prompt_dir / f"{fid}_video.json"
        existing_prompt_data: dict[str, Any] = {}
        if graph is not None:
            prompt_data = context.assemble_video_prompt(graph, fid, project_dir=project_dir)
            bundle = bundle_by_frame.get(fid)
            if bundle is not None:
                prompt_data = context.apply_video_bundle_to_prompt(prompt_data, bundle)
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
        bundle = bundle_by_frame.get(fid)
        bundle_id = str((bundle or {}).get("bundle_id") or "").strip()
        push_key = fid
        multi_frame_bundle = False
        if bundle_id:
            bundle_frame_ids = [
                str(frame_id)
                for frame_id in (bundle or {}).get("frame_ids") or []
                if str(frame_id).strip()
            ]
            update_frame_ids = bundle_frame_ids or [fid]
            multi_frame_bundle = len(update_frame_ids) > 1
            if multi_frame_bundle:
                push_key = bundle_id
                out_rel = bundle_clip_rel_by_id.get(bundle_id) or f"video/clips/bundles/{bundle_id}.mp4"
                out_path = project_dir / out_rel
                prompt_data["video_bundle_output_path"] = out_rel
                if not dry_run:
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                if fid != bundle_anchor_by_id.get(bundle_id, fid):
                    if not dry_run:
                        video_prompt_file.write_text(
                            json.dumps(prompt_data, indent=2, ensure_ascii=False),
                            encoding="utf-8",
                        )
                    continue
                if push_key in queued_video_pushes:
                    continue
                queued_video_pushes.add(push_key)
        existing_rep_prompt = str(existing_prompt_data.get("rep_video_prompt") or "").strip()
        rep_prompt_too_long = len(existing_rep_prompt) > 1000
        if existing_rep_prompt and video_prompt_file.stat().st_mtime >= image_path.stat().st_mtime and not rep_prompt_too_long:
            prompt_data["rep_video_prompt"] = existing_rep_prompt
            prompt_data["rep_video_prompt_status"] = str(
                existing_prompt_data.get("rep_video_prompt_status") or "checkpoint_reused"
            )
            prompt_data["_rep_video_prompt_checkpoint_current"] = True
        if not multi_frame_bundle:
            out_path = clips_dir / f"{fid}.mp4"
        extension_plan = context.first_dialogue_extension_plan(prompt_data)
        extended_out_path = out_path.with_name(f"{out_path.stem}_extended{out_path.suffix}")
        if out_path.exists() and out_path.stat().st_size > 5000:
            if extension_plan and not (extended_out_path.exists() and extended_out_path.stat().st_size > 5000):
                frame_items.append((i, fid, image_path, prompt_data, video_prompt_file, out_path, update_frame_ids))
                continue
            if extension_plan and extended_out_path.exists() and extended_out_path.stat().st_size > 5000:
                rel_path = context.project_relative_path(project_dir, extended_out_path) or str(extended_out_path)
            else:
                rel_path = context.project_relative_path(project_dir, out_path) or str(out_path)
            for update_fid in update_frame_ids:
                video_updates[update_fid] = rel_path
            existing_clip_skips += 1
            context.log(f"  [{i}/{total}] {fid}: clip exists ({out_path.stat().st_size:,}B) -- skipping refinement/generation")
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
