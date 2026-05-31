"""Phase 3 simplified graph contract checks and recovery."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import Any, Callable

from pipeline.frame_contract import frame_missing_fields
from pipeline.node_declaration_checks import (
    graph_node_declaration_gaps,
    heal_graph_node_declarations,
)


def write_parser_seed_sidecar(store: Any, graph: Any, *, log_warn: Callable[[str], None]) -> None:
    """Persist the raw parser output next to the master graph."""
    try:
        from pipeline.graph.schema import NarrativeGraph
        from pipeline.graph.store import _raw_model_data  # re-export from GraphStore module

        validated = NarrativeGraph.model_validate(_raw_model_data(graph))
        store.ensure_dirs()
        seed_path = store.graph_dir / "narrative_graph.parser_seed.json"
        fd, tmp_path = tempfile.mkstemp(
            dir=str(store.graph_dir), suffix=".tmp", prefix="graph_parser_seed_"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(validated.model_dump_json(indent=2))
            os.replace(tmp_path, str(seed_path))
        except Exception:
            try:
                Path(tmp_path).unlink(missing_ok=True)
            except OSError:
                pass
            raise
    except Exception as exc:  # pragma: no cover - best-effort debug sidecar
        log_warn(f"phase_3a_parser_seed_write_failed: {type(exc).__name__}: {exc}")


def manifest_language_frame_count(project_dir: Path) -> int:
    manifest_path = Path(project_dir) / "creative_output" / "manifest.md"
    if not manifest_path.exists():
        return 0
    try:
        text = manifest_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0
    return len(re.findall(r"^//:\s*Frames\b", text, flags=re.MULTILINE | re.IGNORECASE))


def phase_3_structural_contract_gaps(project_dir: Path, graph: Any) -> list[str]:
    """Return ONLY the structural gaps that mean the graph cannot produce frames.

    These are the legacy-shaped / broken-output gaps the Phase-3 contract exists
    to hard-stop (its docstring: "Hard-stop legacy-shaped graph output before
    Phase 4 burns media jobs"): no frames, a manifest/graph frame-count mismatch,
    empty beats or prompt-node maps, frames missing canonical fields, or no cast
    anywhere. A graph with these CANNOT be repaired by continuing, so they remain
    fatal.

    Declaration-completeness gaps (cast/sublocation/scene coherence) are returned
    separately by :func:`graph_node_declaration_gaps` and are treated as advisory
    by the contract (heal-or-warn), never as a hard stop.
    """
    frames = list((getattr(graph, "frames", {}) or {}).values())
    if not frames:
        return ["graph has no frames"]

    gaps: list[str] = []
    manifest_frame_count = manifest_language_frame_count(project_dir)
    if manifest_frame_count and manifest_frame_count != len(frames):
        gaps.append(
            f"manifest.md declares {manifest_frame_count} //:Frames block(s) but graph has {len(frames)} frame(s)"
        )

    if not (getattr(graph, "beats", {}) or {}):
        gaps.append("graph.beats is empty")
    if not (getattr(graph, "frame_prompt_nodes", {}) or {}):
        gaps.append("graph.frame_prompt_nodes is empty")
    if not (getattr(graph, "beat_prompt_nodes", {}) or {}):
        gaps.append("graph.beat_prompt_nodes is empty")

    # Per-frame field checks come from the canonical contract in
    # `pipeline.frame_contract`. Both this pipeline-side validator AND the
    # web workspace gate import from the same module so the cache fast-path
    # and the UI gate can never disagree on what "ready" means.
    missing_counts: dict[str, int] = {}
    for frame in frames:
        for field in frame_missing_fields(frame):
            missing_counts[field] = missing_counts.get(field, 0) + 1
    for field, count in missing_counts.items():
        gaps.append(f"{count}/{len(frames)} frame(s) missing {field}")

    cast_visible_count = sum(1 for frame in frames if getattr(frame, "cast_visible", None) or getattr(frame, "cast_ids", None))
    if frames and cast_visible_count == 0:
        gaps.append("all frames have empty cast_visible/cast_ids")

    return gaps


def phase_3_simplified_contract_gaps(project_dir: Path, graph: Any) -> list[str]:
    """All Phase-3 contract gaps — structural (fatal) + declaration (advisory).

    Kept as the combined surface for quality reporting and back-compat. Callers
    deciding whether to HARD-STOP must use :func:`phase_3_structural_contract_gaps`
    so a healable/advisory declaration gap never crashes the run.
    """
    gaps = phase_3_structural_contract_gaps(project_dir, graph)
    # `phase_3_structural_contract_gaps` short-circuits to ["graph has no frames"]
    # when there are no frames; declaration checks are meaningless then.
    if (getattr(graph, "frames", {}) or {}):
        gaps = list(gaps)
        gaps.extend(graph_node_declaration_gaps(graph))
    return gaps


def ensure_phase_3_simplified_contract(
    project_dir: Path,
    *,
    pipeline_run_id: str,
    build_or_resume_graph: Callable[..., tuple[Any, Any, str]],
    run_phase_3_postprocessing: Callable[[Path], None],
    log_ok: Callable[[str], None],
    log_warn: Callable[[str], None],
) -> None:
    """Hard-stop legacy-shaped graph output before Phase 4 burns media jobs.

    Only STRUCTURAL gaps (graph cannot produce frames) hard-stop. Declaration-
    completeness gaps are first surgically self-healed where possible
    (:func:`heal_graph_node_declarations`); any that remain are logged as
    non-blocking advisories and the run CONTINUES — they no longer fail the
    status / require manual intervention.
    """
    from pipeline.graph.store import GraphStore

    store = GraphStore(project_dir)
    graph = store.load()

    # Surgical self-heal first so a healable declaration gap (e.g. a cast with
    # only a base state) never trips the contract at all.
    healed = heal_graph_node_declarations(graph)
    if healed:
        store.save(graph)
        log_ok(
            f"Phase 3 self-healed {len(healed)} declaration gap(s) surgically; continuing: "
            + " | ".join(healed[:8])
        )

    structural = phase_3_structural_contract_gaps(project_dir, graph)
    if not structural:
        declaration = (
            graph_node_declaration_gaps(graph)
            if (getattr(graph, "frames", {}) or {})
            else []
        )
        if declaration:
            log_warn(
                "Phase 3 declaration advisories (non-blocking, run continues): "
                + " | ".join(declaration[:8])
            )
        log_ok(
            "Phase 3 simplified graph contract verified: "
            f"{len(graph.beats)} beat(s), {len(graph.frames)} frame(s), "
            f"{len(graph.frame_prompt_nodes)} frame prompt node(s)"
        )
        return

    log_warn(
        "Phase 3 simplified graph contract structurally incomplete; rebuilding graph from manifest before Phase 4. "
        + " | ".join(structural[:8])
    )
    rebuilt_graph, rebuilt_store, origin = build_or_resume_graph(
        project_dir,
        rebuild_forced=True,
        run_id=pipeline_run_id,
    )
    heal_graph_node_declarations(rebuilt_graph)
    rebuilt_store.save(rebuilt_graph)
    run_phase_3_postprocessing(project_dir)

    verified_graph = GraphStore(project_dir).load()
    remaining_structural = phase_3_structural_contract_gaps(project_dir, verified_graph)
    if remaining_structural:
        raise RuntimeError(
            "Phase 3 simplified graph contract did not converge after rebuild: "
            + " | ".join(remaining_structural[:12])
        )
    log_ok(
        "Phase 3 simplified graph contract healed from manifest "
        f"(origin={origin}, {len(verified_graph.beats)} beat(s), "
        f"{len(verified_graph.frames)} frame(s))"
    )
