"""Phase 1 creative outline driver."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn


@dataclass(frozen=True)
class Phase1OutlineContext:
    project_dir: Path
    phase_timers: dict[str, Any]
    single_manifest_mode_enabled: Callable[[], bool]
    run_manifest_agent: Callable[[bool, dict[str, Any]], None]
    run_narrative: Callable[[bool, dict[str, Any]], None]
    get_skeleton_only_mode: Callable[[], bool]
    set_skeleton_only_mode: Callable[[bool], None]
    timer_factory: Callable[[], Any]
    build_bible: Callable[[Path], dict[str, str]]
    build_scene_packs: Callable[[Path], dict[str, str]]
    collect_files_in: Callable[[Path], list[Path]]
    save_phase_report: Callable[[int, Any, str, Any, list[Path]], None]
    run_quality_gate: Callable[[int, Path], bool]
    advance_phase: Callable[[int, int, bool], Any]
    fail: Callable[[str], NoReturn]
    log: Callable[..., None]
    log_header: Callable[[str], None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    yellow: str = ""


def run_phase_1_outline(context: Phase1OutlineContext, *, dry_run: bool = False) -> None:
    """Run authoritative Morpheus Outline Agent Phase 1."""
    context.log_header("PHASE 1 -- Morpheus Outline Agent")
    timer = context.timer_factory()
    context.phase_timers["phase_1"] = timer
    base = context.project_dir
    if dry_run:
        context.log("[DRY-RUN] Would run normalizer and Morpheus Outline Agent", context.yellow)
        context.advance_phase(1, 2, dry_run)
        return

    try:
        from pipeline.morpheus_pipeline.execution import run_phase_1_outline as _run_morpheus_phase_1

        result = _run_morpheus_phase_1(base)
    except Exception as exc:  # noqa: BLE001
        context.fail(f"Morpheus Phase 1 failed: {type(exc).__name__}: {exc}")

    context.save_phase_report(1, timer, result.stage_name, None, result.created_files)
    context.log_ok(result.summary)
    context.advance_phase(1, 2, dry_run)
    context.log_ok(f"Phase 1 Morpheus Outline complete in {timer.elapsed_str()}")


__all__ = ["Phase1OutlineContext", "run_phase_1_outline"]
