"""Phase 6 REP video context and bundle planning helpers."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


@dataclass(frozen=True)
class VideoBundlePlanningContext:
    build_video_push_judge_contexts: Callable[..., list[dict[str, Any]]]
    judge_rep_video_push_boundaries: Callable[..., Any]
    plan_video_prompt_bundles: Callable[..., list[dict[str, Any]]]
    merge_existing_video_bundle_prompts: Callable[..., int]
    refine_rep_video_bundle_prompt: Callable[..., Any]
    write_video_prompt_bundles: Callable[..., Any]
    run_async: Callable[[Any], Any]
    log: Callable[[str], None]
    log_warn: Callable[[str], None]


@dataclass(frozen=True)
class VideoBundlePlanningResult:
    video_bundles: list[dict[str, Any]]
    bundle_by_frame: dict[str, dict[str, Any]]
    bundle_anchor_by_id: dict[str, str]
    bundle_clip_rel_by_id: dict[str, str]
    visual_push_report: dict[str, Any]


def load_rep_manifest_context(
    manifest_path: Path | None,
    *,
    max_context_chars: int,
    log_warn: Callable[[str], None],
) -> str:
    if not manifest_path or not manifest_path.exists():
        return ""
    try:
        rep_manifest_context = manifest_path.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        log_warn(f"Phase 6 REP manifest context unavailable: {exc}")
        return ""

    if max_context_chars > 0 and len(rep_manifest_context) > max_context_chars:
        omitted = len(rep_manifest_context) - max_context_chars
        return (
            rep_manifest_context[:max_context_chars].rstrip()
            + f"\n...[truncated {omitted} chars for phase-6 REP video prompt context]"
        )
    return rep_manifest_context


def plan_phase6_video_bundles(
    graph: Any | None,
    project_dir: Path,
    frame_ids: list[str],
    *,
    context: VideoBundlePlanningContext,
    refine_enabled: bool,
    judge_enabled: bool,
    dry_run: bool,
) -> VideoBundlePlanningResult:
    video_bundles: list[dict[str, Any]] = []
    bundle_by_frame: dict[str, dict[str, Any]] = {}
    bundle_anchor_by_id: dict[str, str] = {}
    bundle_clip_rel_by_id: dict[str, str] = {}
    visual_push_report: dict[str, Any] = {"status": "skipped:no_graph", "decisions": []}

    if graph is None:
        return VideoBundlePlanningResult(
            video_bundles=video_bundles,
            bundle_by_frame=bundle_by_frame,
            bundle_anchor_by_id=bundle_anchor_by_id,
            bundle_clip_rel_by_id=bundle_clip_rel_by_id,
            visual_push_report=visual_push_report,
        )

    visual_push_decisions: list[dict[str, Any]] = []
    if refine_enabled and judge_enabled and not dry_run:
        contexts = context.build_video_push_judge_contexts(graph, project_dir, frame_ids)
        if sum(1 for item in contexts if item.get("image_exists")) >= 2:
            visual_push_report = context.run_async(
                context.judge_rep_video_push_boundaries(contexts, project_dir)
            )
            visual_push_decisions = list(visual_push_report.get("decisions") or [])
            context.log(
                "REP visual push judge: "
                f"{visual_push_report.get('status')} "
                f"({len(visual_push_decisions)} adjacent decision(s))"
            )
        else:
            visual_push_report = {"status": "skipped:missing_frame_images", "decisions": []}
            context.log_warn("REP visual push judge skipped -- fewer than two rendered frame images exist")
    elif judge_enabled and not refine_enabled:
        visual_push_report = {"status": "skipped:no_api_key", "decisions": []}

    video_bundles = context.plan_video_prompt_bundles(
        graph,
        project_dir,
        visual_push_decisions=visual_push_decisions,
        dry_run=dry_run,
    )
    reused_bundle_prompts = 0 if dry_run else context.merge_existing_video_bundle_prompts(project_dir, video_bundles)
    if reused_bundle_prompts:
        context.log(f"Reused {reused_bundle_prompts} video bundle prompt checkpoint(s)")
    if refine_enabled and not dry_run:
        refined_bundles: list[dict[str, Any]] = []
        for bundle in video_bundles:
            refined_bundles.append(context.run_async(context.refine_rep_video_bundle_prompt(bundle, project_dir)))
        video_bundles = refined_bundles
    elif not refine_enabled and not dry_run:
        for bundle in video_bundles:
            if not str(bundle.get("video_bundle_prompt") or "").strip():
                bundle["video_bundle_prompt_status"] = "skipped:no_api_key"
    if not dry_run:
        context.write_video_prompt_bundles(project_dir, video_bundles)

    for bundle in video_bundles:
        bundle_id = str(bundle.get("bundle_id") or "").strip()
        bundle_frames = [str(frame_id) for frame_id in bundle.get("frame_ids") or [] if str(frame_id).strip()]
        if not bundle_id or not bundle_frames:
            continue
        bundle_anchor_by_id[bundle_id] = bundle_frames[0]
        bundle_clip_rel_by_id[bundle_id] = f"video/clips/bundles/{bundle_id}.mp4"
        for frame_id in bundle_frames:
            bundle_by_frame[frame_id] = bundle
    if video_bundles:
        multi_frame_pushes = sum(1 for bundle in video_bundles if len(bundle.get("frame_ids") or []) > 1)
        context.log(f"Video bundles planned: {len(video_bundles)} total, {multi_frame_pushes} multi-frame push(es)")

    return VideoBundlePlanningResult(
        video_bundles=video_bundles,
        bundle_by_frame=bundle_by_frame,
        bundle_anchor_by_id=bundle_anchor_by_id,
        bundle_clip_rel_by_id=bundle_clip_rel_by_id,
        visual_push_report=visual_push_report,
    )
