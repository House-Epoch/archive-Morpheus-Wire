"""Phase 6 video generation driver."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.telemetry import PHASE_ENV, emit_event
from media.ffmpeg_runner import run_ffmpeg, run_ffprobe
from media.paths import frame_image_path, video_clips_dir

from pipeline import phase5_frame_worker as _phase5_frame_worker
from pipeline import phase6_dialogue_extension as _phase6_dialogue_extension
from pipeline import phase6_video_clips as _phase6_video_clips
from pipeline import phase6_video_driver as _phase6_video_driver
from pipeline import phase6_video_extension as _phase6_video_extension
from pipeline import phase6_video_media as _phase6_video_media
from pipeline import phase6_video_stitching as _phase6_video_stitching
from pipeline import phase6_video_transcription as _phase6_video_transcription
from pipeline import project_runtime_config as _project_runtime_config
from pipeline import reporting as _pipeline_reporting
from pipeline import whisper_check as _whisper_check
from pipeline.manifest_runtime import advance_phase, block_phase
from pipeline.phase6_video_driver import Phase6VideoDriverContext, run_phase6_video_generation_pipeline
from pipeline.quality_gates import run_quality_gate
from pipeline.runtime.log import (
    CYAN,
    RED,
    YELLOW,
    _progress_eta_suffix,
    emit_substage,
    log,
    log_err,
    log_header,
    log_ok,
    log_warn,
)
from pipeline.runtime.streaming import _stream_subprocess
from pipeline.runtime.timer import Timer
from pipeline.video_prompt_projection import build_video_request_projection

VIDEO_GEN_CONCURRENCY = max(1, int(os.getenv("MORPHEUSWIRE_VIDEO_CONCURRENCY", "2")))
VIDEO_REFINE_CONCURRENCY = max(1, int(os.getenv("MORPHEUSWIRE_VIDEO_REFINE_CONCURRENCY", "5")))
VIDEO_GEN_RETRIES = max(1, int(os.getenv("MORPHEUSWIRE_VIDEO_RETRIES", "3")))

_VIDEO_EXTENSION_TAIL_SECONDS = _whisper_check.VIDEO_EXTENSION_TAIL_SECONDS
_VIDEO_EXTENSION_SEGMENT_SECONDS = _whisper_check.VIDEO_EXTENSION_SEGMENT_SECONDS
_VIDEO_DIALOGUE_TRANSCRIPTION_ENABLED = _whisper_check.VIDEO_DIALOGUE_TRANSCRIPTION_ENABLED
_VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER = _whisper_check.VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER
_VIDEO_DIALOGUE_TRANSCRIPTION_MODEL = _whisper_check.VIDEO_DIALOGUE_TRANSCRIPTION_MODEL
_VIDEO_DIALOGUE_EXTENSION_MAX_ITERATIONS = _whisper_check.VIDEO_DIALOGUE_EXTENSION_MAX_ITERATIONS
_VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS = _VIDEO_DIALOGUE_EXTENSION_MAX_ITERATIONS
_VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD = _whisper_check.VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD

_SENSITIVE_FRAME_TOKENS = _phase5_frame_worker.SENSITIVE_FRAME_TOKENS


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Phase6VideoContext:
    project_dir: Path
    manifest_path: Path
    phase_timers: dict[str, Any]
    driver_context: Phase6VideoDriverContext | None
    timer_factory: Callable[[], Any]
    graph_store_factory: Callable[..., Any]
    advance_phase: Callable[[int, int, bool], Any]
    emit_substage: Callable[..., None]
    log_header: Callable[[str], None]
    log_warn: Callable[[str], None]


def _frame_ids_from_graph_or_manifest(context: Phase6VideoContext) -> list[str]:
    try:
        store = context.graph_store_factory(str(context.project_dir))
        graph = store.load()
        return [frame_id for frame_id in graph.frame_order if frame_id in graph.frames]
    except FileNotFoundError:
        manifest = json.loads(context.manifest_path.read_text()) if context.manifest_path.exists() else {}
        return [
            str(frame.get("frameId", "")).strip()
            for frame in manifest.get("frames", [])
            if str(frame.get("frameId", "")).strip()
        ]


def _reciprocity_gate(context: Phase6VideoContext) -> None:
    """Hybrid enforcement — the gate-at-video half.

    Re-check the Reciprocal Keyframe Model just before generation. WARN-class
    issues are logged; structural failures (missing transition, invalid
    anchor_role) are escalated to ERROR. Blocks only when
    MORPHEUSWIRE_RECIPROCITY_GATE is truthy, so the default flow stays
    non-breaking while operators can opt into a hard stop. Silent on
    pre-migration graphs (the validator no-ops when the model isn't authored).
    """
    try:
        from pipeline.graph.validators import validate_reciprocity
        graph = context.graph_store_factory(str(context.project_dir)).load()
    except FileNotFoundError:
        return
    except Exception as exc:  # noqa: bare-except-ok
        context.log_warn(f"reciprocity gate skipped (graph unavailable): {exc}")
        return
    issues = validate_reciprocity(graph, gate=True)
    if not issues:
        return
    for issue in issues:
        context.log_warn(
            f"  [reciprocity:{issue.get('severity')}] {issue.get('frame_id')}: {issue.get('message')}"
        )
    errors = [i for i in issues if i.get("severity") == "ERROR"]
    gate_on = os.getenv("MORPHEUSWIRE_RECIPROCITY_GATE", "").strip().lower() in {"1", "true", "yes", "on"}
    if errors and gate_on:
        raise RuntimeError(
            f"Reciprocity gate: {len(errors)} blocking reciprocal-model issue(s) at video time "
            "(unset MORPHEUSWIRE_RECIPROCITY_GATE to downgrade to warnings)."
        )


def run_phase_6_video(context: Phase6VideoContext, *, dry_run: bool = False) -> None:
    """Run Phase 6 video generation."""
    frame_ids = _frame_ids_from_graph_or_manifest(context)
    if frame_ids:
        _reciprocity_gate(context)
        if context.driver_context is None:
            raise RuntimeError("Phase 6 video driver context is required when frames exist")
        run_phase6_video_generation_pipeline(dry_run=dry_run, context=context.driver_context)
        return

    context.log_header("PHASE 6 -- Video Generation (Pipelined REP Prompt -> Generate)")
    context.emit_substage(phase=6, stage="6a", label="Rendering video clips")
    context.phase_timers["phase_6"] = context.timer_factory()
    context.log_warn("No frames available for video generation -- nothing to generate")
    context.advance_phase(6, 7, dry_run)


# ---------------------------------------------------------------------------
# Active config + wrapper helpers (moved from pipeline.legacy_runner per
# B.2 slice 18 part 2 of docs/archive/B2_LEGACY_RUNNER_DRAIN_PLAN.md).
# ---------------------------------------------------------------------------


@dataclass
class _Phase6ActiveConfig:
    project_dir: Path
    manifest_path: Path
    skills_dir: Path
    pipeline_run_id: str
    save_phase_report_fn: Callable[..., None]
    list_dir_files_fn: Callable[[Path], None]
    live_log_fn: Callable[[str, str], None]


_active: _Phase6ActiveConfig | None = None


def setup_phase_6(
    *,
    project_dir: Path,
    manifest_path: Path,
    skills_dir: Path,
    pipeline_run_id: str,
    save_phase_report_fn: Callable[..., None],
    list_dir_files_fn: Callable[[Path], None],
    live_log_fn: Callable[[str, str], None],
) -> None:
    """Bind the active state + legacy_runner closures (save_phase_report,
    list_dir_files, live_log) needed by phase_6 wrappers and driver context.

    live_log is passed in because LIVE_MODE is still mutated on
    legacy_runner via the --live CLI flag — it'll relocate with the CLI
    shell slice.
    """
    global _active
    _active = _Phase6ActiveConfig(
        project_dir=project_dir,
        manifest_path=manifest_path,
        skills_dir=skills_dir,
        pipeline_run_id=pipeline_run_id,
        save_phase_report_fn=save_phase_report_fn,
        list_dir_files_fn=list_dir_files_fn,
        live_log_fn=live_log_fn,
    )


def _require_active() -> _Phase6ActiveConfig:
    if _active is None:
        raise RuntimeError(
            "phase_6_video is not initialized — call setup_phase_6(...) "
            "before phase_6_video_generation."
        )
    return _active


def _frame_prompt_requires_sensitive_context(prompt_data: dict) -> bool:
    return _phase5_frame_worker.frame_prompt_requires_sensitive_context(prompt_data)


def _phase6_video_clip_context() -> _phase6_video_clips.VideoClipContext:
    cfg = _require_active()
    return _phase6_video_clips.VideoClipContext(
        project_dir=cfg.project_dir,
        skills_dir=cfg.skills_dir,
        env={**os.environ, "PROJECT_DIR": str(cfg.project_dir), "SKILLS_DIR": str(cfg.skills_dir)},
        stream_subprocess=_stream_subprocess,
        log=log,
        log_warn=log_warn,
        yellow=YELLOW,
        video_gen_retries=VIDEO_GEN_RETRIES,
    )


def _generate_video_clip(frame_id: str, image_path: Path, prompt: str,
                         duration: int, out_path: Path,
                         dialogue_text: str,
                         reference_images: list[str] | None = None,
                         prompt_sheet_video_text: str = "",
                         dry_run: bool = False) -> subprocess.CompletedProcess | None:
    return _phase6_video_clips.generate_video_clip(
        frame_id,
        image_path,
        prompt,
        duration,
        out_path,
        dialogue_text,
        context=_phase6_video_clip_context(),
        reference_images=reference_images,
        prompt_sheet_video_text=prompt_sheet_video_text,
        dry_run=dry_run,
    )


def _generate_transition_clip(transition_id: str, previous_video_path: Path,
                              next_video_path: Path, prompt: str, out_path: Path,
                              *, duration: int = -1, resolution: str = "480p",
                              model: str = "bytedance/seedance-2.0-fast",
                              generate_audio: bool = True,
                              dry_run: bool = False) -> subprocess.CompletedProcess | None:
    return _phase6_video_clips.generate_transition_clip(
        transition_id,
        previous_video_path,
        next_video_path,
        prompt,
        out_path,
        context=_phase6_video_clip_context(),
        duration=duration,
        resolution=resolution,
        model=model,
        generate_audio=generate_audio,
        dry_run=dry_run,
    )


def _extend_video_clip(frame_id: str, video_path: Path, prompt: str,
                       duration: int, out_path: Path,
                       dry_run: bool) -> subprocess.CompletedProcess | None:
    return _phase6_video_clips.extend_video_clip(
        frame_id,
        video_path,
        prompt,
        duration,
        out_path,
        context=_phase6_video_clip_context(),
        dry_run=dry_run,
    )


def _generate_frame_extension_image(frame_id: str, source_image_path: Path, prompt: str,
                                    out_path: Path,
                                    reference_images: list[str] | None = None,
                                    dry_run: bool = False) -> subprocess.CompletedProcess | None:
    return _phase6_video_clips.generate_frame_extension_image(
        frame_id,
        source_image_path,
        prompt,
        out_path,
        context=_phase6_video_clip_context(),
        reference_images=reference_images,
        dry_run=dry_run,
    )


def _clean_dialogue_for_tracking(text: str) -> str:
    return _whisper_check.clean_dialogue_for_tracking(text)


def _default_dialogue_ending_phrase(original_dialogue: str) -> str:
    return _whisper_check.default_dialogue_ending_phrase(original_dialogue)


def _dialogue_completion_after_transcript(
    original_dialogue: str,
    transcript: str,
    *,
    ending_phrase: str = "",
) -> dict[str, Any]:
    return _whisper_check.dialogue_completion_after_transcript(
        original_dialogue,
        transcript,
        ending_phrase=ending_phrase,
        threshold=_VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD,
    )


def _remaining_dialogue_after_transcript(original_dialogue: str, transcript: str) -> str:
    return _whisper_check.remaining_dialogue_after_transcript(
        original_dialogue,
        transcript,
        threshold=_VIDEO_DIALOGUE_COMPLETION_GREEN_THRESHOLD,
    )


def _dialogue_transcription_can_track(*, dry_run: bool = False) -> bool:
    return _whisper_check.dialogue_transcription_can_track(
        dry_run=dry_run,
        enabled=_VIDEO_DIALOGUE_TRANSCRIPTION_ENABLED,
        provider=_VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER,
    )


def _build_transcript_dialogue_extension_plan(
    *,
    dialogue_text: str,
    fallback_prompt: str,
    duration: int | None = None,
    segment_seconds: float | None = None,
    primary_clip_seconds: float | None = None,
    max_total_seconds: float | None = None,
) -> dict[str, Any] | None:
    return _phase6_video_extension.build_transcript_dialogue_extension_plan(
        dialogue_text=dialogue_text,
        fallback_prompt=fallback_prompt,
        duration=duration,
        segment_seconds=segment_seconds or _VIDEO_EXTENSION_SEGMENT_SECONDS,
        primary_clip_seconds=primary_clip_seconds,
        max_total_seconds=max_total_seconds,
    )


def _video_duration_seconds(path: Path) -> float | None:
    return _phase6_video_media.video_duration_seconds(path, context=_phase6_video_media_context())


def _phase6_video_media_context() -> _phase6_video_media.VideoMediaContext:
    return _phase6_video_media.VideoMediaContext(
        run_ffmpeg=run_ffmpeg,
        run_ffprobe=run_ffprobe,
    )


def _extract_video_tail(source_path: Path, tail_path: Path,
                        tail_seconds: float = _VIDEO_EXTENSION_TAIL_SECONDS,
                        *, dry_run: bool = False) -> subprocess.CompletedProcess:
    return _phase6_video_media.extract_video_tail(
        source_path,
        tail_path,
        context=_phase6_video_media_context(),
        tail_seconds=tail_seconds,
        dry_run=dry_run,
    )


def _extract_video_head(source_path: Path, head_path: Path,
                        head_seconds: float = 3.0,
                        *, dry_run: bool = False) -> subprocess.CompletedProcess:
    return _phase6_video_media.extract_video_head(
        source_path,
        head_path,
        context=_phase6_video_media_context(),
        head_seconds=head_seconds,
        dry_run=dry_run,
    )


def _extract_video_audio(source_path: Path, audio_path: Path,
                         *, dry_run: bool = False) -> subprocess.CompletedProcess:
    return _phase6_video_media.extract_video_audio(
        source_path,
        audio_path,
        context=_phase6_video_media_context(),
        dry_run=dry_run,
    )


def _file_to_data_uri(file_path: Path) -> str:
    return _phase6_video_media.file_to_data_uri(file_path)


def _phase6_video_stitching_context() -> _phase6_video_stitching.VideoStitchingContext:
    return _phase6_video_stitching.VideoStitchingContext(
        run_ffmpeg=run_ffmpeg,
        extract_video_tail=_extract_video_tail,
        extend_video_clip=_extend_video_clip,
    )


def _phase6_video_transcription_context() -> _phase6_video_transcription.VideoTranscriptionContext:
    return _phase6_video_transcription.VideoTranscriptionContext(
        log_warn=log_warn,
        extract_video_audio=_extract_video_audio,
        file_to_data_uri=_file_to_data_uri,
    )


def _transcript_text_from_model_output(output: Any) -> str:
    return _whisper_check.transcript_text_from_model_output(output)


def _poll_replicate_prediction_sync(prediction_id: str, headers: dict[str, str]) -> dict[str, Any]:
    return _phase6_video_transcription.poll_replicate_prediction_sync(
        prediction_id,
        headers,
        context=_phase6_video_transcription_context(),
    )


def _replicate_model_reference_parts(model: str) -> tuple[str, str]:
    return _phase6_video_transcription.replicate_model_reference_parts(model)


def _replicate_latest_model_version(client: Any, model: str, headers: dict[str, str]) -> str:
    return _phase6_video_transcription.replicate_latest_model_version(client, model, headers)


def _transcribe_audio_with_replicate(frame_id: str, audio_path: Path) -> str:
    return _phase6_video_transcription.transcribe_audio_with_replicate(
        frame_id,
        audio_path,
        context=_phase6_video_transcription_context(),
        model=_VIDEO_DIALOGUE_TRANSCRIPTION_MODEL,
    )


def _transcribe_audio_with_openai(frame_id: str, audio_path: Path) -> str:
    return _phase6_video_transcription.transcribe_audio_with_openai(
        frame_id,
        audio_path,
        context=_phase6_video_transcription_context(),
        model=_VIDEO_DIALOGUE_TRANSCRIPTION_MODEL,
    )


def _transcribe_video_audio(frame_id: str, source_video_path: Path, *,
                            dry_run: bool = False) -> str | None:
    return _phase6_video_transcription.transcribe_video_audio(
        frame_id,
        source_video_path,
        context=_phase6_video_transcription_context(),
        enabled=_VIDEO_DIALOGUE_TRANSCRIPTION_ENABLED,
        provider=_VIDEO_DIALOGUE_TRANSCRIPTION_PROVIDER,
        model=_VIDEO_DIALOGUE_TRANSCRIPTION_MODEL,
        dry_run=dry_run,
    )


def _trim_extension_continuation(extended_tail_path: Path, continuation_path: Path,
                                 tail_seconds: float = _VIDEO_EXTENSION_TAIL_SECONDS,
                                 *, dry_run: bool = False) -> subprocess.CompletedProcess:
    return _phase6_video_stitching.trim_extension_continuation(
        extended_tail_path,
        continuation_path,
        context=_phase6_video_stitching_context(),
        tail_seconds=tail_seconds,
        dry_run=dry_run,
    )


def _concat_video_parts(part_paths: list[Path], out_path: Path,
                        *, dry_run: bool = False) -> subprocess.CompletedProcess:
    return _phase6_video_stitching.concat_video_parts(
        part_paths,
        out_path,
        context=_phase6_video_stitching_context(),
        dry_run=dry_run,
    )


def _extend_video_clip_from_tail(frame_id: str, source_video_path: Path, prompt: str,
                                 duration: int, out_path: Path,
                                 dry_run: bool) -> subprocess.CompletedProcess | None:
    return _phase6_video_extension.extend_clip_from_tail(
        frame_id,
        source_video_path,
        prompt,
        duration,
        out_path,
        context=_phase6_video_stitching_context(),
        tail_seconds=_VIDEO_EXTENSION_TAIL_SECONDS,
        dry_run=dry_run,
    )


def _phase6_dialogue_extension_context() -> _phase6_dialogue_extension.DialogueExtensionContext:
    cfg = _require_active()
    from pipeline.graph.runtime_state import project_relative_path

    return _phase6_dialogue_extension.DialogueExtensionContext(
        project_dir=cfg.project_dir,
        log_ok=log_ok,
        log_warn=log_warn,
        transcribe_video_audio=_transcribe_video_audio,
        dialogue_transcription_can_track=_dialogue_transcription_can_track,
        dialogue_completion_after_transcript=_dialogue_completion_after_transcript,
        extend_video_clip_from_tail=_extend_video_clip_from_tail,
        project_relative_path=project_relative_path,
    )


def _phase_6_video_driver_context(phase_timers: dict[str, Any]) -> Phase6VideoDriverContext:
    cfg = _require_active()
    import asyncio as _aio

    from pipeline.graph.prompt_assembler.refiner import (
        refine_rep_video_prompt,
    )
    from pipeline.graph.prompt_assembler import assemble_video_prompt
    from pipeline.graph.runtime_state import mark_frame_video, project_relative_path, save_graph_projection
    from pipeline.graph.schema import VideoPromptNode
    from pipeline.graph.store import GraphStore

    dialogue_extension_context = _phase6_dialogue_extension_context()

    def load_dirty_pipeline_phases(project_dir: Path) -> list[int]:
        from web.workspace_api import dirty_pipeline_phases

        return dirty_pipeline_phases(project_dir)

    def extend_dialogue_clip_from_remaining_text(
        frame_id: str,
        source_video_path: Path,
        extension_plan: dict[str, Any],
        *,
        fallback_prompt: str,
        original_dialogue_text: str,
        duration: int,
        out_path: Path,
        dry_run: bool,
    ) -> subprocess.CompletedProcess | None:
        return _phase6_video_extension.verify_and_extend_dialogue_clip(
            frame_id,
            source_video_path,
            extension_plan,
            context=dialogue_extension_context,
            fallback_prompt=fallback_prompt,
            original_dialogue_text=original_dialogue_text,
            duration=duration,
            out_path=out_path,
            max_segments_cap=_VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS,
            dry_run=dry_run,
        )

    return Phase6VideoDriverContext(
        project_dir=cfg.project_dir,
        manifest_path=cfg.manifest_path,
        phase_timers=phase_timers,
        pipeline_run_id=cfg.pipeline_run_id,
        phase_env=PHASE_ENV,
        video_gen_concurrency=VIDEO_GEN_CONCURRENCY,
        video_refine_concurrency=VIDEO_REFINE_CONCURRENCY,
        max_segments=_VIDEO_DIALOGUE_EXTENSION_MAX_SEGMENTS,
        extension_segment_seconds=_VIDEO_EXTENSION_SEGMENT_SECONDS,
        cyan=CYAN,
        yellow=YELLOW,
        red=RED,
        timer_factory=Timer,
        graph_store_factory=GraphStore,
        load_rep_manifest_context=_phase6_video_driver.phase6_video_planning.load_rep_manifest_context,
        dirty_pipeline_phases=load_dirty_pipeline_phases,
        build_phase6_frame_worklist=_phase6_video_driver.phase6_frame_worklist.build_phase6_frame_worklist,
        run_phase6_refine_generate_queue=_phase6_video_driver.phase6_video_queue.run_phase6_refine_generate_queue,
        finalize_phase6_video_generation=_phase6_video_driver.phase6_video_finalize.finalize_phase6_video_generation,
        safe_int=_safe_int,
        run_async=_aio.run,
        assemble_video_prompt=assemble_video_prompt,
        validate_video_prompt_node=VideoPromptNode.model_validate,
        first_dialogue_extension_plan=(
            _phase6_video_extension.first_dialogue_extension_plan
        ),
        project_relative_path=project_relative_path,
        frame_image_path=frame_image_path,
        refine_rep_video_prompt=refine_rep_video_prompt,
        build_video_request_projection=build_video_request_projection,
        refine_status_kind=_project_runtime_config.refine_status_kind,
        generate_video_clip=_generate_video_clip,
        generate_transition_clip=_generate_transition_clip,
        generate_frame_extension_image=_generate_frame_extension_image,
        extract_video_tail=_extract_video_tail,
        extract_video_head=_extract_video_head,
        dialogue_transcription_can_track=_dialogue_transcription_can_track,
        build_transcript_dialogue_extension_plan=_build_transcript_dialogue_extension_plan,
        extend_dialogue_clip_from_remaining_text=extend_dialogue_clip_from_remaining_text,
        concat_video_parts=_concat_video_parts,
        progress_eta_suffix=_progress_eta_suffix,
        mark_frame_video=mark_frame_video,
        save_graph_projection=save_graph_projection,
        collect_files_in=_pipeline_reporting.collect_files_in,
        save_phase_report=cfg.save_phase_report_fn,
        run_quality_gate=run_quality_gate,
        list_dir_files=cfg.list_dir_files_fn,
        emit_event=emit_event,
        block_phase=block_phase,
        advance_phase=advance_phase,
        video_clips_dir=video_clips_dir,
        log=log,
        log_header=log_header,
        log_ok=log_ok,
        log_warn=log_warn,
        log_err=log_err,
        live_log=cfg.live_log_fn,
        emit_substage=emit_substage,
        exit_pipeline=sys.exit,
    )


def phase_6_video_generation(dry_run: bool, phase_timers: dict[str, Any]) -> None:
    """Phase 6 -- video generation driver."""
    cfg = _require_active()

    def graph_store_factory(*args, **kwargs):
        from pipeline.graph.store import GraphStore

        return GraphStore(*args, **kwargs)

    driver_context = _phase_6_video_driver_context(phase_timers)
    return run_phase_6_video(
        Phase6VideoContext(
            project_dir=cfg.project_dir,
            manifest_path=cfg.manifest_path,
            phase_timers=phase_timers,
            driver_context=driver_context,
            timer_factory=Timer,
            graph_store_factory=graph_store_factory,
            advance_phase=advance_phase,
            emit_substage=emit_substage,
            log_header=log_header,
            log_warn=log_warn,
        ),
        dry_run=dry_run,
    )


__all__ = [
    "Phase6VideoContext",
    "phase_6_video_generation",
    "run_phase_6_video",
    "setup_phase_6",
]
