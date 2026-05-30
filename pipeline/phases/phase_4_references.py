"""Phase 4 reference image population driver."""

from __future__ import annotations

import json
import logging
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.telemetry import PHASE_ENV, RUN_ID_ENV, emit_event
from pipeline import project_cover as _project_cover
from pipeline.manifest_runtime import advance_phase, block_phase
from pipeline.quality_gates import run_quality_gate
from pipeline.runtime.log import (
    YELLOW,
    emit_substage,
    log,
    log_header,
    log_ok,
    log_warn,
)
from pipeline.runtime.streaming import _stream_subprocess
from pipeline.runtime.timer import Timer


@dataclass(frozen=True)
class Phase4ReferencesContext:
    project_dir: Path
    manifest_path: Path
    skills_dir: Path
    pipeline_run_id: str
    phase_timers: dict[str, Any]
    pipeline_logger: Any
    timer_factory: Callable[[], Any]
    stream_subprocess: Callable[..., Any]
    run_project_report: Callable[[Path], None]
    generate_project_cover_art: Callable[..., Any]
    list_dir_files: Callable[[Path], None]
    collect_files_in: Callable[[Path], list[Path]]
    save_phase_report: Callable[[int, Any, str, Any, list[Path]], None]
    run_quality_gate: Callable[[int, Path], bool]
    block_phase: Callable[..., Any]
    advance_phase: Callable[[int, int, bool], Any]
    emit_event: Callable[..., None]
    emit_substage: Callable[..., None]
    log: Callable[..., None]
    log_header: Callable[[str], None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    reference_block_exit_code: int = 42


def _build_directional_location_variants(project_dir: Path) -> dict[str, list[str]]:
    """STEP 4(a) — render the 2x2 directional grid + cardinal variants per location.

    The live Phase-4 path generates a single ``locations/primary/{id}.png`` via the
    ``graph_generate_assets`` skill, which BYPASSES the directional grid handler, so
    no cardinal variants ever exist for the per-frame location pointer to resolve.

    This step closes that gap deterministically: for every ``LocationNode`` that
    carries an authored ``floorplan``, it builds the rough floorplan grid from the
    engine (``render_rough_floorplan_grid``) and cuts it into the four tagged
    cardinal variants (``extract_directional_location_variants``) written to
    ``locations/variants/{loc}_{north|east|west|south}.png`` — exactly the path
    :meth:`ReferenceImageCollector._resolve_location` resolves against.

    Additive + fail-safe by contract: a location with no floorplan is skipped (the
    legacy single primary stays); a missing graph, missing engine, or any render
    error leaves the location's legacy primary untouched and never breaks the run.

    Returns ``{location_id: [variant_filenames...]}`` for the locations that
    produced cardinal variants (empty when none did).
    """
    produced: dict[str, list[str]] = {}
    try:
        from pipeline.graph.store import GraphStore

        store = GraphStore(str(project_dir))
        if not store.exists():
            return produced
        graph = store.load()
    except Exception:  # noqa: BLE001 - no graph -> legacy single-primary path
        return produced

    try:
        from pipeline.handlers.location_grid import (
            extract_directional_location_variants,
            render_rough_floorplan_grid,
        )
    except Exception:  # noqa: BLE001
        return produced

    locations = getattr(graph, "locations", {}) or {}
    sublocations = getattr(graph, "sublocations", {}) or {}
    for loc_id, loc in {**locations, **sublocations}.items():
        floorplan = getattr(loc, "floorplan", None)
        if floorplan is None:
            continue
        try:
            floorplan_json = (
                floorplan.model_dump() if hasattr(floorplan, "model_dump") else dict(floorplan)
            )
        except Exception:  # noqa: BLE001
            continue
        # render_rough_floorplan_grid writes the grid to ``{output_dir}/locations``
        # and the tagger writes variants to ``grid_path.parent.parent/variants``.
        # Pass output_dir=project_dir/"locations" so the grid lands at
        # ``locations/locations/rough_..._grid.png`` and the tagged cardinal
        # variants land at ``locations/variants/{loc}_{dir}.png`` — the exact
        # directory ReferenceImageCollector._resolve_location resolves against.
        try:
            grid_path = render_rough_floorplan_grid(
                floorplan_json, str(loc_id), project_dir / "locations"
            )
        except Exception:  # noqa: BLE001 - render is best-effort
            grid_path = None
        if grid_path is None or not grid_path.exists():
            continue
        try:
            variants = extract_directional_location_variants(grid_path, str(loc_id))
        except Exception:  # noqa: BLE001 - cut is best-effort
            continue
        names = [
            Path(info.get("path", "")).name
            for info in variants.values()
            if isinstance(info, dict) and info.get("path")
        ]
        if names:
            produced[str(loc_id)] = names
    return produced


def _reference_ready_counts(manifest: dict[str, Any]) -> tuple[int, int, dict[str, int]]:
    cast_items = manifest.get("cast") or []
    loc_items = manifest.get("locations") or []
    prop_items = manifest.get("props") or []
    cast_ready = len([item for item in cast_items if item.get("compositePath") or item.get("compositeStatus") == "complete"])
    loc_ready = len(
        [
            item
            for item in loc_items
            if item.get("primaryImagePath") or item.get("imagePath") or item.get("imageStatus") == "complete"
        ]
    )
    prop_ready = len([item for item in prop_items if item.get("imagePath") or item.get("imageStatus") == "complete"])
    ready = cast_ready + loc_ready + prop_ready
    expected = len(cast_items) + len(loc_items) + len(prop_items)
    return ready, expected, {
        "cast_ready": cast_ready,
        "cast_expected": len(cast_items),
        "locations_ready": loc_ready,
        "locations_expected": len(loc_items),
        "props_ready": prop_ready,
        "props_expected": len(prop_items),
    }


def run_phase_4_references(context: Phase4ReferencesContext, *, dry_run: bool = False) -> None:
    """Run Phase 4 reference image generation, validation, reporting, and gating."""
    context.log_header("PHASE 4 -- Reference Image Populate (Programmatic)")
    timer = context.timer_factory()
    context.phase_timers["phase_4"] = timer

    tag_watcher = None
    stop_tag_watcher = None
    if not dry_run:
        try:
            from media.image_tagger import start_tag_watcher, stop_tag_watcher as _stop_tag_watcher

            stop_tag_watcher = _stop_tag_watcher
            tag_watcher = start_tag_watcher(context.project_dir)
        except Exception as exc:
            context.log_warn(f"Image tagger watcher failed to start: {exc}")

    context.log("--- Phase 4a: Programmatic reference image generation (cast, locations, props) ---")
    context.emit_substage(phase=4, stage="4a", label="Generating cast, locations and props")
    if not dry_run:
        gen_result = context.stream_subprocess(
            [
                sys.executable,
                str(context.skills_dir / "graph_generate_assets"),
                "--project-dir",
                str(context.project_dir),
                "--batch-size",
                "10",
                "--skip-existing",
                "--types",
                "cast,locations,props",
            ],
            cwd=context.project_dir,
            label="graph_generate_assets",
        )
        if gen_result.returncode != 0:
            context.log_warn(f"Asset generation had failures (exit {gen_result.returncode})")
            context.emit_event(
                context.project_dir,
                event="worker_phase_failed",
                level="ERROR",
                run_id=context.pipeline_run_id,
                phase="phase_4",
                details={
                    "reason": "replicate_generation_failed",
                    "exit_code": gen_result.returncode,
                },
            )
        else:
            context.log_ok("All base assets generated programmatically")

    if not dry_run:
        try:
            from media.image_tagger import tag_all_project_images

            tag_count, _tagged_paths = tag_all_project_images(context.project_dir)
            if tag_count:
                context.log_ok(f"Tagged {tag_count} reference image(s)")
        except Exception as exc:
            context.log_warn(f"Image tagger batch failed: {exc}")

    if not dry_run:
        # STEP 4(a): floorplan-bearing locations render the 2x2 directional grid
        # + cardinal variants so the per-frame location pointer can resolve
        # locations/variants/{loc}_{facing}.png. Additive + fail-safe: locations
        # without a floorplan keep only their legacy single primary.
        try:
            produced = _build_directional_location_variants(context.project_dir)
            if produced:
                total_variants = sum(len(v) for v in produced.values())
                context.log_ok(
                    f"Directional cardinal variants built for {len(produced)} "
                    f"location(s) ({total_variants} variant image(s))"
                )
        except Exception as exc:  # noqa: BLE001 - never break Phase 4 on the grid step
            context.log_warn(f"Directional location variant step skipped: {exc}")

    context.log("--- Phase 4b: Project prompt audit logs from graph ---")
    if not dry_run:
        phase4c_assemble = context.stream_subprocess(
            [
                sys.executable,
                str(context.skills_dir / "graph_assemble_prompts"),
                "--project-dir",
                str(context.project_dir),
            ],
            cwd=context.project_dir,
            label="graph_assemble_prompts_post_assets",
        )
        if phase4c_assemble.returncode == 0:
            context.run_project_report(context.project_dir)
        context.log_ok("Prompt audit logs refreshed from graph state")

    context.log("--- Phase 4c: Project cover artwork poster ---")
    context.emit_substage(phase=4, stage="4c", label="Creating the project poster")
    if not dry_run:
        context.generate_project_cover_art(
            context.project_dir,
            dry_run=dry_run,
            force_reference_refresh=True,
        )
        context.run_project_report(context.project_dir)

    if not dry_run:
        base = context.project_dir
        context.log("Files created by Phase 4:")
        for directory in (
            base / "cast" / "composites",
            base / "cast" / "variants",
            base / "locations" / "primary",
            base / "props" / "generated",
            base / "reports",
        ):
            context.list_dir_files(directory)
        created_files = (
            context.collect_files_in(base / "cast" / "composites")
            + context.collect_files_in(base / "cast" / "variants")
            + context.collect_files_in(base / "locations" / "primary")
            + context.collect_files_in(base / "props" / "generated")
            + context.collect_files_in(base / "reports")
        )
        context.save_phase_report(4, timer, "phase_4_programmatic", None, created_files)

        if not context.run_quality_gate(4, base):
            context.log_warn(
                "Phase 4 quality gate has warnings -- automatic reference image repair is disabled"
            )

    if tag_watcher is not None and stop_tag_watcher is not None:
        try:
            stop_tag_watcher(tag_watcher)
        except Exception as exc:
            context.pipeline_logger.debug("Tag watcher stop failed: %s", exc, exc_info=True)

    if not dry_run:
        try:
            manifest = json.loads(context.manifest_path.read_text())
            ref_ready, ref_expected, ready_details = _reference_ready_counts(manifest)
            if ref_expected > 0 and ref_ready < ref_expected:
                blocked_details = {
                    "reference_ready": ref_ready,
                    "reference_expected": ref_expected,
                    **ready_details,
                }
                context.emit_event(
                    context.project_dir,
                    event="worker_phase_blocked",
                    level="ERROR",
                    run_id=context.pipeline_run_id,
                    phase="phase_4",
                    details={
                        "reason": "reference_assets_incomplete",
                        **blocked_details,
                    },
                )
                context.block_phase(4, "reference_assets_incomplete", blocked_details, dry_run)
                context.log_warn(
                    f"Phase 4 checkpointed as blocked: "
                    f"{ref_ready}/{ref_expected} references complete. "
                    "Operator must heal references and re-run; "
                    "pipeline will NOT auto-advance to Phase 5."
                )
                sys.exit(context.reference_block_exit_code)
        except SystemExit:
            raise
        except Exception as exc:
            context.log_warn(f"Reference asset gate check failed unexpectedly: {exc}")

    if not dry_run:
        try:
            post_phase4_materialize = context.stream_subprocess(
                [
                    sys.executable,
                    str(context.skills_dir / "graph_materialize"),
                    "--project-dir",
                    str(context.project_dir),
                ],
                cwd=context.project_dir,
                label="phase_4_post_materialize",
            )
            if post_phase4_materialize.returncode != 0:
                context.log_warn(
                    "phase_4_post_materialize: graph_materialize returned non-zero; "
                    "cast/location/prop JSON may not reflect the latest Phase 4 paths"
                )
        except Exception as exc:
            context.log_warn(f"phase_4_post_materialize raised {type(exc).__name__}: {exc}")

    context.advance_phase(4, 5, dry_run)
    context.log_ok(f"Phase 4 complete in {timer.elapsed_str()}")


@dataclass
class _Phase4ActiveConfig:
    project_dir: Path
    manifest_path: Path
    skills_dir: Path
    pipeline_run_id: str
    save_phase_report_fn: Callable[..., None]
    run_project_report_fn: Callable[[Path], None]
    list_dir_files_fn: Callable[[Path], None]
    collect_files_in_fn: Callable[[Path], list[Path]]


_active: _Phase4ActiveConfig | None = None


def setup_phase_4(
    *,
    project_dir: Path,
    manifest_path: Path,
    skills_dir: Path,
    pipeline_run_id: str,
    save_phase_report_fn: Callable[..., None],
    run_project_report_fn: Callable[[Path], None],
    list_dir_files_fn: Callable[[Path], None],
    collect_files_in_fn: Callable[[Path], list[Path]],
) -> None:
    """Bind the active project state for the no-arg phase_4 driver."""
    global _active
    _active = _Phase4ActiveConfig(
        project_dir=project_dir,
        manifest_path=manifest_path,
        skills_dir=skills_dir,
        pipeline_run_id=pipeline_run_id,
        save_phase_report_fn=save_phase_report_fn,
        run_project_report_fn=run_project_report_fn,
        list_dir_files_fn=list_dir_files_fn,
        collect_files_in_fn=collect_files_in_fn,
    )


def _require_active() -> _Phase4ActiveConfig:
    if _active is None:
        raise RuntimeError(
            "phase_4_references is not initialized — call setup_phase_4(...) "
            "before phase_4_reference_image_populate."
        )
    return _active


def _project_cover_context() -> _project_cover.ProjectCoverContext:
    cfg = _require_active()
    return _project_cover.build_project_cover_context(
        skills_dir=cfg.skills_dir,
        pipeline_run_id=os.environ.get(RUN_ID_ENV, cfg.pipeline_run_id),
        phase=os.environ.get(PHASE_ENV, ""),
        stream_subprocess=_stream_subprocess,
        log=log,
        log_ok=log_ok,
        log_warn=log_warn,
        yellow=YELLOW,
    )


def phase_4_reference_image_populate(dry_run: bool, phase_timers: dict[str, Any]) -> None:
    """Phase 4 -- reference image population driver."""
    cfg = _require_active()
    project_cover_context = _project_cover_context()

    def generate_project_cover_art(
        project_dir: Path,
        *,
        dry_run: bool,
        force_reference_refresh: bool = False,
    ) -> None:
        _project_cover.generate_project_cover_art(
            project_dir,
            dry_run=dry_run,
            force_reference_refresh=force_reference_refresh,
            context=project_cover_context,
        )

    return run_phase_4_references(
        Phase4ReferencesContext(
            project_dir=cfg.project_dir,
            manifest_path=cfg.manifest_path,
            skills_dir=cfg.skills_dir,
            pipeline_run_id=cfg.pipeline_run_id,
            phase_timers=phase_timers,
            pipeline_logger=logging.getLogger("morpheuswire-pipeline"),
            timer_factory=Timer,
            stream_subprocess=_stream_subprocess,
            run_project_report=cfg.run_project_report_fn,
            generate_project_cover_art=generate_project_cover_art,
            list_dir_files=cfg.list_dir_files_fn,
            collect_files_in=cfg.collect_files_in_fn,
            save_phase_report=cfg.save_phase_report_fn,
            run_quality_gate=run_quality_gate,
            block_phase=block_phase,
            advance_phase=advance_phase,
            emit_event=emit_event,
            emit_substage=emit_substage,
            log=log,
            log_header=log_header,
            log_ok=log_ok,
            log_warn=log_warn,
        ),
        dry_run=dry_run,
    )


__all__ = [
    "Phase4ReferencesContext",
    "phase_4_reference_image_populate",
    "run_phase_4_references",
    "setup_phase_4",
]
