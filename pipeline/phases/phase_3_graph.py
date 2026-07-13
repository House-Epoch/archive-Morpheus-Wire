"""Phase 3 graphing driver."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline import phase3_graph_builder as _phase3_graph_builder
from pipeline import phase3_graph_staleness as _phase3_graph_staleness
from pipeline import phase3_media_snapshot as _phase3_media_snapshot
from pipeline import phase3_postprocessing as _phase3_postprocessing
from pipeline import phase3_simplified_contract as _phase3_simplified_contract
from pipeline import project_runtime_config as _project_runtime_config
from pipeline import reporting as _pipeline_reporting
from core.morpheuswire_contracts import (
    derive_frame_range_from_budget,
    derive_output_size_from_frame_budget,
    derive_output_size_label_from_frame_budget,
)
from pipeline.manifest_runtime import advance_phase, read_manifest, write_manifest
from pipeline.quality_gates import run_quality_gate, verify_files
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
class Phase3GraphContext:
    project_dir: Path
    phase_timers: dict[str, Any]
    rebuild_graph: bool
    run_legacy_graphing: Callable[[bool, dict[str, Any]], None]
    timer_factory: Callable[[], Any]
    graph_store_factory: Callable[[Path], Any]
    text_sources_newer_than_graph: Callable[[Path], tuple[bool, Path, float, float]]
    simplified_contract_gaps: Callable[[Path, Any], list[str]]
    advance_phase: Callable[[int, int, bool], Any]
    emit_substage: Callable[..., None]
    log: Callable[..., None]
    log_header: Callable[[str], None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    yellow: str = ""
    # Content-fingerprint staleness (G2): returns a ManifestFingerprintDecision
    # for the project dir. Optional so existing constructors/tests keep working;
    # when absent the fast path falls back to mtime + contract checks alone.
    manifest_fingerprint_decision: Callable[[Path], Any] | None = None


def _run_native_spatial_handoff(
    project_dir: Path,
    *,
    graph: Any = None,
    log_ok_fn: Callable[[str], None] = log_ok,
    log_warn_fn: Callable[[str], None] = log_warn,
) -> dict[str, Any]:
    """Compile constructs and exact act frames before Phase 4 can consume refs."""
    from pipeline.spatial.preferred_path import run_preferred_spatial_path

    summary = run_preferred_spatial_path(
        project_dir,
        graph=graph,
        run_gate_b=True,
        ensure_shells=True,
    )
    native = summary.get("nativeGrounding") or {}
    if summary.get("ok"):
        constructs = (native.get("constructs") or {}).get("written", 0)
        log_ok_fn(
            "Native 3D handoff complete: "
            f"{constructs} location construct(s), {native.get('written', 0)} exact act frame(s)"
        )
    else:
        errors = list(native.get("errors") or [])[:8]
        message = "Native 3D handoff incomplete"
        if errors:
            message += ": " + " | ".join(str(item) for item in errors)
        if summary.get("blocking"):
            raise RuntimeError(message)
        log_warn_fn(message)
    return summary


def _assert_native_prompt_handoff(project_dir: Path) -> dict[str, Any]:
    """Fail Phase 3 if prompt materialization dropped persisted native acts."""
    from scripts.audit_native3d_handoff import audit_project

    report = audit_project(project_dir)
    frames = report.get("frames") or {}
    prompts = report.get("image_prompts") or {}
    total = int(frames.get("total") or 0)
    failures: list[str] = []
    if total <= 0:
        failures.append("frames=0")
    if int(frames.get("with_act_frame") or 0) != total:
        failures.append(f"act_frames={frames.get('with_act_frame', 0)}/{total}")
    if int(frames.get("with_spatial_grounding") or 0) != total:
        failures.append(
            f"spatial_grounding={frames.get('with_spatial_grounding', 0)}/{total}"
        )
    if int(prompts.get("found") or 0) != total:
        failures.append(f"image_prompts={prompts.get('found', 0)}/{total}")
    if int(prompts.get("with_native_previs") or 0) != total:
        failures.append(
            f"prompts_with_native_previs={prompts.get('with_native_previs', 0)}/{total}"
        )
    mismatch_count = int(
        (report.get("camera_facing") or {}).get("mismatch_count") or 0
    )
    if mismatch_count:
        failures.append(f"camera_facing_mismatches={mismatch_count}")
    if report.get("lineage_errors"):
        failures.append(f"lineage_errors={len(report['lineage_errors'])}")
    if failures:
        raise RuntimeError(
            "Native 3D prompt handoff failed: " + "; ".join(failures)
        )
    return report


def _run_phase_3_dry_run(context: Phase3GraphContext, timer: Any) -> None:
    context.log_header("PHASE 3 -- Graphing (Parser -> Prompt Assembly -> Materialization)")
    context.emit_substage(phase=3, stage="3", label="Solving the spatial scene graph")
    context.phase_timers["phase_3"] = timer

    context.log_header("  STEP 3a -- CC Parser (deterministic)")
    context.log("[DRY-RUN] Would run cc_parser.parse_cc_output() -> NarrativeGraph", context.yellow)
    context.log_header("  STEP 3d -- Prompt Assembly + Materialization")
    context.log("[DRY-RUN] Would run prompt assembly + materialization (_run_phase_3_postprocessing)", context.yellow)
    context.advance_phase(3, 4, True)
    context.log_ok(f"Phase 3 complete in {timer.elapsed_str()}")


def _try_phase_3_fast_path(context: Phase3GraphContext, *, dry_run: bool) -> bool:
    if dry_run or context.rebuild_graph:
        return False

    try:
        store = context.graph_store_factory(context.project_dir)
        if not store.exists():
            return False

        # Content-fingerprint check first: mtimes lie on worker volumes (G2 —
        # hydration sets download-time mtimes; asset sync rewrites storage keys
        # into narrative_graph.json after a newer manifest was authored). A
        # recorded fingerprint that no longer matches manifest.md means the
        # cached graph was built from a different manifest — never reuse it.
        # Missing fingerprints keep today's fast path (pre-fingerprint projects
        # migrate lazily the first time the full path rebuilds them).
        if context.manifest_fingerprint_decision is not None:
            fingerprint = context.manifest_fingerprint_decision(context.project_dir)
            if getattr(fingerprint, "reason", "") == "fingerprint_mismatch":
                context.log_warn(
                    "Phase 3 fast-path bypassed: manifest fingerprint changed "
                    f"(old={fingerprint.recorded_sha256[:12]}, "
                    f"new={fingerprint.current_sha256[:12]}) -- cached graph is "
                    "stale; rebuilding from manifest"
                )
                return False

        source_dirty, source_path, source_mtime, graph_mtime = context.text_sources_newer_than_graph(
            context.project_dir
        )
        if source_dirty:
            source_time = datetime.fromtimestamp(source_mtime, timezone.utc).isoformat()
            graph_time = datetime.fromtimestamp(graph_mtime, timezone.utc).isoformat() if graph_mtime else "missing"
            context.log_warn(
                "Phase 3 fast-path bypassed: Phase 2 text is newer than cached graph "
                f"(source={source_path.relative_to(context.project_dir)}, "
                f"source_mtime={source_time}, graph_mtime={graph_time})"
            )
            return False

        graph = store.load()
        frames = list(graph.frames.values())
        if not frames:
            return False

        simplified_gaps = context.simplified_contract_gaps(context.project_dir, graph)
        if simplified_gaps:
            context.log_warn(
                "Phase 3 fast-path bypassed: cached graph fails simplified "
                "beat/frame contract -- " + " | ".join(simplified_gaps[:8])
            )
            return False

        timer = context.timer_factory()
        context.phase_timers["phase_3"] = timer
        context.log_header("PHASE 3 -- Graphing (Parser -> Writer Contracts -> Deterministic Tags -> Validator)")
        context.emit_substage(phase=3, stage="3", label="Solving the spatial scene graph")
        context.emit_substage(
            phase=3,
            stage="3_cached",
            label=f"Reusing your shot list ({len(frames)} shots)",
        )
        context.log_ok(
            f"Phase 3 fast-path: graph already validated "
            f"({len(frames)} frames, {len(graph.cast)} cast, "
            f"{len(graph.locations)} locations). Skipping parse; refreshing native acts and prompts."
        )
        _run_native_spatial_handoff(
            context.project_dir,
            graph=graph,
            log_ok_fn=context.log_ok,
            log_warn_fn=context.log_warn,
        )
        _run_phase_3_postprocessing(context.project_dir)
        _assert_native_prompt_handoff(context.project_dir)
        context.advance_phase(3, 4, dry_run)
        context.log_ok(f"Phase 3 complete (fast-path) in {timer.elapsed_str()}")
        return True
    except Exception as exc:  # noqa: BLE001
        context.log_warn(f"Phase 3 fast-path check failed: {exc}. Falling through to full rebuild.")
        return False


def run_phase_3_graph(context: Phase3GraphContext, *, dry_run: bool = False) -> None:
    """Run Phase 3 graphing, delegating full rebuild until that path is split further."""
    if dry_run:
        _run_phase_3_dry_run(context, context.timer_factory())
        return

    if _try_phase_3_fast_path(context, dry_run=dry_run):
        return

    context.run_legacy_graphing(dry_run, context.phase_timers)


@dataclass
class _Phase3ActiveConfig:
    project_dir: Path
    skills_dir: Path
    app_dir: Path
    pipeline_run_id: str
    rebuild_graph: bool
    save_phase_report_fn: Callable[..., None]
    list_dir_files_fn: Callable[[Path], None]
    run_project_report_fn: Callable[[Path], None]


_active: _Phase3ActiveConfig | None = None


def setup_phase_3(
    *,
    project_dir: Path,
    skills_dir: Path,
    app_dir: Path,
    pipeline_run_id: str,
    rebuild_graph: bool,
    save_phase_report_fn: Callable[..., None],
    list_dir_files_fn: Callable[[Path], None],
    run_project_report_fn: Callable[[Path], None],
) -> None:
    """Bind the active state + legacy closures (save_phase_report,
    list_dir_files, run_project_report) that still live on legacy_runner
    pending their own slices.

    Phase 3 postprocessing now owns its own context-builder via
    _run_phase_3_postprocessing below; legacy_runner no longer passes
    in a callback for it.
    """
    global _active
    _active = _Phase3ActiveConfig(
        project_dir=project_dir,
        skills_dir=skills_dir,
        app_dir=app_dir,
        pipeline_run_id=pipeline_run_id,
        rebuild_graph=rebuild_graph,
        save_phase_report_fn=save_phase_report_fn,
        list_dir_files_fn=list_dir_files_fn,
        run_project_report_fn=run_project_report_fn,
    )


def _require_active() -> _Phase3ActiveConfig:
    if _active is None:
        raise RuntimeError(
            "phase_3_graph is not initialized — call setup_phase_3(...) "
            "before phase_3_graphing."
        )
    return _active


def _graph_media_snapshot(graph: Any) -> dict[str, Any]:
    return _phase3_media_snapshot.graph_media_snapshot(graph)


def _apply_graph_media_snapshot(graph: Any, snapshot: dict[str, Any]) -> int:
    return _phase3_media_snapshot.apply_graph_media_snapshot(graph, snapshot)


def _phase_3_text_source_paths(project_dir: Path) -> list[Path]:
    return _phase3_graph_staleness.phase_3_text_source_paths(project_dir)


def _resumed_graph_missing_world_lock(project_dir: Path, graph: Any) -> int:
    return _phase3_graph_staleness.resumed_graph_missing_world_lock(project_dir, graph)


def _phase_3_text_sources_newer_than_graph(project_dir: Path) -> tuple[bool, Path, float, float]:
    return _phase3_graph_staleness.phase_3_text_sources_newer_than_graph(project_dir)


def _write_parser_seed_sidecar(store, graph) -> None:
    _phase3_simplified_contract.write_parser_seed_sidecar(store, graph, log_warn=log_warn)


def _manifest_language_frame_count(project_dir: Path) -> int:
    return _phase3_simplified_contract.manifest_language_frame_count(project_dir)


def _parse_with_stale_stage2_guard(
    parse_cc_output: Callable[..., Any],
    project_dir: Path,
    project_node: Any,
):
    """parse_cc_output with the stale stage-2 prose guard (G2).

    A re-authored manifest.md can coexist with a creative_output.md still
    holding the PREVIOUS manifest's node-REP frame contracts (Phase 2 has not
    re-run yet). The parser prefers those contracts, so even a forced rebuild
    reproduced the stale frame census (production 2026-07-02: manifest declared
    125 //:Frames but the parse yielded the old 171 frames) and Phase 3
    hard-failed at the simplified-contract gate. Parse normally first; only
    when the parsed frame count contradicts the manifest census AND the
    stage-2 prose override is in play, re-parse with the override disabled so
    the manifest projection is the frame authority until Phase 2 re-authors.
    """
    parsed = parse_cc_output(project_dir, project_node)
    manifest_frames = _manifest_language_frame_count(Path(project_dir))
    parsed_frames = len(getattr(parsed, "frames", {}) or {})
    if (
        manifest_frames
        and parsed_frames != manifest_frames
        and _phase3_graph_staleness.stage2_prose_would_override(project_dir)
    ):
        log_warn(
            f"Phase 3: parsed frame count ({parsed_frames}) contradicts manifest.md "
            f"({manifest_frames} //:Frames block(s)) -- re-parsing from the manifest "
            "frame projection with stale stage-2 creative_output.md ignored"
        )
        parsed = parse_cc_output(project_dir, project_node, use_stage2_prose=False)
        reparsed_frames = len(getattr(parsed, "frames", {}) or {})
        if reparsed_frames != manifest_frames:
            log_warn(
                f"Phase 3: manifest-projection parse still yields {reparsed_frames} "
                f"frame(s) vs manifest {manifest_frames} -- leaving the "
                "simplified-contract gate to decide"
            )
    return parsed


def _phase_3a_build_or_resume_graph(
    project_dir: Path,
    *,
    rebuild_forced: bool,
    run_id: str,
):
    from pipeline.graph.reference_collector import ReferenceImageCollector
    from pipeline.graph.schema import ProjectNode
    from pipeline.graph.store import GraphStore
    from pipeline.graph.parser import parse_cc_output

    def load_dirty_pipeline_phases(project_dir: Path):
        from web.workspace_api import dirty_pipeline_phases

        return dirty_pipeline_phases(project_dir)

    # Content-fingerprint staleness (G2): decide resume-vs-rebuild from the
    # CONTENT of manifest.md BEFORE any resume-from-disk can happen. mtimes are
    # unreliable here (worker hydration stamps download time; asset sync
    # rewrites storage keys into narrative_graph.json after the manifest was
    # re-authored), so a stale graph used to be resumed and Phase 3 hard-failed
    # on the manifest/graph frame-count mismatch.
    fingerprint = _phase3_graph_staleness.manifest_fingerprint_decision(project_dir)
    if fingerprint.action == "rebuild":
        log_warn(
            "Phase 3: manifest fingerprint changed "
            f"(old={fingerprint.recorded_sha256[:12] or 'missing'}, "
            f"new={fingerprint.current_sha256[:12]}) -- rebuilding graph from "
            "manifest, stale graph set aside"
        )
        rebuild_forced = True
        try:
            stale_path = _phase3_graph_staleness.set_aside_stale_graph(project_dir)
            if stale_path is not None:
                log_warn(f"Phase 3: stale graph copy kept at graph/{stale_path.name}")
            discarded_overlays = _phase3_graph_staleness.discard_stale_overlays(project_dir)
            if discarded_overlays:
                log_warn(
                    "Phase 3: discarded stale graph overlay file(s) so they cannot "
                    "merge back into the rebuilt graph: "
                    + ", ".join(discarded_overlays[:8])
                )
        except Exception as exc:  # noqa: BLE001 - set-aside is forensics; the rebuild overwrites regardless
            log_warn(f"Phase 3: stale graph set-aside skipped: {type(exc).__name__}: {exc}")

    def guarded_parse_cc_output(parse_dir, project_node):
        return _parse_with_stale_stage2_guard(parse_cc_output, parse_dir, project_node)

    graph, store, origin = _phase3_graph_builder.phase_3a_build_or_resume_graph(
        project_dir,
        rebuild_forced=rebuild_forced,
        run_id=run_id,
        context=_phase3_graph_builder.Phase3GraphBuildContext(
            graph_store_factory=GraphStore,
            project_node_factory=ProjectNode,
            parse_cc_output=guarded_parse_cc_output,
            reference_collector_factory=ReferenceImageCollector,
            dirty_pipeline_phases=load_dirty_pipeline_phases,
            text_sources_newer_than_graph=_phase_3_text_sources_newer_than_graph,
            resumed_graph_missing_world_lock=_resumed_graph_missing_world_lock,
            read_onboarding_config=_project_runtime_config.read_onboarding_config,
            project_frame_budget=_project_runtime_config.project_frame_budget,
            derive_output_size_from_frame_budget=derive_output_size_from_frame_budget,
            derive_output_size_label_from_frame_budget=derive_output_size_label_from_frame_budget,
            derive_frame_range_from_budget=derive_frame_range_from_budget,
            graph_media_snapshot=_graph_media_snapshot,
            apply_graph_media_snapshot=_apply_graph_media_snapshot,
            write_parser_seed_sidecar=_write_parser_seed_sidecar,
            log_ok=log_ok,
            log_warn=log_warn,
        ),
    )

    # Surgical self-heal at the graph-build boundary: repair declaration gaps
    # that have a deterministic fix (e.g. a cast with only a base state) BEFORE
    # any contract check sees them, so a healable gap never produces a noisy
    # warning, a rebuild, or a hard stop. Both Phase-3 contract flows build
    # through here, so the heal is applied universally and idempotently.
    try:
        from pipeline.node_declaration_checks import heal_graph_node_declarations

        healed = heal_graph_node_declarations(graph)
        if healed:
            store.save(graph)
            log_ok(
                f"Phase 3 self-healed {len(healed)} declaration gap(s) surgically (origin={origin}): "
                + " | ".join(healed[:8])
            )
    except Exception as exc:  # noqa: BLE001 - heal is best-effort; never break the build
        log_warn(f"Phase 3 declaration self-heal skipped: {type(exc).__name__}: {exc}")

    # Record which manifest.md this graph was built from so the next run's
    # staleness decision is content-based, not mtime-based. Resume keeps the
    # existing (matching) fingerprint untouched — the hot checkpoint-resume
    # path performs zero writes.
    if origin != "resumed_from_disk":
        try:
            _phase3_graph_staleness.write_graph_source_fingerprint(
                project_dir,
                frame_count=len(getattr(graph, "frames", {}) or {}),
            )
        except Exception as exc:  # noqa: BLE001 - fingerprint is advisory; a miss just rebuilds once more
            log_warn(f"Phase 3: graph source fingerprint write skipped: {type(exc).__name__}: {exc}")

    return graph, store, origin


def _reconcile_scene_cast_presence(project_dir: Path) -> None:
    _phase3_postprocessing.reconcile_scene_cast_presence(project_dir)


def _run_phase_3_postprocessing(project_dir: Path) -> None:
    cfg = _require_active()
    _phase3_postprocessing.run_phase_3_postprocessing(
        project_dir,
        _phase3_postprocessing.Phase3PostprocessingContext(
            app_dir=cfg.app_dir,
            skills_dir=cfg.skills_dir,
            stream_subprocess=_stream_subprocess,
            run_project_report=cfg.run_project_report_fn,
            reconcile_scene_cast_presence=_reconcile_scene_cast_presence,
            read_manifest=read_manifest,
            write_manifest=write_manifest,
            log=log,
            log_ok=log_ok,
            log_warn=log_warn,
        ),
    )


def _ensure_phase_3_simplified_contract(project_dir: Path) -> None:
    cfg = _require_active()
    _phase3_simplified_contract.ensure_phase_3_simplified_contract(
        project_dir,
        pipeline_run_id=cfg.pipeline_run_id,
        build_or_resume_graph=_phase_3a_build_or_resume_graph,
        run_phase_3_postprocessing=_run_phase_3_postprocessing,
        log_ok=log_ok,
        log_warn=log_warn,
    )


def phase_3_graphing(dry_run: bool, phase_timers: dict[str, Any]) -> None:
    """Phase 3 -- graphing driver."""
    cfg = _require_active()

    def graph_store_factory(base: Path):
        from pipeline.graph.store import GraphStore

        return GraphStore(base)

    return run_phase_3_graph(
        Phase3GraphContext(
            project_dir=cfg.project_dir,
            phase_timers=phase_timers,
            rebuild_graph=cfg.rebuild_graph,
            run_legacy_graphing=_phase_3_graphing_legacy,
            timer_factory=Timer,
            graph_store_factory=graph_store_factory,
            text_sources_newer_than_graph=_phase_3_text_sources_newer_than_graph,
            simplified_contract_gaps=(
                _phase3_simplified_contract.phase_3_simplified_contract_gaps
            ),
            manifest_fingerprint_decision=(
                _phase3_graph_staleness.manifest_fingerprint_decision
            ),
            advance_phase=advance_phase,
            emit_substage=emit_substage,
            log=log,
            log_header=log_header,
            log_ok=log_ok,
            log_warn=log_warn,
            yellow=YELLOW,
        ),
        dry_run=dry_run,
    )


def _phase_3_graphing_legacy(dry_run: bool, phase_timers: dict[str, Any]) -> None:
    """Phase 3 -- deterministic graph construction and prompt materialization.

    Step 3a: Python parser reads the authored manifest/creative text into
             canonical NarrativeGraph nodes.
    Step 3d: Prompt assembly + materialization writes prompt nodes and graph
             projections. Legacy writer hydration, cinematic tags, continuity
             validation, and preflight gates are retired from the core path.
    """
    cfg = _require_active()
    log_header("PHASE 3 -- Graphing (Parser -> Prompt Assembly -> Materialization)")
    emit_substage(phase=3, stage="3", label="Solving the spatial scene graph")
    timer = Timer()
    phase_timers["phase_3"] = timer

    if not dry_run and not cfg.rebuild_graph:
        try:
            from pipeline.graph.store import GraphStore as _FastPathGraphStore
            _fp_store = _FastPathGraphStore(cfg.project_dir)
            _fp_fingerprint = _phase3_graph_staleness.manifest_fingerprint_decision(cfg.project_dir)
            if _fp_store.exists() and _fp_fingerprint.reason == "fingerprint_mismatch":
                # G2: the cached graph was built from a different manifest.md.
                # mtime checks below cannot be trusted (asset sync refreshes the
                # graph's mtime after the manifest re-author) — skip straight to
                # the full rebuild path.
                log_warn(
                    "Phase 3 fast-path bypassed: manifest fingerprint changed "
                    f"(old={_fp_fingerprint.recorded_sha256[:12]}, "
                    f"new={_fp_fingerprint.current_sha256[:12]}) -- cached graph "
                    "is stale; rebuilding from manifest"
                )
            elif _fp_store.exists():
                source_dirty, source_path, source_mtime, graph_mtime = _phase_3_text_sources_newer_than_graph(cfg.project_dir)
                if source_dirty:
                    source_time = datetime.fromtimestamp(source_mtime, timezone.utc).isoformat()
                    graph_time = datetime.fromtimestamp(graph_mtime, timezone.utc).isoformat() if graph_mtime else "missing"
                    log_warn(
                        "Phase 3 fast-path bypassed: Phase 2 text is newer than cached graph "
                        f"(source={source_path.relative_to(cfg.project_dir)}, "
                        f"source_mtime={source_time}, graph_mtime={graph_time})"
                    )
                else:
                    _fp_graph = _fp_store.load()
                    frames = list(_fp_graph.frames.values())
                    if frames:
                        simplified_gaps = (
                            _phase3_simplified_contract.phase_3_simplified_contract_gaps(
                                cfg.project_dir,
                                _fp_graph,
                            )
                        )
                        if simplified_gaps:
                            log_warn(
                                "Phase 3 fast-path bypassed: cached graph fails simplified "
                                "beat/frame contract — " + " | ".join(simplified_gaps[:8])
                            )
                        else:
                            emit_substage(
                                phase=3,
                                stage="3_cached",
                                label=f"Reusing your shot list ({len(frames)} shots)",
                            )
                            log_ok(
                                f"Phase 3 fast-path: graph already validated "
                                f"({len(frames)} frames, {len(_fp_graph.cast)} cast, "
                                f"{len(_fp_graph.locations)} locations). Skipping parse / "
                                "prompt assembly."
                            )
                            advance_phase(3, 4, dry_run)
                            log_ok(f"Phase 3 complete (fast-path) in {timer.elapsed_str()}")
                            return
        except Exception as _fp_exc:  # noqa: BLE001
            log_warn(
                f"Phase 3 fast-path check failed: {_fp_exc}. Falling through to full rebuild."
            )

    # ── Pre-flight: initialize graph dir ──────────────────────────────────
    if not dry_run:
        manifest = read_manifest()
        project_id = manifest.get("projectId", manifest.get("project", {}).get("id", "unknown"))
        graph_path = cfg.project_dir / "graph" / "narrative_graph.json"
        if not graph_path.exists():
            log("Initializing narrative graph directory...")
            _stream_subprocess(
                [sys.executable, str(cfg.skills_dir / "graph_init"),
                 "--project-id", str(project_id), "--project-dir", str(cfg.project_dir)],
                cwd=cfg.project_dir, label="graph_init")
            log_ok("Graph directory initialized")

    # ── Step 3a: Python parser (deterministic, <5 seconds) ────────────────
    log_header("  STEP 3a — CC Parser (deterministic)")
    t2a = Timer()
    if not dry_run:
        graph, store, origin = _phase_3a_build_or_resume_graph(
            cfg.project_dir,
            rebuild_forced=cfg.rebuild_graph,
            run_id=cfg.pipeline_run_id,
        )
        if origin != "resumed_from_disk":
            log_ok(
                f"Parser complete in {t2a.elapsed_str()} (origin={origin}): "
                f"{len(graph.frames)} frames, {len(graph.cast)} cast, "
                f"{len(graph.locations)} locations, {len(graph.props)} props, "
                f"{len(graph.edges)} edges"
            )
            try:
                from web.workspace_api import clear_pipeline_invalidations
                clear_pipeline_invalidations(cfg.project_dir, 3)
            except Exception as exc:
                log_warn(f"Could not clear Phase 3 invalidation after parser rebuild: {exc}")
        # Only STRUCTURAL gaps (graph cannot produce frames) trigger a rebuild
        # and can hard-fail. Declaration-completeness gaps are self-healed at the
        # build boundary above (cast-only-base etc.); any that remain are advisory
        # and must NOT crash the run or surface a progress-bar failure.
        structural_gaps = _phase3_simplified_contract.phase_3_structural_contract_gaps(
            cfg.project_dir,
            graph,
        )
        if structural_gaps:
            log_warn(
                "Phase 3 cached/resumed graph fails structural beat/frame contract; "
                "rebuilding from manifest before writer contracts. "
                + " | ".join(structural_gaps[:8])
            )
            graph, store, origin = _phase_3a_build_or_resume_graph(
                cfg.project_dir,
                rebuild_forced=True,
                run_id=cfg.pipeline_run_id,
            )
            store.save(graph)
            structural_gaps = _phase3_simplified_contract.phase_3_structural_contract_gaps(
                cfg.project_dir,
                graph,
            )
            if structural_gaps:
                raise RuntimeError(
                    "Phase 3 simplified graph contract failed before writer contracts: "
                    + " | ".join(structural_gaps[:12])
                )
            log_ok(
                "Phase 3 rebuilt cached graph from manifest for simplified contract "
                f"(origin={origin}, {len(graph.beats)} beat(s), {len(graph.frames)} frame(s))"
            )
        try:
            from pipeline.node_declaration_checks import graph_node_declaration_gaps

            declaration_advisories = (
                graph_node_declaration_gaps(graph) if (getattr(graph, "frames", {}) or {}) else []
            )
            if declaration_advisories:
                log_warn(
                    "Phase 3 declaration advisories (non-blocking, run continues): "
                    + " | ".join(declaration_advisories[:8])
                )
        except Exception as exc:  # noqa: BLE001 - advisory surfacing never breaks the run
            log_warn(f"Phase 3 declaration advisory surfacing skipped: {type(exc).__name__}: {exc}")
        _phase2_watchdog = store.start_auto_flush_watchdog(graph, interval_seconds=10.0)
    else:
        log("[DRY-RUN] Would run cc_parser.parse_cc_output() → NarrativeGraph", YELLOW)
        _phase2_watchdog = None

    # ── Step 3d: Prompt assembly + materialization ─────────────────────────
    log_header("  STEP 3d — Native Spatial Handoff + Prompt Materialization")
    if not dry_run:
        # Persist exact native constructs/acts first so prompt assembly can
        # attach the clean POV as reference #1. Reversing these operations is
        # the historical handoff bug measured by the benchmark.
        _run_native_spatial_handoff(cfg.project_dir, graph=graph)
        _run_phase_3_postprocessing(cfg.project_dir)
        _ensure_phase_3_simplified_contract(cfg.project_dir)
        _assert_native_prompt_handoff(cfg.project_dir)
    else:
        log("[DRY-RUN] Would run prompt assembly + materialization (_run_phase_3_postprocessing)", YELLOW)

    # ── Verification ──────────────────────────────────────────────────────
    created_files: list[Path] = []
    if not dry_run:
        base = cfg.project_dir
        verify_files("3", [base / "dialogue.json"])
        for sub in ("cast", "locations", "props"):
            d = base / sub
            if not any(d.glob("*.json")):
                log_warn(f"No JSON files found in {sub}/ — parser may not have materialized fully.")
        manifest = read_manifest()
        if not manifest.get("frames"):
            log_warn("manifest.frames[] is empty — parser may not have populated frames.")

        graph_path = base / "graph" / "narrative_graph.json"
        if graph_path.exists():
            log_ok(f"Narrative graph: {graph_path.stat().st_size // 1024}KB")
        else:
            log_warn("narrative_graph.json not found — parser may not have saved graph")

        frame_prompts = (
            list((base / "frames" / "prompts").glob("*_image.json"))
            if (base / "frames" / "prompts").exists() else []
        )
        video_prompts = (
            list((base / "video" / "prompts").glob("*_video.json"))
            if (base / "video" / "prompts").exists() else []
        )
        log_ok(f"Assembled prompts: {len(frame_prompts)} image, {len(video_prompts)} video")

        log("Files created by Phase 3:")
        for sub in ("cast", "locations", "props", "graph"):
            cfg.list_dir_files_fn(base / sub)
            created_files.extend(_pipeline_reporting.collect_files_in(base / sub))
        cfg.save_phase_report_fn(3, timer, "cc_first_pipeline",
                                 subprocess.CompletedProcess([], 0, "", ""), created_files)

        if not run_quality_gate(3, base):
            log_warn("Phase 3 quality gate FAILED — re-running postprocessing (attempt 2/2)...")
            _run_phase_3_postprocessing(cfg.project_dir)
            if not run_quality_gate(3, base):
                log_warn("Phase 3 quality gate still failing after retry — proceeding with warnings")

        log_ok("Phase 3 QA tidy removed; Phase 2 node-REP owns dialogue/background/continuity inference")

    if _phase2_watchdog is not None:
        _phase2_watchdog.stop(final_flush=True)

    advance_phase(3, 4, dry_run)
    log_ok(f"Phase 3 complete in {timer.elapsed_str()}")


__all__ = [
    "Phase3GraphContext",
    "_apply_graph_media_snapshot",
    "_ensure_phase_3_simplified_contract",
    "_graph_media_snapshot",
    "_manifest_language_frame_count",
    "_phase_3_text_source_paths",
    "_parse_with_stale_stage2_guard",
    "_phase_3_text_sources_newer_than_graph",
    "_phase_3a_build_or_resume_graph",
    "_reconcile_scene_cast_presence",
    "_resumed_graph_missing_world_lock",
    "_run_phase_3_postprocessing",
    "_run_native_spatial_handoff",
    "_assert_native_prompt_handoff",
    "_write_parser_seed_sidecar",
    "phase_3_graphing",
    "run_phase_3_graph",
    "setup_phase_3",
]
