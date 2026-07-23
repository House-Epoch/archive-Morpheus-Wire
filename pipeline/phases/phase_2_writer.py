"""Phase 2 creative writer driver."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn, Optional

from pipeline import manifest_language as _manifest_language
from pipeline import reporting as _pipeline_reporting
from pipeline.manifest_runtime import advance_phase, block_phase
from pipeline.quality_gates import quality_gate_phase_2
from pipeline.runtime.log import (
    YELLOW,
    emit_substage,
    fail,
    log,
    log_header,
    log_ok,
    log_warn,
)
from pipeline.runtime.timer import Timer


@dataclass(frozen=True)
class Phase2WriterContext:
    project_dir: Path
    phase_timers: dict[str, Any]
    run_node_rep_writer: Callable[[bool, dict[str, Any]], None]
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


@dataclass
class _Phase2ActiveConfig:
    project_dir: Path
    save_phase_report_fn: Callable[..., None]


_active: _Phase2ActiveConfig | None = None


def setup_phase_2(
    *,
    project_dir: Path,
    save_phase_report_fn: Callable[..., None],
) -> None:
    """Bind the active project state + the save_phase_report closure
    (which still binds legacy_runner's PIPELINE_LOGS_DIR / PHASE_NAMES /
    log function until the phase-reports slice lands).
    """
    global _active
    _active = _Phase2ActiveConfig(
        project_dir=project_dir,
        save_phase_report_fn=save_phase_report_fn,
    )


def _require_active() -> _Phase2ActiveConfig:
    if _active is None:
        raise RuntimeError(
            "phase_2_writer is not initialized — call setup_phase_2(...) "
            "before phase_2_creative_writer_rep."
        )
    return _active


def _run_phase_2_node_rep(dry_run: bool, phase_timers: dict[str, Any]) -> None:
    """Run the mandatory Stage 2 node-REP frame-contract pass."""
    cfg = _require_active()
    timer = phase_timers.get("phase_2")
    if timer is None:
        timer = Timer()
        phase_timers["phase_2"] = timer

    base = cfg.project_dir
    if dry_run:
        log("[DRY-RUN] Would run Stage 2 node-REP and assemble creative_output.md", YELLOW)
        advance_phase(2, 3, dry_run)
        return

    enrich_key = os.getenv("XAI_API_KEY", "") or os.getenv("GROK_API_KEY", "")
    if not enrich_key:
        fail("Phase 2 node-REP requires XAI_API_KEY or GROK_API_KEY")
    try:
        from pipeline.graph.phase2_node_rep import run_phase2_node_rep
        from pipeline.llm.task_routes import get_async_phase2_client, rep_specialists_mode

        # Pin provider=xAI even when .env.local sets MORPHEUSWIRE_LLM_PROVIDER=deepseek.
        # Historical lesson (fcb08f08 / 588559f4 / bf6fa97b): global DeepSeek default
        # steals Grok model ids → DeepSeek 400 "unsupported model grok-4-3".
        specialists = rep_specialists_mode()
        log(
            f"Phase 2 node-REP fan-out — specialists={specialists}, "
            "provider=xai (Grok schema agents from the hermetic manifest)..."
        )
        client = get_async_phase2_client(api_key=enrich_key)

        class _NodeRepAdapter:
            # BOTH methods must be exposed: _phase2_generate_json routes the
            # synchronous frame-authoring rounds to the VISION endpoint via
            # hasattr(llm, "generate_json_with_images"). A text-only adapter
            # silently degraded EVERY round to text — the grounding renders
            # (floorplan + camera-view + 3x3 storyboard) were produced and then
            # dropped at this hop, so the authoring agents planned blind.
            async def generate_json(self, **kwargs: Any) -> dict[str, Any]:
                return await client.generate_json(**kwargs)

            async def generate_json_with_images(self, **kwargs: Any) -> dict[str, Any]:
                return await client.generate_json_with_images(**kwargs)

        adapter = _NodeRepAdapter()
        node_rep_summary = asyncio.run(run_phase2_node_rep(base, llm=adapter))
        errors = node_rep_summary.get("errors") or []
        total_stubs = node_rep_summary.get("total_stubs", 0)
        tc = node_rep_summary.get("tier_calls", {})
        writer_id = node_rep_summary.get("writer", "phase2_node_rep")
        log_ok(
            f"Phase 2 node-REP complete ({writer_id}): "
            f"{node_rep_summary.get('scenes', 0)} scenes / "
            f"{node_rep_summary.get('frames', 0)} frames / "
            f"{node_rep_summary.get('cast_bundles', 0)} cast bundles / "
            f"{node_rep_summary.get('prop_bundles', 0)} prop bundles "
            f"({len(errors)} agent errors, {total_stubs} stub backfills)"
        )
        if total_stubs:
            log(
                f"  Option-1 stub backfills: "
                f"t1_stager={tc.get('t1_stager_stubs', 0)} "
                f"t1_prose={tc.get('t1_prose_stubs', 0)} "
                f"t2={tc.get('t2_stubs', 0)} "
                f"t3_cast={tc.get('t3_cast_stubs', 0)} "
                f"t3_prop={tc.get('t3_prop_stubs', 0)}"
            )
        if errors:
            for err in errors[:6]:
                log_warn(f"  agent error: {err}")
        node_rep_issues = quality_gate_phase_2(base)
        if not node_rep_issues:
            from pipeline.contracts.stage2_bundle import publish_stage2_bundle

            stage2_bundle = publish_stage2_bundle(
                base,
                run_id=(
                    os.getenv("MORPHEUSWIRE_CURRENT_RUN_ID")
                    or os.getenv("MORPHEUSWIRE_RUN_ID")
                    or "local"
                ),
            )
            log_ok(
                "Stage 2 handoff committed: "
                f"{stage2_bundle.counts.scenes} scene(s), "
                f"{stage2_bundle.counts.frames} frame contract(s), "
                f"contract={stage2_bundle.stage_contract_hash[:12]}"
            )
            created_files = _pipeline_reporting.collect_files_in(base / "creative_output")
            cfg.save_phase_report_fn(2, timer, "phase_2_node_rep", None, created_files)
            log_ok(f"Phase 2 Creative Writer node-REP complete in {timer.elapsed_str()}")
            return
        block_phase(
            2,
            "phase_2_node_rep_quality_gate_failed",
            {"issues": node_rep_issues[:20]},
            dry_run=False,
        )
        fail(
            "Phase 2 node-REP output failed the quality gate; deprecated "
            "Phase 2 graph healers/schema auto-coerce are retired"
        )
    except Exception as _node_rep_exc:
        block_phase(
            2,
            "phase_2_node_rep_failed",
            {
                "errorType": type(_node_rep_exc).__name__,
                "message": str(_node_rep_exc)[:800],
            },
            dry_run=False,
        )
        fail(
            f"Phase 2 node-REP failed: {type(_node_rep_exc).__name__}: {_node_rep_exc}"
        )


def phase_2_creative_writer_rep(dry_run: bool, phase_timers: dict[str, Any]) -> None:
    """Phase 2 -- creative writer driver.

    Stage 2 node-REP owns frame contract authoring in the active
    single-manifest pipeline. The hermetic Stage 1 manifest feeds this pass;
    Phase 3 then parses the node-REP frame contracts.
    """
    cfg = _require_active()
    return run_phase_2_writer(
        Phase2WriterContext(
            project_dir=cfg.project_dir,
            phase_timers=phase_timers,
            run_node_rep_writer=_run_phase_2_node_rep,
            timer_factory=Timer,
            manifest_doc_path=_manifest_language._manifest_doc_path,
            manifest_document_issues=_manifest_language._manifest_document_issues,
            block_phase=block_phase,
            save_phase_report=cfg.save_phase_report_fn,
            advance_phase=advance_phase,
            fail=fail,
            log=log,
            log_header=log_header,
            log_ok=log_ok,
            log_warn=log_warn,
            emit_substage=emit_substage,
            yellow=YELLOW,
        ),
        dry_run=dry_run,
    )


def run_phase_2_writer(context: Phase2WriterContext, *, dry_run: bool = False) -> None:
    """Run Phase 2 through the mandatory Stage 2 node-REP writer."""
    context.log_header("PHASE 2 -- Stage 2 node-REP Frame Contracts")
    timer = context.timer_factory()
    context.phase_timers["phase_2"] = timer

    base = context.project_dir
    context.emit_substage(phase=2, stage="2", label="Building the spatial scene plan")
    manifest_path = context.manifest_doc_path(base)

    if dry_run:
        context.log("[DRY-RUN] Would validate manifest and run Stage 2 node-REP frame contracts", context.yellow)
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

    context.log_ok(f"Manifest checkpoint valid: {manifest_path.relative_to(base)}")
    context.run_node_rep_writer(dry_run, context.phase_timers)


__all__ = [
    "Phase2WriterContext",
    "phase_2_creative_writer_rep",
    "run_phase_2_writer",
    "setup_phase_2",
]
