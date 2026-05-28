"""Phase 5 final frame generation driver."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

from core.telemetry import PHASE_ENV

from pipeline import phase5_frame_worker as _phase5_frame_worker
from pipeline import reporting as _pipeline_reporting
from pipeline.manifest_runtime import advance_phase, read_manifest
from pipeline.quality_gates import run_quality_gate
from pipeline.runtime.log import (
    YELLOW,
    emit_substage,
    fail,
    log,
    log_err,
    log_header,
    log_ok,
    log_warn,
)
from pipeline.runtime.streaming import _stream_subprocess
from pipeline.runtime.timer import Timer
from media.paths import frame_image_path
from pipeline.frame_continuity import (
    FRAME_CONTINUITY_LOOKBACK,
    apply_frame_continuity_ladder as _apply_frame_continuity_ladder,
    existing_frame_image_reuse_reason as _existing_frame_image_reuse_reason,
    prior_frame_ladder_references as _prior_frame_ladder_references,
)


@dataclass(frozen=True)
class Phase5FramesContext:
    project_dir: Path
    skills_dir: Path
    phase_timers: dict[str, Any]
    frame_continuity_lookback: int
    timer_factory: Callable[[], Any]
    read_manifest: Callable[[], dict[str, Any]]
    generate_final_frames: Callable[[bool], tuple[int, int, int]]
    stream_subprocess: Callable[..., Any]
    run_project_report: Callable[[Path], None]
    list_dir_files: Callable[[Path], None]
    collect_files_in: Callable[[Path], list[Path]]
    save_phase_report: Callable[[int, Any, str, Any, list[Path]], None]
    run_quality_gate: Callable[[int, Path], bool]
    advance_phase: Callable[[int, int, bool], Any]
    fail: Callable[[str], NoReturn]
    emit_substage: Callable[..., None]
    log: Callable[..., None]
    log_header: Callable[[str], None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    log_err: Callable[[str], None]


def _phase_5_world_lock_check(context: Phase5FramesContext) -> None:
    manifest = context.read_manifest()
    world_grounding = manifest.get("worldGrounding") or {}
    world_era = (world_grounding.get("era") or "").strip()
    force_skip = os.getenv("MORPHEUSWIRE_PHASE5_SKIP_WORLD_LOCK_CHECK", "0").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    if not world_era and not force_skip:
        context.log_warn(
            "Phase 5 world-lock check soft-skipped because manifest.worldGrounding.era "
            "is missing; proceeding with Stage 1 entity fields."
        )
    if world_era:
        context.log_ok(f"Phase 5 world-lock check passed -- era: {world_era}")


def run_phase_5_frames(context: Phase5FramesContext, *, dry_run: bool = False) -> None:
    """Run Phase 5 final frame generation and post-generation reporting."""
    context.log_header("PHASE 5 -- Final Frame Generation")
    context.emit_substage(phase=5, stage="5", label="Composing frames")
    timer = context.timer_factory()
    context.phase_timers["phase_5"] = timer
    base = context.project_dir

    if not dry_run:
        _phase_5_world_lock_check(context)

    context.log(
        "Generating final frames from FramePromptNode packets in strict sequence "
        f"with up to {context.frame_continuity_lookback} prior-frame continuity inputs..."
    )
    generated, skipped, failed = context.generate_final_frames(dry_run)
    context.log_ok(f"Final frame generation done: {generated} generated, {skipped} skipped, {failed} failed")

    if not dry_run:
        context.log("Refreshing prompt audit logs from graph-backed composed frames...")
        phase5_assemble = context.stream_subprocess(
            [
                sys.executable,
                str(context.skills_dir / "graph_assemble_prompts"),
                "--project-dir",
                str(context.project_dir),
            ],
            cwd=context.project_dir,
            label="graph_assemble_prompts_phase4",
        )
        if phase5_assemble.returncode == 0:
            context.run_project_report(context.project_dir)
        context.log_ok("Prompt audit logs refreshed with final composed frames")

        context.log("Files created by Phase 5:")
        context.list_dir_files(base / "frames" / "composed")
        created_files = context.collect_files_in(base / "frames" / "composed")
        context.save_phase_report(5, timer, "phase_5_sequential_generation", None, created_files)

        if not context.run_quality_gate(5, base):
            context.log_warn("Phase 5 quality gate has warnings -- proceeding")

    if failed > 0:
        raise RuntimeError(
            f"Phase 5 final frame generation failed for {failed} frame(s); "
            "not advancing to video generation with missing composed frames."
        )

    context.advance_phase(5, 6, dry_run)
    context.log_ok(f"Phase 5 complete in {timer.elapsed_str()}")


@dataclass
class _Phase5ActiveConfig:
    project_dir: Path
    skills_dir: Path
    pipeline_run_id: str
    save_phase_report_fn: Callable[..., None]
    run_project_report_fn: Callable[[Path], None]
    list_dir_files_fn: Callable[[Path], None]


_active: _Phase5ActiveConfig | None = None


def setup_phase_5(
    *,
    project_dir: Path,
    skills_dir: Path,
    pipeline_run_id: str,
    save_phase_report_fn: Callable[..., None],
    run_project_report_fn: Callable[[Path], None],
    list_dir_files_fn: Callable[[Path], None],
) -> None:
    """Bind the active project state + legacy closures (save_phase_report,
    run_project_report, list_dir_files) that still live on legacy_runner.
    """
    global _active
    _active = _Phase5ActiveConfig(
        project_dir=project_dir,
        skills_dir=skills_dir,
        pipeline_run_id=pipeline_run_id,
        save_phase_report_fn=save_phase_report_fn,
        run_project_report_fn=run_project_report_fn,
        list_dir_files_fn=list_dir_files_fn,
    )


def _require_active() -> _Phase5ActiveConfig:
    if _active is None:
        raise RuntimeError(
            "phase_5_frames is not initialized — call setup_phase_5(...) "
            "before phase_5_frame_generation."
        )
    return _active


def _run_final_frame_worker(
    frame_id: str,
    prompt_data: dict,
    out_rel: str,
) -> dict:
    """Wire persistence into FinalFrameWorkerContext + run the worker."""
    cfg = _require_active()
    try:
        from persistence import get_persistence_client
        _frame_compose_persistence = get_persistence_client()
    except Exception:  # noqa: BLE001
        _frame_compose_persistence = None

    return _phase5_frame_worker.run_final_frame_worker(
        frame_id,
        prompt_data,
        out_rel,
        _phase5_frame_worker.FinalFrameWorkerContext(
            project_dir=cfg.project_dir,
            skills_dir=cfg.skills_dir,
            env={**os.environ, "PROJECT_DIR": str(cfg.project_dir), "SKILLS_DIR": str(cfg.skills_dir)},
            stream_subprocess=_stream_subprocess,
            persistence=_frame_compose_persistence,
        ),
    )


def _generate_final_frames(dry_run: bool) -> tuple[int, int, int]:
    """Generate final frames from FramePromptNode/FrameNode prompt packets."""
    cfg = _require_active()
    from pipeline.graph.prompt_assembler import assemble_image_prompt, frame_prompt_node_to_handler_prompt
    from pipeline.graph.runtime_state import mark_frame_composed, project_relative_path, save_graph_projection
    from pipeline.graph.store import GraphStore

    store = GraphStore(str(cfg.project_dir))
    graph = store.load()

    composed_dir = cfg.project_dir / "frames" / "composed"
    composed_dir.mkdir(parents=True, exist_ok=True)

    generated = 0
    skipped = 0
    failed = 0
    total = len(graph.frame_order)
    graph_dirty = False
    legacy_image_prompt_warned = False

    def _handle_worker_completion(job_idx: int, job_frame_id: str, worker_result: dict | None, exc: Exception | None) -> None:
        nonlocal failed, generated, graph_dirty
        if exc is not None:
            failed += 1
            log_err(f"  [{job_idx}/{total}] {job_frame_id}: final frame generation crashed: {exc}")
            return

        assert worker_result is not None
        worker_out_path = worker_result["out_path"]
        if worker_result["returncode"] == 0 and worker_out_path.exists() and worker_out_path.stat().st_size > 1000:
            normalized_refs = [
                project_relative_path(cfg.project_dir, ref)
                for ref in worker_result["reference_images"]
                if ref
            ]
            mark_frame_composed(
                graph,
                job_frame_id,
                worker_result["out_rel"],
                refs_used=normalized_refs,
                run_id=cfg.pipeline_run_id,
                actor="frame_generation",
                phase=os.environ.get(PHASE_ENV, ""),
            )
            generated += 1
            graph_dirty = True
            return

        failed += 1
        rc = worker_result.get("returncode")
        err_blob = str(worker_result.get("stderr") or "").strip()
        out_blob = str(worker_result.get("stdout") or "").strip()
        detail = err_blob or out_blob
        if detail:
            tail = "\n".join(detail.splitlines()[-6:])[-800:]
            log_err(
                f"  [{job_idx}/{total}] {job_frame_id}: final frame generation failed "
                f"(exit={rc})\n{tail}"
            )
        else:
            log_err(
                f"  [{job_idx}/{total}] {job_frame_id}: final frame generation failed "
                f"(exit={rc}, no stderr/stdout)"
            )

    for i, frame_id in enumerate(graph.frame_order, 1):
        out_rel = frame_image_path(frame_id)
        out_path = cfg.project_dir / out_rel

        reuse_reason = _existing_frame_image_reuse_reason(graph, frame_id, out_rel, out_path)
        if reuse_reason:
            mark_frame_composed(
                graph,
                frame_id,
                out_rel,
                run_id=cfg.pipeline_run_id,
                actor="frame_generation",
                phase=os.environ.get(PHASE_ENV, ""),
            )
            skipped += 1
            log(
                f"  [{i}/{total}] {frame_id}: composed frame exists "
                f"({out_path.stat().st_size:,}B, {reuse_reason}) — skipping"
            )
            graph_dirty = True
            continue
        if out_path.exists() and out_path.stat().st_size > 1000:
            log_warn(
                f"  [{i}/{total}] {frame_id}: existing composed frame is stale for current graph state; regenerating"
            )

        try:
            prompt_data = frame_prompt_node_to_handler_prompt(graph, frame_id, project_dir=cfg.project_dir)
        except KeyError:
            if not legacy_image_prompt_warned:
                log_warn(
                    "Phase 5 is falling back to legacy frame-packet image prompt assembly "
                    "because at least one FramePromptNode is missing. Fresh graphs should "
                    "feed FramePromptNode directly to the frame handler."
                )
                legacy_image_prompt_warned = True
            prompt_data = assemble_image_prompt(graph, frame_id, project_dir=cfg.project_dir)
        if dry_run:
            log(
                f"  [{i}/{total}] [DRY-RUN] Would generate {frame_id} "
                f"with {len(list(prompt_data.get('reference_images') or []))} ref(s)",
                YELLOW,
            )
            generated += 1
            continue

        prior_refs = _prior_frame_ladder_references(
            graph,
            frame_id,
            project_dir=cfg.project_dir,
            lookback=FRAME_CONTINUITY_LOOKBACK,
            frame_image_path_fn=frame_image_path,
        )
        if prior_refs:
            prompt_data = _apply_frame_continuity_ladder(prompt_data, prior_frames=prior_refs)
            log(
                f"  [{i}/{total}] {frame_id}: continuity ladder includes "
                f"{len(prior_refs)} prior frame(s): {', '.join(fid for fid, _rel in prior_refs)}"
            )

        log(
            f"  [{i}/{total}] {frame_id}: generating final frame "
            f"with {len(list(prompt_data.get('reference_images') or []))} refs"
        )

        before_failed = failed
        try:
            worker_result = _run_final_frame_worker(frame_id, prompt_data, out_rel)
            _handle_worker_completion(i, frame_id, worker_result, None)
        except Exception as exc:  # noqa: bare-except-ok
            _handle_worker_completion(i, frame_id, None, exc)

        if graph_dirty:
            save_graph_projection(graph, cfg.project_dir, store=store)
            graph_dirty = False

        if failed > before_failed:
            log_err(
                f"  [{i}/{total}] {frame_id}: stopping Phase 5 sequence after failure; "
                "downstream frames require the previous composed frame as continuity input"
            )
            break

    if graph_dirty and not dry_run:
        save_graph_projection(graph, cfg.project_dir, store=store)

    return generated, skipped, failed


def phase_5_frame_generation(dry_run: bool, phase_timers: dict[str, Any]) -> None:
    """Phase 5 -- final frame generation driver."""
    cfg = _require_active()
    return run_phase_5_frames(
        Phase5FramesContext(
            project_dir=cfg.project_dir,
            skills_dir=cfg.skills_dir,
            phase_timers=phase_timers,
            frame_continuity_lookback=FRAME_CONTINUITY_LOOKBACK,
            timer_factory=Timer,
            read_manifest=read_manifest,
            generate_final_frames=_generate_final_frames,
            stream_subprocess=_stream_subprocess,
            run_project_report=cfg.run_project_report_fn,
            list_dir_files=cfg.list_dir_files_fn,
            collect_files_in=_pipeline_reporting.collect_files_in,
            save_phase_report=cfg.save_phase_report_fn,
            run_quality_gate=run_quality_gate,
            advance_phase=advance_phase,
            fail=fail,
            emit_substage=emit_substage,
            log=log,
            log_header=log_header,
            log_ok=log_ok,
            log_warn=log_warn,
            log_err=log_err,
        ),
        dry_run=dry_run,
    )


__all__ = [
    "Phase5FramesContext",
    "phase_5_frame_generation",
    "run_phase_5_frames",
    "setup_phase_5",
]
