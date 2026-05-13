"""Phase 6 video generation finalization helpers."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, NoReturn


@dataclass(frozen=True)
class Phase6VideoFinalizeContext:
    pipeline_run_id: str
    phase_env: str
    mark_frame_video: Callable[..., None]
    save_graph_projection: Callable[..., None]
    collect_files_in: Callable[[Path], list[Path]]
    save_phase_report: Callable[..., None]
    run_quality_gate: Callable[[int, Path], bool]
    list_dir_files: Callable[[Path], int]
    emit_event: Callable[..., None]
    block_phase: Callable[..., dict[str, Any]]
    advance_phase: Callable[[int, int, bool], dict[str, Any]]
    video_clips_dir: Callable[[], str]
    log: Callable[[str], None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    exit_pipeline: Callable[[int], NoReturn]


def finalize_phase6_video_generation(
    *,
    project_dir: Path,
    clips_dir: Path,
    graph: Any,
    store: Any,
    video_bundles: list[dict[str, Any]] | tuple[dict[str, Any], ...],
    frame_ids: list[str],
    rep_prompt_updates: dict[str, str],
    video_updates: dict[str, str],
    video_prompt_nodes_updated: bool,
    stats: dict[str, int],
    timer: Any,
    dry_run: bool,
    context: Phase6VideoFinalizeContext,
) -> None:
    if not dry_run and graph is not None and store is not None and (
        video_updates or rep_prompt_updates or video_prompt_nodes_updated
    ):
        for fid, rep_prompt_text in rep_prompt_updates.items():
            frame = graph.frames.get(fid)
            if frame is not None:
                frame.rep_video_prompt = rep_prompt_text
        for fid, rel_path in video_updates.items():
            context.mark_frame_video(
                graph,
                fid,
                rel_path,
                run_id=context.pipeline_run_id,
                actor="video_generation",
                phase=os.environ.get(context.phase_env, ""),
            )
        context.save_graph_projection(graph, project_dir, store=store)

    if not dry_run:
        clips = list(clips_dir.rglob("*.mp4"))
        context.log_ok(f"{len(clips)} video clip(s) in {context.video_clips_dir()}/")
        context.log("Clips created by Phase 6:")
        context.list_dir_files(clips_dir)
        created_files = context.collect_files_in(clips_dir)
        context.save_phase_report(6, timer, "phase_6_programmatic", None, created_files)

        if not context.run_quality_gate(6, project_dir):
            context.log_warn("Phase 6 quality gate has warnings — proceeding")

    enforce_phase6_video_clip_gate(
        project_dir=project_dir,
        clips_dir=clips_dir,
        video_bundles=video_bundles,
        frame_ids=frame_ids,
        stats=stats,
        dry_run=dry_run,
        context=context,
    )
    context.advance_phase(6, 7, dry_run)
    context.log_ok(f"Phase 6 complete in {timer.elapsed_str()}")


def enforce_phase6_video_clip_gate(
    *,
    project_dir: Path,
    clips_dir: Path,
    video_bundles: list[dict[str, Any]] | tuple[dict[str, Any], ...],
    frame_ids: list[str],
    stats: dict[str, int],
    dry_run: bool,
    context: Phase6VideoFinalizeContext,
) -> None:
    if dry_run:
        return
    try:
        expected_clip_count = len(video_bundles) if video_bundles else len(frame_ids)
        produced_clip_count = len(list(clips_dir.rglob("*.mp4")))
        if expected_clip_count > 0 and produced_clip_count == 0:
            blocked_details = {
                "expected_clips": expected_clip_count,
                "produced_clips": produced_clip_count,
                "gen_failed": int(stats.get("gen_failed", 0) or 0),
                "refine_failed": int(stats.get("refine_failed", 0) or 0),
                "extension_failed": int(stats.get("extension_failed", 0) or 0),
            }
            context.emit_event(
                project_dir,
                event="worker_phase_blocked",
                level="ERROR",
                run_id=context.pipeline_run_id,
                phase="phase_6",
                details={
                    "reason": "video_clips_incomplete",
                    **blocked_details,
                },
            )
            context.block_phase(
                6,
                "video_clips_incomplete",
                blocked_details,
                dry_run,
            )
            context.log_warn(
                f"Phase 6 checkpointed as blocked: "
                f"{produced_clip_count}/{expected_clip_count} clips generated. "
                "Operator must heal video generation and retry; "
                "pipeline will NOT auto-advance to Phase 7."
            )
            context.exit_pipeline(43)
    except SystemExit:
        raise
    except Exception as gate_err:
        context.log_warn(f"Video-clip gate check failed unexpectedly: {gate_err}")
