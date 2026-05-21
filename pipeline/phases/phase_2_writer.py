"""Phase 2 creative writer driver."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn


@dataclass(frozen=True)
class Phase2WriterContext:
    project_dir: Path
    phase_timers: dict[str, Any]
    single_manifest_mode_enabled: Callable[[], bool]
    run_legacy_prose_writer: Callable[[bool, dict[str, Any]], None]
    timer_factory: Callable[[], Any]
    manifest_doc_path: Callable[[Path], Path]
    manifest_document_issues: Callable[[Path], list[str]]
    block_phase: Callable[..., Any]
    save_phase_report: Callable[[int, Any, str, Any, list[Path]], None]
    advance_phase: Callable[[int, int, bool], Any]
    fail: Callable[[str], NoReturn]
    log: Callable[..., None]
    log_header: Callable[[str], None]
    log_ok: Callable[[str], None]
    emit_substage: Callable[..., None]
    yellow: str = ""


def run_phase_2_writer(context: Phase2WriterContext, *, dry_run: bool = False) -> None:
    """Run authoritative Morpheus Story Agent Phase 2."""
    context.log_header("PHASE 2 -- Morpheus Story Agent")
    timer = context.timer_factory()
    context.phase_timers["phase_2"] = timer

    base = context.project_dir
    context.emit_substage(phase=2, stage="2", label="Writing Morpheus story structure")

    if dry_run:
        context.log("[DRY-RUN] Would run Story Agent and build Scene Context Packs", context.yellow)
        context.advance_phase(2, 3, dry_run)
        return

    try:
        from pipeline.morpheus_pipeline.execution import run_phase_2_story

        result = run_phase_2_story(base)
    except Exception as exc:  # noqa: BLE001
        context.block_phase(
            2,
            "morpheus_story_agent_failed",
            {"error": f"{type(exc).__name__}: {exc}"},
            dry_run=False,
        )
        context.fail(f"Morpheus Phase 2 failed: {type(exc).__name__}: {exc}")

    context.save_phase_report(2, timer, result.stage_name, None, result.created_files)
    context.log_ok(result.summary)
    context.advance_phase(2, 3, dry_run)
    context.log_ok(f"Phase 2 Morpheus Story complete in {timer.elapsed_str()}")


__all__ = ["Phase2WriterContext", "run_phase_2_writer"]
