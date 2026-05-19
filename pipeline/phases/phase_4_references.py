"""Phase 4 reference image population driver."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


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
    programmatic_image_checks: Callable[[Path], list[str]]
    programmatic_asset_validation_and_regen: Callable[[Path], None]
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
    context.emit_substage(phase=4, stage="4a", label="Generating cast, location and prop references")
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

    context.log("--- Phase 4b: Programmatic image validation ---")
    context.emit_substage(phase=4, stage="4b", label="Validating reference images")
    if not dry_run:
        img_issues = context.programmatic_image_checks(context.project_dir)
        if img_issues:
            context.log_warn(f"Image checks found {len(img_issues)} issue(s):")
            for issue in img_issues:
                print(f"  - {issue}", flush=True)
        else:
            context.log_ok("All generated images pass size/integrity checks")

    context.log("--- Phase 4c: Project prompt audit logs from graph ---")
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

    context.log("--- Phase 4d: Asset validation + manifest sync ---")
    if not dry_run:
        context.programmatic_asset_validation_and_regen(context.project_dir)

    context.log("--- Phase 4e: Refresh prompt audit logs after validation ---")
    if not dry_run:
        phase4e_assemble = context.stream_subprocess(
            [
                sys.executable,
                str(context.skills_dir / "graph_assemble_prompts"),
                "--project-dir",
                str(context.project_dir),
            ],
            cwd=context.project_dir,
            label="graph_assemble_prompts",
        )
        if phase4e_assemble.returncode == 0:
            context.run_project_report(context.project_dir)
        context.log_ok("Prompt audit logs refreshed with validated asset paths")

    context.log("--- Phase 4f: Project cover artwork poster ---")
    context.emit_substage(phase=4, stage="4f", label="Generating project cover poster")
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
            context.log_warn("Phase 4 quality gate FAILED -- re-running asset regen (attempt 2/2)...")
            context.programmatic_asset_validation_and_regen(base)
            if not context.run_quality_gate(4, base):
                context.log_warn("Phase 4 quality gate still failing after retry -- proceeding with warnings")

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


__all__ = ["Phase4ReferencesContext", "run_phase_4_references"]
