"""Opt-in Phase 2 REP tail layer."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any, Callable


LogFn = Callable[[str], None]


async def run_phase2_rep_layer(
    project_dir: Path,
    *,
    api_key: str,
    world_lock: dict[str, Any],
    log: LogFn,
    log_ok: LogFn,
    log_warn: LogFn,
    xai_client_cls: type | None = None,
    graph_store_cls: type | None = None,
    run_entity_rep_fn: Callable[..., Any] | None = None,
    apply_entity_graph_writes_fn: Callable[..., Any] | None = None,
    referential_integrity_sweep_fn: Callable[..., Any] | None = None,
    run_frame_position_rep_fn: Callable[..., Any] | None = None,
    run_state_variant_rep_fn: Callable[..., Any] | None = None,
) -> None:
    """Run Entity-REP, Frame-Position-REP, and State-Variant-REP."""
    if xai_client_cls is None:
        from pipeline.llm.xai_client import XAIClient as xai_client_cls
    if run_entity_rep_fn is None or apply_entity_graph_writes_fn is None or referential_integrity_sweep_fn is None:
        from pipeline.graph.entity_rep import (
            apply_graph_writes,
            referential_integrity_sweep,
            run_entity_rep,
        )

        run_entity_rep_fn = run_entity_rep if run_entity_rep_fn is None else run_entity_rep_fn
        apply_entity_graph_writes_fn = (
            apply_graph_writes if apply_entity_graph_writes_fn is None else apply_entity_graph_writes_fn
        )
        referential_integrity_sweep_fn = (
            referential_integrity_sweep
            if referential_integrity_sweep_fn is None
            else referential_integrity_sweep_fn
        )
    if run_frame_position_rep_fn is None:
        from pipeline.graph.frame_position_rep import run_frame_position_rep as run_frame_position_rep_fn
    if run_state_variant_rep_fn is None:
        from pipeline.graph.state_variant_rep import run_state_variant_rep as run_state_variant_rep_fn
    if graph_store_cls is None:
        from pipeline.graph.store import GraphStore as graph_store_cls

    client = xai_client_cls(api_key=api_key)

    class XAIAdapter:
        async def generate_json(self, **kwargs: Any) -> dict[str, Any]:
            return await client.generate_json(**kwargs)

    adapter = XAIAdapter()

    async def entity_layer() -> None:
        log("Phase 2 tail - Entity-REP filler running...")
        result = await run_entity_rep_fn(
            project_dir,
            llm=adapter,
            world_lock=world_lock,
        )
        cov_after = result.get("coverage_after") or {}
        log_ok(
            "Entity-REP applied "
            f"{result.get('applied', 0)} field-writes "
            f"(cast {result.get('by_kind', {}).get('cast', 0)}, "
            f"loc {result.get('by_kind', {}).get('location', 0)}, "
            f"prop {result.get('by_kind', {}).get('prop', 0)}); "
            f"cast complete {cov_after.get('cast', {}).get('entities_complete', '?')}/"
            f"{cov_after.get('cast', {}).get('total_entities', '?')}"
        )
        graph_writes = result.get("graph_writes") or []
        if graph_writes:
            landed = apply_entity_graph_writes_fn(project_dir, graph_writes)
            log_ok(f"Entity-REP graph-direct writes: {landed} structured fields")
        if result.get("errors"):
            log_warn(f"Entity-REP per-entity errors: {len(result['errors'])}")

    async def frame_position_layer() -> None:
        log("Phase 2 tail - Frame-Position-REP filler running...")
        store = graph_store_cls(project_dir)
        if not store.graph_path.exists():
            log_warn(
                "Frame-Position-REP skipped - narrative_graph.json not yet on disk "
                "(Phase 3 will run first in this configuration)"
            )
            return
        graph_dict = json.loads(store.graph_path.read_text(encoding="utf-8"))
        result = await run_frame_position_rep_fn(
            project_dir,
            llm=adapter,
            graph_dict=graph_dict,
        )
        tmp = store.graph_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(graph_dict, indent=2), encoding="utf-8")
        os.replace(tmp, store.graph_path)
        log_ok(
            "Frame-Position-REP applied "
            f"{result.get('applied', 0)} field-writes across "
            f"{result.get('frames_filled', 0)} frames"
        )
        if result.get("errors"):
            log_warn(f"Frame-Position-REP per-frame errors: {len(result['errors'])}")

    async def state_variant_layer() -> None:
        log("Phase 2 tail - State-Variant-REP filler running...")
        store = graph_store_cls(project_dir)
        if not store.graph_path.exists():
            log_warn(
                "State-Variant-REP skipped - graph not yet on disk "
                "(will run after the next Phase-3 pass)"
            )
            return
        graph_dict = json.loads(store.graph_path.read_text(encoding="utf-8"))
        result = await run_state_variant_rep_fn(
            project_dir,
            llm=adapter,
            graph_dict=graph_dict,
            world_lock=world_lock,
        )
        cov = result.get("coverage_after") or {}
        log_ok(
            f"State-Variant-REP applied {result.get('applied', 0)} "
            f"field-writes across {result.get('variants_filled', 0)} variants; "
            f"complete {cov.get('complete', '?')}/{cov.get('total', '?')}"
        )
        if result.get("errors"):
            log_warn(f"State-Variant-REP per-variant errors: {len(result['errors'])}")

    await asyncio.gather(
        entity_layer(),
        frame_position_layer(),
        state_variant_layer(),
        return_exceptions=False,
    )

    try:
        sweep_result = referential_integrity_sweep_fn(project_dir)
        if sweep_result.get("applied"):
            log_warn(
                "Referential integrity sweep dropped "
                f"{sweep_result.get('total_dropped', 0)} hallucinated cast references"
            )
    except Exception as sweep_exc:
        log_warn(
            f"Referential integrity sweep failed: "
            f"{type(sweep_exc).__name__}: {sweep_exc}"
        )
