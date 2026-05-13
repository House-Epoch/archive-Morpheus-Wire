"""Phase 6 video generation driver."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Phase6VideoContext:
    project_dir: Path
    manifest_path: Path
    phase_timers: dict[str, Any]
    run_legacy_video_generation: Callable[[bool, dict[str, Any]], None]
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


def run_phase_6_video(context: Phase6VideoContext, *, dry_run: bool = False) -> None:
    """Run Phase 6 video generation, delegating populated projects to the legacy body."""
    frame_ids = _frame_ids_from_graph_or_manifest(context)
    if frame_ids:
        context.run_legacy_video_generation(dry_run, context.phase_timers)
        return

    context.log_header("PHASE 6 -- Video Generation (Pipelined REP Prompt -> Generate)")
    context.emit_substage(phase=6, stage="6", label="Generating video clips")
    context.phase_timers["phase_6"] = context.timer_factory()
    context.log_warn("No frames available for video generation -- nothing to generate")
    context.advance_phase(6, 7, dry_run)


__all__ = ["Phase6VideoContext", "run_phase_6_video"]
