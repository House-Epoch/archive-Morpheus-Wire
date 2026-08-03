"""Phase 5 final frame generation driver."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

from core.feature_flags import is_feature_enabled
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
    same_view_prior_reference,
    FRAME_CONTINUITY_LOOKBACK,
    frame_primary_location_id,
    apply_frame_continuity_ladder,
    existing_frame_image_reuse_reason as _existing_frame_image_reuse_reason,
    location_reference_path,
    prior_frame_ladder_references,
)
from pipeline.frame_director import direct_frame_sync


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
    context.emit_substage(phase=5, stage="5", label="Rendering authored frame images")
    timer = context.timer_factory()
    context.phase_timers["phase_5"] = timer
    base = context.project_dir

    if not dry_run:
        _phase_5_world_lock_check(context)
        # Batch every missing native camera plate before generation. Explicit
        # bypass/degraded mode is the only path where the requirement is relaxed.
        try:
            from pipeline.spatial.runtime_defaults import (
                ensure_frame_cam_previs,
                ensure_pipeline_visual_standards,
                require_frame_spatial_reference,
            )

            require_spatial_reference = require_frame_spatial_reference()
            standards = ensure_pipeline_visual_standards()
            context.log(
                "Phase 5 visual standards: "
                f"grid={standards.get('MORPHEUSWIRE_LOCATION_GRID_MODE')} "
                f"previs={standards.get('MORPHEUSWIRE_LOCATION_PREVIS')} "
                f"density={standards.get('MORPHEUSWIRE_LOCATION_PROMPT_DENSITY')} "
                f"spatial={standards.get('MORPHEUSWIRE_SPATIAL_BACKEND')} "
                f"preferred={standards.get('MORPHEUSWIRE_PREFERRED_SPATIAL')} "
                f"require_spatial={int(require_spatial_reference)}"
            )
            cam_summary = ensure_frame_cam_previs(context.project_dir, save_graph=True)
            written = int(cam_summary.get("written") or 0)
            missing_before = int(cam_summary.get("missing_before") or 0)
            skipped_reason = str(cam_summary.get("skipped_reason") or "").strip()
            if skipped_reason:
                context.log_ok(
                    f"Frame cam previs skipped ({skipped_reason}) — "
                    "Group A spatial not active"
                )
            elif cam_summary.get("skipped_all_present"):
                context.log_ok(
                    "Frame cam previs already present for all frames "
                    f"({cam_summary.get('requested', '?')} plates)"
                )
            elif written:
                context.log_ok(
                    f"Frame cam previs ready: wrote/refreshed {written} plate(s) "
                    f"(missing before={missing_before})"
                )
            elif cam_summary.get("ok"):
                context.log_ok("Frame cam previs complete")
            else:
                detail = f"Frame cam previs incomplete: {cam_summary.get('errors') or cam_summary}"
                if require_spatial_reference:
                    raise RuntimeError(detail)
                context.log_warn(detail)
        except Exception as exc:  # noqa: BLE001
            # Re-evaluate in case standards import failed before assignment.
            try:
                from pipeline.spatial.runtime_defaults import (
                    require_frame_spatial_reference as _require_spatial,
                )

                if _require_spatial():
                    raise
            except RuntimeError:
                raise
            except Exception:  # noqa: BLE001
                pass
            context.log_warn(f"Frame cam previs pre-pass skipped: {exc}")

    context.log(
        "Generating final frames from FramePromptNode packets in strict sequence "
        "(cam POV previs first, then location/cast/prop; prior frame last when enabled)..."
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


def _frame_qc_expected_summary(graph: Any, frame_id: str) -> str:
    """Build the priority-0 expectation text fed to the QC evaluator.

    Names what the frame must contain (cast + outfit/state, location, held
    pose, shot) so the vision evaluator can judge wrong_cast / wrong_location
    / wrong_outfit / broken_physics against the attached canonical references.
    """
    frame = graph.frames.get(frame_id)
    if frame is None:
        return ""
    parts: list[str] = []
    cast_lines: list[str] = []
    off_screen_ids: list[str] = []
    for cv in getattr(frame, "cast_visible", []) or []:
        cid = str(getattr(cv, "cast_id", "") or "").strip()
        if not cid:
            continue
        # Coverage-aware: cast staged off_screen (solos, OTS, inserts) are
        # intentionally NOT in this shot — listing them as required made the
        # QC "correct" legitimate selective coverage back into group shots.
        position = str(getattr(cv, "position", "") or getattr(cv, "screen_position", "") or "").strip()
        if position.lower() == "off_screen":
            off_screen_ids.append(cid)
            continue
        state = str(getattr(cv, "state", "") or "").strip()
        label = cid
        if state:
            label += f" in outfit/state '{state}'"
        # Expected blocking: where the cast sits in frame + their posture, so the
        # QC can catch wrong screen position and wrong posture (standing vs
        # sitting/kneeling) — not just identity/outfit. These come from the
        # directional-engine blocking when room-intent drives the frame, else the
        # authored screen-space.
        posture = str(getattr(cv, "posture", "") or getattr(cv, "action", "") or "").strip()
        if position:
            label += f", positioned at {position}"
        if posture:
            label += f", posture: {posture}"
        cast_lines.append(label)
    if not cast_lines and not off_screen_ids:
        cast_lines = [str(c) for c in (getattr(frame, "cast_ids", []) or [])]
    if cast_lines:
        parts.append(
            "Cast that must be present and match their cast references: "
            + "; ".join(cast_lines)
            + "."
        )
    else:
        parts.append("No specific named cast are required in this frame.")
    if off_screen_ids:
        parts.append(
            "Intentionally OUT of this shot (selective coverage — their absence is "
            "CORRECT, do NOT flag it or re-add them): " + ", ".join(off_screen_ids) + "."
        )

    # Scene plan / story context FIRST, so the QC judges the frame against what
    # the beat is meant to depict — not only against the canonical location
    # image. Without this the QC "corrects" story-correct frames (it forced
    # Mei's balcony-overlooking-the-flower-shop beats into the stage interior
    # because the exterior view didn't match the interior reference).
    beat = str(getattr(frame, "narrative_beat", "") or getattr(frame, "source_text", "") or "").strip()
    if beat:
        parts.append(f"Story beat this frame depicts (the authoritative intent): {beat[:600]}")

    location_id = str(getattr(frame, "location_id", "") or "").strip()
    if location_id:
        parts.append(
            f"Setting: the cast physically occupy '{location_id}'; match that "
            "room's materials, architecture, and lighting to its reference image. "
            "IMPORTANT — judge the location by the space the cast OCCUPY, not by "
            "the background alone: if the story beat above has them at a window, "
            "balcony, doorway, threshold, or looking outward, then an exterior or "
            "adjacent-space view behind them is CORRECT and must NOT be flagged as "
            "wrong_location. Only flag wrong_location when the cast are clearly in "
            "a different room than the beat calls for."
        )
    held = str(getattr(frame, "frame_state", "") or "").strip()
    if held:
        parts.append(f"Held pose / staging (physics): {held}")
    shot = str(getattr(frame, "shot_description", "") or "").strip()
    if shot:
        parts.append(f"Shot intent: {shot}")
    return "\n".join(parts)


def _qc_frame_scene_id(graph: Any, frame_id: str) -> str:
    """Scene key for the QC continuity walk (scene_id, falling back to beat)."""
    frame = getattr(graph, "frames", {}).get(frame_id)
    if frame is None:
        return ""
    return str(getattr(frame, "scene_id", "") or getattr(frame, "beat_id", "") or "").strip()


def _frame_qc_continuity(graph: Any, frame_id: str, project_dir: Path, lookback: int = 3) -> tuple[str, list[tuple[str, str]]]:
    """Up-to-`lookback` PRECEDING frames as a CONTINUITY channel for the QC.

    Returns (continuity_text, continuity_refs): the prior frames' node context
    (beat, location, camera_facing, cast) as text, plus their composed-frame
    images labelled ``continuity:`` so the QC keeps wardrobe/time/lighting/camera
    flow consistent when judging + correcting — WITHOUT treating prior frames as
    the location/identity ground truth (the canonical cast/location/prop refs
    remain that). Fail-safe: returns ("", []) on any gap.
    """
    frame = getattr(graph, "frames", {}).get(frame_id) if graph is not None else None
    if frame is None:
        return "", []
    seq = int(getattr(frame, "sequence_index", 0) or 0)
    prior = [f for f in (getattr(graph, "frames", {}) or {}).values()
             if int(getattr(f, "sequence_index", 0) or 0) < seq]
    prior.sort(key=lambda f: int(getattr(f, "sequence_index", 0) or 0))
    # Scene-scope the continuity channel: walk backwards and stop at a scene
    # boundary so a scene's OPENING frame is never judged (or corrected)
    # against the previous scene's world — a new scene legitimately changes
    # location, light, and fixed set dressing (mirrors the same_scene_only
    # walk in prior_frame_ladder_references).
    current_scene = _qc_frame_scene_id(graph, frame_id)
    scoped: list[Any] = []
    for pf in reversed(prior):
        if _qc_frame_scene_id(graph, str(getattr(pf, "frame_id", "") or "")) != current_scene:
            break
        scoped.append(pf)
        if len(scoped) >= max(1, lookback):
            break
    prior = list(reversed(scoped))
    if not prior:
        return "", []
    composed = Path(project_dir) / "frames" / "composed"
    lines: list[str] = []
    refs: list[tuple[str, str]] = []
    for pf in prior:
        pfid = str(getattr(pf, "frame_id", "") or "")
        beat = str(getattr(pf, "narrative_beat", "") or getattr(pf, "source_text", "") or "").strip()
        loc = str(getattr(pf, "location_id", "") or "")
        cf = str(getattr(pf, "camera_facing", "") or "")
        cast = ", ".join(
            str(getattr(cv, "cast_id", "") or "")
            for cv in (getattr(pf, "cast_visible", []) or [])
            if str(getattr(cv, "cast_id", "") or "")
        )
        lines.append(f"- {pfid}: location {loc}, camera_facing {cf}, cast [{cast}] — {beat[:140]}")
        img = composed / f"{pfid}_gen.png"
        try:
            if img.exists() and img.stat().st_size > 1000:
                refs.append((f"continuity: preceding frame {pfid}", str(img)))
        except OSError:
            pass
    text = (
        "PRECEDING FRAMES (continuity context — keep wardrobe state, time-of-day, "
        "lighting, and camera/staging flow consistent with these; they are NOT the "
        "location/identity ground truth, and a deliberate new camera angle or moving "
        "to the next authored setting is correct):\n" + "\n".join(lines)
    )
    return text, refs


def _frame_qc_references(worker_result: dict) -> list[tuple[str, str]]:
    """Label the canonical cast/location/prop references for the QC pass."""
    from pipeline.frame_qc import select_corrective_references

    refs: list[tuple[str, str]] = []
    for path in select_corrective_references(list(worker_result.get("reference_images") or [])):
        norm = str(path).replace("\\", "/").lower()
        stem = Path(path).stem
        if "/cast/" in norm or norm.startswith("cast/") or "cast" in stem.lower():
            category = "cast"
        elif "/locations/" in norm or norm.startswith("locations/"):
            category = "location"
        elif "/props/" in norm or norm.startswith("props/"):
            category = "prop"
        else:
            category = "reference"
        refs.append((f"{category}: {stem}", str(path)))
    return refs




def _write_frame_prompt_audit(
    cfg: Any,
    frame_id: str,
    prompt_data: dict,
    *,
    direction: Any = None,
    location_changed: bool = False,
    camera_text: str = "",
    prior_frames: list | None = None,
) -> None:
    """Persist the EXACT composed prompt + reference send order + director
    output for one frame to ``frames/prompts/<frame_id>_prompt.json``.

    This is the generation-side audit trail: after a run, every frame's full
    prompt (prefix + packet + ladder + EDIT/KEEP), its reference list in send
    order, and what the director contributed (or that it fell back) can be
    inspected — locally and in Supabase storage via the normal project sync.
    Best-effort: auditing must never affect generation.
    """
    try:
        import json as _json
        from datetime import datetime, timezone

        audit = {
            "frame_id": frame_id,
            "written_at": datetime.now(timezone.utc).isoformat(),
            "prompt": str(prompt_data.get("prompt") or ""),
            "prompt_chars": len(str(prompt_data.get("prompt") or "")),
            "reference_images": [str(r) for r in prompt_data.get("reference_images") or []],
            "continuity_ladder_references": list(
                prompt_data.get("continuity_ladder_references") or []
            ),
            "location_changed": bool(location_changed),
            "camera_text": str(camera_text or ""),
            "director": (
                direction.model_dump() if direction is not None else None
            ),
            "director_used": direction is not None,
            "prior_frames": [list(pf) for pf in prior_frames or []],
        }
        path = cfg.project_dir / "frames" / "prompts" / f"{frame_id}_prompt.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001 - audit is observability, never fatal
        pass


def _write_frame_qc_audit(
    cfg: Any,
    frame_id: str,
    *,
    expected_summary: str,
    references: list[tuple[str, str]],
    report: Any,
) -> None:
    """Persist the QC-side audit to ``frames/qc/<frame_id>_audit.json``.

    Records the references the evaluator/corrective edit ACTUALLY had (label,
    path, exists, bytes) next to the expectation text and the report — the
    missing piece that hid the zero-reference corrective edit. Best-effort.
    """
    try:
        import json as _json
        from datetime import datetime, timezone

        ref_rows = []
        for label, path in references or []:
            rp = Path(path)
            exists = rp.exists()
            ref_rows.append(
                {
                    "label": str(label),
                    "path": str(path),
                    "exists": exists,
                    "bytes": rp.stat().st_size if exists else 0,
                }
            )
        audit = {
            "frame_id": frame_id,
            "written_at": datetime.now(timezone.utc).isoformat(),
            "expected_summary": expected_summary,
            "references": ref_rows,
            "references_attached": sum(1 for r in ref_rows if r["exists"]),
            "report": _json.loads(report.model_dump_json()) if report is not None else None,
        }
        qc_dir = cfg.project_dir / "frames" / "qc"
        qc_dir.mkdir(parents=True, exist_ok=True)
        (qc_dir / f"{frame_id}_audit.json").write_text(
            _json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:  # noqa: BLE001 - audit is observability, never fatal
        pass


def _emit_frame_qc_status(cfg: Any, frame_id: str, status: str, *, kinds: str = "") -> None:
    """Publish per-frame QC state to screenwire_pipeline_events.

    The studio polls /api/projects/:id/events?event=frame_qc_status to drive
    the per-frame QC spinner. Sync wrapper around the async persistence client
    (Phase 5 runs in a plain thread, so asyncio.run is safe here); best-effort
    — UI feedback must never affect the pipeline.
    """
    try:
        import asyncio as _asyncio

        from core.telemetry import emit_event
        from persistence import get_pipeline_events_persistence

        emit_event(
            cfg.project_dir,
            event="frame_qc_status",
            frame_id=frame_id,
            details={"status": status, **({"kinds": kinds} if kinds else {})},
        )

        persistence = get_pipeline_events_persistence()
        if persistence is None:
            return

        async def _send() -> None:
            await persistence.append_pipeline_event(
                project_id=cfg.project_dir.name,
                event="frame_qc_status",
                level="info",
                phase=os.environ.get(PHASE_ENV, ""),
                stage="frame_qc",
                item_id=frame_id,
                message=status,
                details={"frame_id": frame_id, "status": status, **({"kinds": kinds} if kinds else {})},
            )
            flush = getattr(persistence, "_flush_event_buffer", None)
            if flush is not None:
                await flush()

        _asyncio.run(_send())
    except Exception:  # noqa: BLE001 - spinner feedback is best-effort
        pass


def _run_inline_frame_qc(
    graph: Any,
    frame_id: str,
    worker_result: dict,
    cfg: "_Phase5ActiveConfig",
) -> bool:
    """Catch a freshly composed frame, QC it, and apply up to one edit.

    Records a FrameQCReport on the frame node and writes a forensic
    `frames/qc/<frame_id>.json`. Returns True when a report was produced (so
    the caller persists the graph). Never raises into the Phase 5 loop.
    """
    from contextlib import suppress

    from pipeline import frame_qc as _frame_qc

    out_path = Path(worker_result["out_path"])
    if not out_path.exists() or out_path.stat().st_size <= 1000:
        return False

    references = _frame_qc_references(worker_result)
    expected = _frame_qc_expected_summary(graph, frame_id)
    # Continuity channel: the last <=3 frames + their node context, so a
    # correction stays consistent with the established flow (and the QC sees what
    # the frame should look like in sequence, not just in isolation).
    cont_text, cont_refs = _frame_qc_continuity(graph, frame_id, cfg.project_dir)
    if cont_text:
        expected = f"{expected}\n\n{cont_text}"
    if cont_refs:
        references = references + cont_refs
    sidecar_url = (
        os.environ.get("SW_SERVER_URL")
        or os.environ.get("MORPHEUSWIRE_SIDECAR_URL")
        or "http://localhost:8000"
    )
    context = _frame_qc.FrameQCContext(
        project_dir=cfg.project_dir,
        sidecar_url=sidecar_url,
        run_id=cfg.pipeline_run_id,
        phase=os.environ.get(PHASE_ENV, ""),
    )
    _emit_frame_qc_status(cfg, frame_id, "running")
    try:
        report = _frame_qc.run_frame_qc_sync(
            frame_id=frame_id,
            composed_path=out_path,
            expected_summary=expected,
            references=references,
            context=context,
        )
    except Exception:
        # run_frame_qc_sync is designed never to raise, but the UI must never
        # be left on 'running' — emit a terminal state before propagating to
        # the caller's QC-never-breaks-Phase-5 guard.
        _emit_frame_qc_status(cfg, frame_id, "skipped", kinds="qc_error")
        raise

    frame = graph.frames.get(frame_id)
    if frame is not None:
        frame.frame_qc = report

    _emit_frame_qc_status(
        cfg,
        frame_id,
        str(getattr(report, "status", "") or "skipped"),
        kinds=", ".join(issue.kind for issue in getattr(report, "issues", []) or []),
    )

    with suppress(OSError):
        qc_dir = cfg.project_dir / "frames" / "qc"
        qc_dir.mkdir(parents=True, exist_ok=True)
        (qc_dir / f"{frame_id}.json").write_text(
            report.model_dump_json(indent=2), encoding="utf-8"
        )
    _write_frame_qc_audit(
        cfg,
        frame_id,
        expected_summary=expected,
        references=references,
        report=report,
    )

    if report.status == "pass":
        log_ok(f"  {frame_id}: frame QC passed (no priority-0 issues)")
    elif report.status == "corrected":
        kinds = ", ".join(issue.kind for issue in report.issues)
        log_warn(f"  {frame_id}: frame QC corrected priority-0 issue(s) [{kinds}] via one edit pass")
    elif report.status == "flagged":
        kinds = ", ".join(issue.kind for issue in report.issues)
        log_warn(
            f"  {frame_id}: frame QC flagged for user (uncorrected) [{kinds}]: {report.detail}"
        )
    else:  # skipped
        log(f"  {frame_id}: frame QC skipped ({report.detail})")
    return True


def _generate_final_frames(dry_run: bool) -> tuple[int, int, int]:
    """Generate final frames from FramePromptNode/FrameNode prompt packets."""
    cfg = _require_active()
    # Phase 5 is grid-first: each beat makes one native-previs-conditioned 4K
    # request, then the deterministic cutter delivers its authored camera
    # frames and alternate coverage. The per-frame runner is retained below as
    # an explicit emergency escape hatch for legacy incidents only.
    if os.getenv("MORPHEUSWIRE_FRAME_GRID_MODE", "2x4").strip().lower() not in {"off", "0", "false", "legacy"}:
        return _generate_final_frame_grids(dry_run)
    from pipeline.graph.prompt_assembler import assemble_image_prompt, frame_prompt_node_to_handler_prompt
    from pipeline.graph.runtime_state import mark_frame_composed, project_relative_path, save_graph_projection
    from pipeline.graph.store import GraphStore
    from pipeline.spatial.runtime_defaults import ensure_pipeline_visual_standards

    ensure_pipeline_visual_standards()

    store = GraphStore(str(cfg.project_dir))
    graph = store.load()

    composed_dir = cfg.project_dir / "frames" / "composed"
    composed_dir.mkdir(parents=True, exist_ok=True)
    (cfg.project_dir / "frames" / "grounding").mkdir(parents=True, exist_ok=True)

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

        # continuity anchor: the immediately prior composed frame (scene-scoped)
        # is APPENDED as the LAST reference image — the reference pack ships the
        # LOCATION reference first and the stamped "(prior frame)" copy last, so
        # the canonical cast/location refs own identity and positioning while
        # the prior frame softly anchors background/lighting/time-of-day
        # (on top of the data-level forward-fill in pipeline/graph/runtime_state.py).
        # Gate: MORPHEUSWIRE_PRIOR_FRAME_REF=0 detaches the image (text-only ladder).
        direction = None
        location_changed = False
        camera_text = ""
        # FRAME EDIT MODE: no prior-frame continuity — the grounding/previs image
        # is the sole composition input; each frame is an independent img2img edit
        # (no view anchor, no continuity ladder, no prior-frame director).
        prior_image_enabled = os.getenv(
            "MORPHEUSWIRE_PRIOR_FRAME_REF", "0"
        ).strip().lower() not in ("0", "false", "no", "off")
        if (
            os.getenv("MORPHEUSWIRE_FRAME_EDIT_MODE", "").strip().lower()
            in ("1", "true", "yes")
            or not prior_image_enabled
        ):
            prior_frames = []
        else:
            prior_frames = prior_frame_ladder_references(
                graph,
                frame_id,
                project_dir=cfg.project_dir,
                lookback=1,
                same_scene_only=True,
            )
        if prior_frames:
            # EDIT suffix inputs: a location-reference image change vs the
            # prior composed frame triggers the mechanical background-edit
            # line (the prior-frame anchor otherwise keeps the old set), and
            # the frame's shot description rides the camera-edit line.
            prior_node = graph.frames.get(prior_frames[0][0])
            prior_location = location_reference_path(
                list(getattr(prior_node, "refs_used", None) or [])
            )
            current_location = location_reference_path(
                list(prompt_data.get("reference_images") or [])
            )
            location_changed = bool(
                prior_location and current_location and prior_location != current_location
            )
            if not location_changed and current_location and not prior_location:
                # Older graphs (pre refs_used) can't be compared at the image
                # level — fall back to the coarser location-id signal so a real
                # scene move still triggers the background EDIT line.
                prior_loc_id = frame_primary_location_id(graph, prior_frames[0][0])
                current_loc_id = frame_primary_location_id(graph, frame_id)
                location_changed = bool(
                    prior_loc_id and current_loc_id and prior_loc_id != current_loc_id
                )
            # Prefer the compact authored camera phrase over the flattened
            # shot_description blob — a diluted camera EDIT line was the one
            # mechanism meant to force a distinct setup per frame.
            _frame_node = graph.frames.get(frame_id)
            camera_text = (
                str(getattr(_frame_node, "camera_setup", "") or "").strip()
                or str(getattr(_frame_node, "shot_description", "") or "").strip()
            )
            # Adaptive direction: ground the EDIT lines in the ACTUAL prior
            # composed image (visual ground truth), not just the stage-2 plan.
            # Best-effort — on any failure the mechanical EDIT lines ship alone.
            change_lines: list[str] = []
            keep_lines: list[str] = []
            if is_feature_enabled("frame_director", default=True):
                prior_image = cfg.project_dir / prior_frames[0][1]
                location_ref_abs = (
                    cfg.project_dir / current_location if current_location else None
                )
                try:
                    direction = direct_frame_sync(
                        prior_image=prior_image,
                        expected_summary=_frame_qc_expected_summary(graph, frame_id),
                        location_changed=location_changed,
                        location_ref=location_ref_abs,
                    )
                except Exception as exc:  # noqa: BLE001 - director is best-effort
                    log_warn(
                        f"  [{i}/{total}] {frame_id}: frame_director fallback after error: {exc}"
                    )
                    direction = None
                if direction is not None:
                    if direction.camera.strip():
                        camera_text = direction.camera.strip()
                    change_lines = list(direction.changes)
                    keep_lines = list(direction.keep)
                    log(
                        f"  [{i}/{total}] {frame_id}: director grounded "
                        f"{len(change_lines)} change line(s) in {prior_frames[0][0]}"
                    )
            # Same-view anchor: attach the last composed frame of THIS exact
            # directional view (the only frames whose backgrounds must match);
            # the director/EDIT text stays grounded on the immediate prior.
            try:
                view_anchor = same_view_prior_reference(
                    graph, frame_id, project_dir=cfg.project_dir
                )
            except Exception:  # noqa: BLE001 - anchor is additive
                view_anchor = None
            prompt_data = apply_frame_continuity_ladder(
                prompt_data,
                prior_frames=prior_frames,
                append=True,
                location_changed=location_changed,
                camera_text=camera_text,
                change_lines=change_lines,
                keep_lines=keep_lines,
                view_anchor=view_anchor,
                match_cut=(
                    str(getattr(graph.frames.get(frame_id), "prior_frame_relation", "") or "")
                    .strip()
                    .lower()
                    == "match_cut"
                ),
            )

        _write_frame_prompt_audit(
            cfg,
            frame_id,
            prompt_data,
            direction=direction,
            location_changed=location_changed,
            camera_text=camera_text,
            prior_frames=prior_frames,
        )

        log(
            f"  [{i}/{total}] {frame_id}: generating final frame "
            f"with {len(list(prompt_data.get('reference_images') or []))} refs"
        )

        before_failed = failed
        worker_result: dict | None = None
        try:
            worker_result = _run_final_frame_worker(frame_id, prompt_data, out_rel)
            _handle_worker_completion(i, frame_id, worker_result, None)
        except Exception as exc:  # noqa: bare-except-ok
            _handle_worker_completion(i, frame_id, None, exc)

        # Inline per-frame QC + single corrective edit pass (priority-0 only:
        # wrong cast / location / outfit / broken physics). Runs only on a
        # frame that actually composed; never blocks the pipeline.
        if (
            worker_result is not None
            and worker_result.get("returncode") == 0
            and failed == before_failed
            and is_feature_enabled("frame_qc", default=True)
        ):
            try:
                if _run_inline_frame_qc(graph, frame_id, worker_result, cfg):
                    graph_dirty = True
            except Exception as exc:  # noqa: BLE001 - QC must never break Phase 5
                log_warn(f"  [{i}/{total}] {frame_id}: frame QC skipped after error: {exc}")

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


def _generate_final_frame_grids(dry_run: bool) -> tuple[int, int, int]:
    """Render one 4K, 2x4 spatial camera grid per beat and cut delivery cells."""
    from pipeline.frame_grid import FrameGridError, build_beat_grid_packet, slice_beat_grid
    from pipeline.graph.prompt_assembler import assemble_image_prompt, frame_prompt_node_to_handler_prompt
    from pipeline.graph.runtime_state import mark_frame_composed, save_graph_projection
    from pipeline.graph.store import GraphStore

    cfg = _require_active()
    graph = GraphStore(str(cfg.project_dir)).load()
    beats: dict[str, list[str]] = {}
    for frame_id in graph.frame_order:
        frame = graph.frames.get(frame_id)
        beat_id = str(getattr(frame, "beat_id", "") or getattr(frame, "scene_id", "") or "ungrouped").strip()
        beats.setdefault(beat_id or "ungrouped", []).append(frame_id)

    generated = skipped = failed = 0
    for beat_id, frame_ids in beats.items():
        try:
            packets: list[tuple[str, dict[str, Any]]] = []
            for frame_id in frame_ids:
                try:
                    packet = frame_prompt_node_to_handler_prompt(graph, frame_id, project_dir=cfg.project_dir)
                except KeyError:
                    packet = assemble_image_prompt(graph, frame_id, project_dir=cfg.project_dir)
                packets.append((frame_id, packet))
            grid_packet = build_beat_grid_packet(beat_id, packets)
            grid_rel = f"frames/grids/{beat_id}_4k_grid.png"
            if dry_run:
                log(f"  [GRID] {beat_id}: would render one 2x4 4K grid for {len(frame_ids)} camera candidate(s)")
                generated += len(frame_ids)
                continue

            log(
                f"  [GRID] {beat_id}: one 2x4 4K request for {len(frame_ids)} camera candidate(s), "
                f"conditioned on {len(grid_packet['native_previs_references'])} native previs plate(s)"
            )
            result = _run_final_frame_worker(f"{beat_id}_grid", grid_packet, grid_rel)
            if result.get("returncode") != 0:
                raise FrameGridError(str(result.get("stderr") or result.get("stdout") or "grid request failed"))
            output_paths = slice_beat_grid(
                result["out_path"], beat_id=beat_id, frame_ids=frame_ids, project_dir=cfg.project_dir
            )
            for frame_id, out_rel in output_paths.items():
                mark_frame_composed(
                    graph,
                    frame_id,
                    out_rel,
                    refs_used=list(result.get("reference_images") or []),
                    run_id=cfg.pipeline_run_id,
                    actor="frame_grid_generation",
                    phase=os.environ.get(PHASE_ENV, ""),
                )
                generated += 1
            save_graph_projection(graph, cfg.project_dir, store=GraphStore(str(cfg.project_dir)))
        except Exception as exc:  # noqa: BLE001 - one beat failure blocks Phase 5 transaction
            failed += len(frame_ids)
            log_err(f"  [GRID] {beat_id}: spatial camera grid failed: {exc}")
            break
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
