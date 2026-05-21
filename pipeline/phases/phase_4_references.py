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
    """Run authoritative Morpheus reference target generation."""
    context.log_header("PHASE 4 -- Morpheus Reference Targets")
    timer = context.timer_factory()
    context.phase_timers["phase_4"] = timer

    context.emit_substage(phase=4, stage="4", label="Generating Morpheus reference targets")
    if dry_run:
        context.log("[DRY-RUN] Would materialize Morpheus reference manifest and base assets")
        context.advance_phase(4, 5, dry_run)
        return

    try:
        from pipeline.morpheus_pipeline.execution import run_phase_4_references as _run_morpheus_phase_4

        result = _run_morpheus_phase_4(
            context.project_dir,
            skills_dir=context.skills_dir,
            stream_subprocess=context.stream_subprocess,
        )
    except Exception as exc:  # noqa: BLE001
        context.emit_event(
            context.project_dir,
            event="worker_phase_failed",
            level="ERROR",
            run_id=context.pipeline_run_id,
            phase="phase_4",
            details={"reason": "morpheus_reference_failed", "error": f"{type(exc).__name__}: {exc}"},
        )
        context.block_phase(
            4,
            "morpheus_reference_failed",
            {"error": f"{type(exc).__name__}: {exc}"},
            dry_run=False,
        )
        raise

    context.save_phase_report(4, timer, result.stage_name, None, result.created_files)
    context.log_ok(result.summary)

    context.advance_phase(4, 5, dry_run)
    context.log_ok(f"Phase 4 Morpheus references complete in {timer.elapsed_str()}")


__all__ = ["Phase4ReferencesContext", "run_phase_4_references"]
