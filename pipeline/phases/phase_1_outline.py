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
    """Run Phase 1 outline generation and its deterministic artifact builders."""
    if context.single_manifest_mode_enabled():
        context.run_manifest_agent(dry_run, context.phase_timers)
        return

    context.log_header("PHASE 1 -- Creative Outline")
    original_skeleton_only = context.get_skeleton_only_mode()
    context.set_skeleton_only_mode(True)
    try:
        # Reuse the hardened skeleton path while keeping the public phase driver
        # independent from the legacy monolithic runner.
        context.run_narrative(dry_run, context.phase_timers)
    finally:
        context.set_skeleton_only_mode(original_skeleton_only)

    base = context.project_dir
    timer = context.phase_timers.get("phase_1") or context.timer_factory()
    context.phase_timers["phase_1"] = timer
    skeleton_path = base / "creative_output" / "outline_skeleton.md"

    if not dry_run:
        if not skeleton_path.exists():
            context.fail(f"Phase 1 outline skeleton missing after skeleton pass: {skeleton_path}")

        context.log("--- Phase 1b: Bible extraction ---")
        bible_paths = context.build_bible(base)
        context.log_ok("Bible artifacts written: " + ", ".join(bible_paths.values()))

        context.log("--- Phase 1c: Scene Pack generation ---")
        scene_pack_paths = context.build_scene_packs(base)
        context.log_ok(f"Scene Packs written for {len(scene_pack_paths)} scene(s)")

        created_files = (
            context.collect_files_in(base / "creative_output")
            + context.collect_files_in(base / "bible")
            + context.collect_files_in(base / "scene_packs")
        )
        context.save_phase_report(1, timer, "phase_1_creative_outline", None, created_files)

        if not context.run_quality_gate(1, base):
            context.log_warn("Phase 1 Creative Outline quality gate has warnings -- proceeding")
    else:
        context.log("[DRY-RUN] Would build Bible and Scene Pack artifacts", context.yellow)

    if not original_skeleton_only:
        context.advance_phase(1, 2, dry_run)
    context.log_ok(f"Phase 1 Creative Outline complete in {timer.elapsed_str()}")


__all__ = ["Phase1OutlineContext", "run_phase_1_outline"]
