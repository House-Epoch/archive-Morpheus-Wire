"""Phase 6 populated video generation orchestration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, NoReturn

from pipeline import phase6_frame_worklist
from pipeline import phase6_transitions
from pipeline import phase6_video_finalize
from pipeline import phase6_video_planning  # noqa: F401 — accessed via module attr from pipeline.phases.phase_6_video
from pipeline import phase6_video_queue


_FALSEY_ENV_VALUES = {"0", "false", "no", "off"}
REP_VIDEO_PROMPT_ENABLE_ENV = "MORPHEUSWIRE_REP_VIDEO_PROMPT_ENABLE"


def rep_video_prompt_wave_enabled() -> bool:
    """Return whether the Phase 6 REP video-prompt wave is enabled by config."""
    return os.getenv(REP_VIDEO_PROMPT_ENABLE_ENV, "1").strip().lower() not in _FALSEY_ENV_VALUES


@dataclass(frozen=True)
class Phase6VideoDriverContext:
    project_dir: Path
    manifest_path: Path
    phase_timers: dict[str, Any]
    pipeline_run_id: str
    phase_env: str
    video_gen_concurrency: int
    video_refine_concurrency: int
    max_segments: int
    extension_segment_seconds: float
    cyan: str
    yellow: str
    red: str
    timer_factory: Callable[[], Any]
    graph_store_factory: Callable[..., Any]
    load_rep_manifest_context: Callable[..., str]
    dirty_pipeline_phases: Callable[[Path], list[int]]
    build_phase6_frame_worklist: Callable[..., Any]
    run_phase6_refine_generate_queue: Callable[..., Any]
    finalize_phase6_video_generation: Callable[..., None]
    safe_int: Callable[[Any, int], int]
    run_async: Callable[[Any], Any]
    assemble_video_prompt: Callable[..., dict[str, Any]]
    validate_video_prompt_node: Callable[[Any], Any]
    first_dialogue_extension_plan: Callable[[dict[str, Any]], dict[str, Any] | None]
    project_relative_path: Callable[[Path, Path], str]
    frame_image_path: Callable[[str], str]
    refine_rep_video_prompt: Callable[..., Any]
    build_video_request_projection: Callable[[dict[str, Any]], dict[str, Any]]
    refine_status_kind: Callable[[str], str]
    generate_video_clip: Callable[..., Any]
    generate_transition_clip: Callable[..., Any]
    generate_frame_extension_image: Callable[..., Any]
    extract_video_tail: Callable[..., Any]
    extract_video_head: Callable[..., Any]
    dialogue_transcription_can_track: Callable[..., bool]
    build_transcript_dialogue_extension_plan: Callable[..., dict[str, Any] | None]
    extend_dialogue_clip_from_remaining_text: Callable[..., Any]
    concat_video_parts: Callable[..., Any]
    progress_eta_suffix: Callable[..., str]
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
    log_header: Callable[[str], None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    log_err: Callable[[str], None]
    live_log: Callable[..., None]
    emit_substage: Callable[..., None]
    exit_pipeline: Callable[[int], NoReturn]


def run_phase6_video_generation_pipeline(
    *,
    dry_run: bool,
    context: Phase6VideoDriverContext,
) -> None:
    """Run the populated Phase 6 video generation path."""
    context.log_header("PHASE 6 -- Video Generation (Pipelined REP Prompt -> Generate)")
    context.emit_substage(phase=6, stage="6a", label="Rendering video clips")
    timer = context.timer_factory()
    context.phase_timers["phase_6"] = timer
    base = context.project_dir

    rep_prompt_wave_enabled = rep_video_prompt_wave_enabled()
    xai_key_configured = bool(os.getenv("XAI_API_KEY"))
    refine_enabled = not dry_run and rep_prompt_wave_enabled and xai_key_configured
    if not dry_run and not rep_prompt_wave_enabled:
        context.log_warn(
            f"{REP_VIDEO_PROMPT_ENABLE_ENV}=0 -- skipping REP video prompt wave and using graph prompts as-is"
        )
    elif not dry_run and not xai_key_configured:
        context.log_warn("XAI_API_KEY not set -- skipping REP video prompt wave and using graph prompts as-is")

    graph = None
    store = None
    try:
        store = context.graph_store_factory(str(base))
        graph = store.load()
        frame_ids = [frame_id for frame_id in graph.frame_order if frame_id in graph.frames]
    except FileNotFoundError:
        import json

        manifest = json.loads(context.manifest_path.read_text()) if context.manifest_path.exists() else {}
        frame_ids = [
            str(frame.get("frameId", "")).strip()
            for frame in manifest.get("frames", [])
            if str(frame.get("frameId", "")).strip()
        ]

    if not frame_ids:
        context.log_warn("No frames available for video generation -- nothing to generate")
        context.advance_phase(6, 7, dry_run)
        return

    clips_dir = base / "video" / "clips"
    video_prompt_dir = base / "video" / "prompts"
    if not dry_run:
        clips_dir.mkdir(parents=True, exist_ok=True)
        video_prompt_dir.mkdir(parents=True, exist_ok=True)

    total = len(frame_ids)
    context.log(f"Pipelining {total} frames: REP video prompt -> generate (as each completes)")
    force_regenerate_env = str(os.getenv("MORPHEUSWIRE_FORCE_PHASE6_REGEN") or "").strip().lower()
    force_regenerate_existing_clips = (
        force_regenerate_env in {"1", "true", "yes", "on"}
        or 6 in set(context.dirty_pipeline_phases(base))
    )
    if force_regenerate_existing_clips:
        context.log_warn("Phase 6 is dirty -- existing video clips will be regenerated")

    rep_manifest_context = context.load_rep_manifest_context(
        context.manifest_path,
        max_context_chars=context.safe_int(os.getenv("MORPHEUSWIRE_REP_VIDEO_MANIFEST_CONTEXT_CHARS"), 60000),
        log_warn=context.log_warn,
    )
    worklist_result = context.build_phase6_frame_worklist(
        frame_ids,
        graph=graph,
        project_dir=base,
        video_prompt_dir=video_prompt_dir,
        clips_dir=clips_dir,
        context=phase6_frame_worklist.FrameWorklistContext(
            assemble_video_prompt=context.assemble_video_prompt,
            validate_video_prompt_node=context.validate_video_prompt_node,
            first_dialogue_extension_plan=context.first_dialogue_extension_plan,
            project_relative_path=context.project_relative_path,
            frame_image_path=context.frame_image_path,
            log=context.log,
            log_warn=context.log_warn,
        ),
        dry_run=dry_run,
        force_regenerate_existing_clips=force_regenerate_existing_clips,
    )
    video_updates: dict[str, str] = dict(worklist_result.video_updates)
    missing_frame_images = int(worklist_result.missing or 0)
    if missing_frame_images:
        # W7: frames whose composed source image is missing are silently
        # excluded from the worklist; surface them so the phase outcome
        # reflects the dropped frames instead of completing incomplete.
        context.log_err(
            f"{missing_frame_images} frame(s) skipped: composed frame image missing -- "
            "no video clip will be generated for them this run"
        )

    queue_result = context.run_phase6_refine_generate_queue(
        worklist_result.frame_items,
        existing_clip_skips=worklist_result.existing_clip_skips,
        context=phase6_video_queue.Phase6VideoQueueContext(
            project_dir=base,
            frame_ids=frame_ids,
            image_paths_by_fid=worklist_result.image_paths_by_fid,
            manifest_context=rep_manifest_context,
            refine_enabled=refine_enabled,
            dry_run=dry_run,
            video_gen_concurrency=context.video_gen_concurrency,
            video_refine_concurrency=context.video_refine_concurrency,
            max_segments=context.max_segments,
            extension_segment_seconds=context.extension_segment_seconds,
            cyan=context.cyan,
            yellow=context.yellow,
            red=context.red,
            run_async=context.run_async,
            refine_rep_video_prompt=context.refine_rep_video_prompt,
            build_video_request_projection=context.build_video_request_projection,
            refine_status_kind=context.refine_status_kind,
            first_dialogue_extension_plan=context.first_dialogue_extension_plan,
            generate_video_clip=context.generate_video_clip,
            generate_frame_extension_image=context.generate_frame_extension_image,
            dialogue_transcription_can_track=context.dialogue_transcription_can_track,
            build_transcript_dialogue_extension_plan=context.build_transcript_dialogue_extension_plan,
            extend_dialogue_clip_from_remaining_text=context.extend_dialogue_clip_from_remaining_text,
            concat_video_parts=context.concat_video_parts,
            project_relative_path=context.project_relative_path,
            progress_eta_suffix=context.progress_eta_suffix,
            log=context.log,
            log_ok=context.log_ok,
            log_warn=context.log_warn,
            log_err=context.log_err,
            live_log=context.live_log,
        ),
    )
    video_updates.update(queue_result.video_updates)

    transition_stats = phase6_transitions.run_phase6_clip_transitions(
        frame_ids=frame_ids,
        video_updates=video_updates,
        force_regenerate=force_regenerate_existing_clips,
        context=phase6_transitions.Phase6TransitionContext(
            project_dir=base,
            dry_run=dry_run,
            pipeline_run_id=context.pipeline_run_id,
            phase_env=context.phase_env,
            extract_video_tail=context.extract_video_tail,
            extract_video_head=context.extract_video_head,
            generate_transition_clip=context.generate_transition_clip,
            project_relative_path=context.project_relative_path,
            progress_eta_suffix=context.progress_eta_suffix,
            emit_substage=context.emit_substage,
            log=context.log,
            log_ok=context.log_ok,
            log_warn=context.log_warn,
            log_err=context.log_err,
            live_log=context.live_log,
        ),
    )
    queue_result.stats.update({f"transition_{key}": value for key, value in transition_stats.items()})
    queue_result.stats["missing_frame_images"] = missing_frame_images

    context.finalize_phase6_video_generation(
        project_dir=base,
        clips_dir=clips_dir,
        graph=graph,
        store=store,
        frame_ids=frame_ids,
        rep_prompt_updates=queue_result.rep_prompt_updates,
        video_updates=video_updates,
        video_prompt_nodes_updated=worklist_result.video_prompt_nodes_updated,
        stats=queue_result.stats,
        timer=timer,
        dry_run=dry_run,
        context=phase6_video_finalize.Phase6VideoFinalizeContext(
            pipeline_run_id=context.pipeline_run_id,
            phase_env=context.phase_env,
            mark_frame_video=context.mark_frame_video,
            save_graph_projection=context.save_graph_projection,
            collect_files_in=context.collect_files_in,
            save_phase_report=context.save_phase_report,
            run_quality_gate=context.run_quality_gate,
            list_dir_files=context.list_dir_files,
            emit_event=context.emit_event,
            block_phase=context.block_phase,
            advance_phase=context.advance_phase,
            video_clips_dir=context.video_clips_dir,
            log=context.log,
            log_ok=context.log_ok,
            log_warn=context.log_warn,
            exit_pipeline=context.exit_pipeline,
        ),
    )
