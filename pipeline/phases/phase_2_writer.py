"""Phase 2 creative writer driver."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn, Optional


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
    log_warn: Optional[Callable[[str], None]] = None
    emit_substage: Callable[..., None] = lambda **_: None
    yellow: str = ""


def run_phase_2_writer(context: Phase2WriterContext, *, dry_run: bool = False) -> None:
    """Run Phase 2, delegating legacy prose REP until that path is split further."""
    if not context.single_manifest_mode_enabled():
        context.run_legacy_prose_writer(dry_run, context.phase_timers)
        return

    context.log_header("PHASE 2 -- Manifest Compatibility Checkpoint")
    timer = context.timer_factory()
    context.phase_timers["phase_2"] = timer

    base = context.project_dir
    context.emit_substage(phase=2, stage="2", label="Validating manifest checkpoint")
    manifest_path = context.manifest_doc_path(base)

    if dry_run:
        context.log("[DRY-RUN] Would validate manifest and advance Phase 2 without enrichment", context.yellow)
        context.advance_phase(2, 3, dry_run)
        return

    issues = context.manifest_document_issues(base)
    if issues:
        context.block_phase(
            2,
            "manifest_missing_or_invalid",
            {"issues": issues[:20]},
            dry_run=False,
        )
        context.fail(
            "Cannot advance Phase 2 in single-manifest mode:\n"
            + "\n".join(f"- {issue}" for issue in issues)
        )

    # Phase 2 stays a thin manifest checkpoint. The Ripple Protocol
    # enrichment that populates `sensitivity_hints`,
    # `cast_visible[*].relational_position`, and the cross-entity
    # sensitivity surfaces lives at the tail of Phase 3 (where the
    # narrative graph has been built and the workers have something to
    # read). Off-by-default opt-out via
    # `MORPHEUSWIRE_PHASE2_REP_LAYER_DISABLE=1`.
    context.log_ok(
        "Phase 2 manifest checkpoint complete — Ripple Protocol "
        "enrichment runs at the tail of Phase 3 against the built graph"
    )

    created_files = [manifest_path] if manifest_path.exists() else []
    context.save_phase_report(2, timer, "manifest_compatibility_checkpoint", None, created_files)
    context.advance_phase(2, 3, dry_run)
    context.log_ok(f"Phase 2 manifest checkpoint complete in {timer.elapsed_str()}")


__all__ = ["Phase2WriterContext", "run_phase_2_writer"]
