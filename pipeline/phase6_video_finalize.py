"""Phase 6 video generation finalization helpers."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, NoReturn

from pipeline import phase6_transitions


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
        frame_ids=frame_ids,
        video_updates=video_updates,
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
    frame_ids: list[str],
    stats: dict[str, int],
    dry_run: bool,
    context: Phase6VideoFinalizeContext,
    video_updates: dict[str, str] | None = None,
) -> None:
    if dry_run:
        return
    try:
        video_updates = video_updates or {}
        expected_clip_count = len(frame_ids)

        def _clip_exists_for_frame(frame_id: str) -> bool:
            rel_or_abs = str(video_updates.get(frame_id) or "").strip()
            candidates: list[Path] = []
            if rel_or_abs:
                path = Path(rel_or_abs)
                candidates.append(path if path.is_absolute() else project_dir / path)
            candidates.extend(
                [
                    clips_dir / f"{frame_id}.mp4",
                    clips_dir / f"{frame_id}.mov",
                    clips_dir / f"{frame_id}.webm",
                ]
            )
            return any(path.exists() and path.is_file() for path in candidates)

        missing_clip_frame_ids = [frame_id for frame_id in frame_ids if not _clip_exists_for_frame(frame_id)]
        produced_clip_count = expected_clip_count - len(missing_clip_frame_ids)
        missing_transition_pair_ids = (
            phase6_transitions.missing_untracked_transition_pair_ids(project_dir, frame_ids)
            if expected_clip_count > 1
            else []
        )
        # Frames can fail while a (stale or partial) clip file still exists on
        # disk -- e.g. a mid-family dialogue-extension failure (O9) or a frame
        # whose source image vanished (W7). Failure counters must block the
        # phase even when every expected clip path resolves to a file.
        failure_counts = {
            "gen_failed": int(stats.get("gen_failed", 0) or 0),
            "refine_failed": int(stats.get("refine_failed", 0) or 0),
            "extension_failed": int(stats.get("extension_failed", 0) or 0),
            "missing_frame_images": int(stats.get("missing_frame_images", 0) or 0),
        }
        has_generation_failures = any(count > 0 for count in failure_counts.values())
        if missing_clip_frame_ids or missing_transition_pair_ids or has_generation_failures:
            if missing_clip_frame_ids:
                reason = "video_clips_incomplete"
            elif missing_transition_pair_ids:
                reason = "video_transitions_unattempted"
            else:
                reason = "video_generation_failures"
            blocked_details = {
                "expected_clips": expected_clip_count,
                "produced_clips": produced_clip_count,
                "missing_clip_frame_ids": missing_clip_frame_ids[:20],
                "expected_transition_pairs": max(0, expected_clip_count - 1),
                "missing_transition_pair_ids": missing_transition_pair_ids[:20],
                "gen_failed": failure_counts["gen_failed"],
                "refine_failed": failure_counts["refine_failed"],
                "extension_failed": failure_counts["extension_failed"],
                "missing_frame_images": failure_counts["missing_frame_images"],
                "transition_skipped_failed": int(stats.get("transition_skipped_failed", 0) or 0),
            }
            context.emit_event(
                project_dir,
                event="worker_phase_blocked",
                level="ERROR",
                run_id=context.pipeline_run_id,
                phase="phase_6",
                details={
                    "reason": reason,
                    **blocked_details,
                },
            )
            context.block_phase(
                6,
                reason,
                blocked_details,
                dry_run,
            )
            if missing_clip_frame_ids:
                context.log_warn(
                    f"Phase 6 checkpointed as blocked: "
                    f"{produced_clip_count}/{expected_clip_count} clips generated. "
                    "Operator must heal video generation and retry; "
                    "pipeline will NOT auto-advance to Phase 7."
                )
            elif missing_transition_pair_ids:
                context.log_warn(
                    f"Phase 6 checkpointed as blocked: "
                    f"{len(missing_transition_pair_ids)} transition pair(s) were never attempted. "
                    "Operator must heal transition generation and retry; "
                    "pipeline will NOT auto-advance to Phase 7."
                )
            else:
                failure_summary = ", ".join(
                    f"{key}={count}" for key, count in failure_counts.items() if count > 0
                )
                context.log_warn(
                    f"Phase 6 checkpointed as blocked: generation failures recorded "
                    f"({failure_summary}). Operator must heal video generation and retry; "
                    "pipeline will NOT auto-advance to Phase 7."
                )
            context.exit_pipeline(43)
    except SystemExit:
        raise
    except Exception as gate_err:
        # O11: a gate exception must block advancement, never be swallowed --
        # advancing past a broken gate ships an unverified Phase 6.
        context.log_warn(
            f"Video-clip gate check failed unexpectedly: {gate_err} -- blocking Phase 6"
        )
        try:
            context.emit_event(
                project_dir,
                event="worker_phase_blocked",
                level="ERROR",
                run_id=context.pipeline_run_id,
                phase="phase_6",
                details={"reason": "video_clip_gate_error", "error": str(gate_err)},
            )
            context.block_phase(
                6,
                "video_clip_gate_error",
                {"error": str(gate_err)},
                dry_run,
            )
        finally:
            context.exit_pipeline(43)
