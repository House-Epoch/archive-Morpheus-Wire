"""Let the agent re-render one node of a direct-graph-v5 project.

Morpheus could always *find* work on a v5 project and, since the read view in
``pipeline.agent.graph_read_v5``, describe it. It could not *do* it. Every
execution tool in ``pipeline.llm.project_tools`` — ``regenerate_frame_image``,
``regenerate_cast_composite``, ``regenerate_location_reference``,
``regenerate_prop_reference``, ``regenerate_video_clip`` — assembled its prompt
from the v3 ``GraphStore``, which a direct-v5 project never writes, so all five
raised ``FileNotFoundError: narrative graph not found`` before reaching a
provider. The agent proposed an edit, priced it, took approval, and then could
not execute a single pixel of it.

The fix is not to teach the v3 prompt assemblers to read v5. v5 projects are
rendered by ``pipeline.ensemble.media_runtime.EnsembleMediaRuntime``, which
already owns the current prompt stack, style lead, identity handling and spend
checks. Re-deriving any of that here would fork the renderer and guarantee the
agent's output drifted from the pipeline's. This module instead drives that
same engine, scoped to one node.

The mechanism is the dirty ledger, which is how the pipeline already expresses
"this node needs re-rendering": mark the target dirty, then run its render
operation with ``dirty_only=True``. The one thing that was missing is a
*ceiling* — ``dirty_only`` renders everything currently dirty, which for a
single-node request could mean an entire film. ``run_render_operation`` now
takes ``only``, and this module always passes it.

Two safety properties, because everything here spends real money:

1. **Never unscoped.** ``only`` is always passed, and ``_resolve_dirty_scope``
   refuses to degrade to a full render when it is set. A targeted request that
   matches nothing renders nothing.
2. **Never blind.** The target id is checked against the graph before anything
   is marked, and the dirty record is read back before the engine is built. If
   either check fails this raises instead of handing an empty scope to a
   runtime whose empty-scope behaviour is "render it all".
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.graph.v5.invalidation import mark_dirty
from pipeline.graph.v5.models import NarrativeGraphV5
from web.workspace_graph_v5 import is_direct_graph, load_graph_v5

# Render operation that rebuilds each dirty kind. The kinds absent here
# (world/story/scene/beat/act) author text rather than media: they invalidate
# downstream nodes, but nothing re-renders *them*, so a caller naming one is a
# mistake worth reporting rather than a no-op worth swallowing.
OPERATION_BY_KIND: dict[str, str] = {
    "entity": "references",
    "frame": "frames",
    "clip": "clips",
    "page": "pages",
}

# Graph node type -> dirty kind. Cast, props and locations are all one dirty
# kind ("entity"), matching how the invalidation planner and the reference
# render lane already treat them.
DIRTY_KIND_BY_NODE_TYPE: dict[str, str] = {
    "cast": "entity",
    "prop": "entity",
    "location": "entity",
    "entity": "entity",
    "frame": "frame",
    "clip": "clip",
    "page": "page",
}


class RenderBridgeError(RuntimeError):
    """A targeted v5 render could not be attempted, so nothing was spent."""


def project_is_direct_v5(project_root: Path) -> bool:
    """Does this project keep its graph in v5 (no legacy narrative_graph.json)?"""
    try:
        return is_direct_graph(load_graph_v5(project_root))
    except Exception:  # noqa: BLE001 - an unreadable v5 file is "not direct v5"
        return False


def _dirty_record_present(project_root: Path, kind: str, target_id: str) -> bool:
    payload = load_graph_v5(project_root)
    graph = NarrativeGraphV5.model_validate(payload)
    return any(
        record.kind == kind and record.target_id == target_id
        for record in graph.dirty
    )


def _known_target_ids(graph: NarrativeGraphV5, kind: str) -> set[str]:
    """Every id of this dirty kind the graph actually contains."""
    if kind == "entity":
        return (
            {member.cast_id for member in graph.cast}
            | {prop.prop_id for prop in graph.props}
            | {location.location_id for location in graph.locations}
            | {sub.location_id for sub in graph.sublocations}
        )
    if kind == "frame":
        return {frame.frame_id for frame in graph.frames}
    if kind == "clip":
        # Prefer first-class VideoClipNode ids; fall back to beat-derived keys.
        clip_ids = {clip.clip_id for clip in graph.video_clips if clip.clip_id}
        if clip_ids:
            return clip_ids
        return {f"clip_{beat.beat_id}" for beat in graph.beats}
    if kind == "page":
        return {page.page_id for page in graph.pages}
    return set()


# Media dirty kinds in cascade order (references before frames before clips).
_MEDIA_KIND_ORDER: tuple[str, ...] = ("entity", "frame", "clip", "page")


def list_dirty(project_root: Path) -> list[dict[str, Any]]:
    """Return the graph dirty ledger as plain dicts (authored file)."""
    from web.workspace_graph_v5 import load_graph_v5_authored

    payload = load_graph_v5_authored(Path(project_root))
    graph = NarrativeGraphV5.model_validate(payload)
    return [
        {
            "kind": item.kind,
            "target_id": item.target_id,
            "reason": item.reason,
            "source_id": item.source_id,
            "operation": OPERATION_BY_KIND.get(item.kind),
        }
        for item in graph.dirty
    ]


def preview_dirty_cascade(
    project_root: Path,
    *,
    kind: str,
    target_id: str,
    reason: str = "preview",
) -> list[dict[str, Any]]:
    """Plan dirty downstream of one root without writing the ledger."""
    from pipeline.graph.v5.dirty import plan_dirty

    normalized = DIRTY_KIND_BY_NODE_TYPE.get(str(kind or "").strip().lower(), str(kind or "").strip().lower())
    graph = NarrativeGraphV5.model_validate(load_graph_v5(project_root))
    records = plan_dirty(graph, kind=normalized, target_id=str(target_id), reason=reason)
    return [
        {
            "kind": item.kind,
            "target_id": item.target_id,
            "reason": item.reason,
            "source_id": item.source_id,
            "operation": OPERATION_BY_KIND.get(item.kind),
        }
        for item in records
    ]


def run_dirty_media(
    project_root: Path,
    *,
    kinds: list[str] | None = None,
    multi_frame_r2v_verified: bool = False,
    spend_grant: Any = None,
) -> dict[str, Any]:
    """Render every media-bearing dirty record in cascade order.

    Walks ``entity → frame → clip → page`` so reference plates refresh before
    stills, and stills before video. Each step uses ``dirty_only=True`` and an
    explicit ``only`` list so nothing unscoped can spend.

    ``kinds`` optionally restricts which dirty kinds run (e.g. ``["entity"]``).
    """
    root = Path(project_root)
    if not project_is_direct_v5(root):
        raise RenderBridgeError(
            "project is not direct-graph-v5; use the legacy regeneration path"
        )

    from pipeline.ensemble.media_runtime import run_render_operation
    from pipeline.ensemble.runner import EnsemblePipeline
    from web.workspace_graph_v5 import load_graph_v5_authored

    wanted = {
        DIRTY_KIND_BY_NODE_TYPE.get(str(k).strip().lower(), str(k).strip().lower())
        for k in (kinds or _MEDIA_KIND_ORDER)
    }
    wanted &= set(_MEDIA_KIND_ORDER)

    payload = load_graph_v5_authored(root)
    graph = NarrativeGraphV5.model_validate(payload)
    by_kind: dict[str, list[str]] = {k: [] for k in _MEDIA_KIND_ORDER}
    for record in graph.dirty:
        if record.kind not in wanted:
            continue
        if record.target_id not in by_kind[record.kind]:
            by_kind[record.kind].append(record.target_id)

    any_work = any(by_kind[k] for k in _MEDIA_KIND_ORDER)
    if not any_work:
        return {
            "ok": True,
            "any_work": False,
            "steps": [],
            "remaining_dirty": list_dirty(root),
        }

    pipeline = EnsemblePipeline(root)
    pipeline.load_existing()
    steps: list[dict[str, Any]] = []
    for kind in _MEDIA_KIND_ORDER:
        targets = by_kind.get(kind) or []
        if not targets:
            continue
        operation = OPERATION_BY_KIND[kind]
        report = run_render_operation(
            pipeline,
            operation,
            dirty_only=True,
            only=list(targets),
            multi_frame_r2v_verified=multi_frame_r2v_verified,
            spend_grant=spend_grant,
        )
        steps.append(
            {
                "dirty_kind": kind,
                "operation": operation,
                "targets": list(targets),
                "ok": bool(report.complete),
                "report": report.to_dict(),
            }
        )

    return {
        "ok": all(step.get("ok") for step in steps) if steps else True,
        "any_work": True,
        "steps": steps,
        "remaining_dirty": list_dirty(root),
    }


def render_target(
    project_root: Path,
    *,
    kind: str,
    target_id: str,
    reason: str = "morpheus_regenerate",
    source: str = "morpheus_execute",
    multi_frame_r2v_verified: bool = False,
    spend_grant: Any = None,
) -> dict[str, Any]:
    """Re-render exactly one v5 node through the ensemble media runtime.

    ``kind`` is a dirty kind (``entity`` / ``frame`` / ``clip`` / ``page``) or a
    node type that maps to one (``cast`` / ``prop`` / ``location``).

    ``spend_grant`` is a
    :class:`pipeline.ensemble.media_runtime.SpendGrant` carrying the ceiling an
    approved edit was quoted at. Without one the render still runs, but it can
    only proceed if an authorization already exists — so the default remains
    "the agent cannot spend on its own initiative".

    Returns the render report as a dict, with ``ok`` reflecting whether the
    operation completed. Raises :class:`RenderBridgeError` when the render
    could not be *attempted* — the distinction matters to callers, because a
    raise here guarantees no provider was called and nothing was billed.
    """
    normalized = DIRTY_KIND_BY_NODE_TYPE.get(str(kind or "").strip().lower())
    if normalized is None:
        raise RenderBridgeError(
            f"cannot render node kind {kind!r}; expected one of "
            f"{sorted(DIRTY_KIND_BY_NODE_TYPE)}"
        )
    operation = OPERATION_BY_KIND[normalized]
    target = str(target_id or "").strip()
    if not target:
        raise RenderBridgeError(f"{normalized} render requires a target id")
    if not project_is_direct_v5(project_root):
        raise RenderBridgeError(
            "project is not direct-graph-v5; use the legacy regeneration path"
        )

    # 1. Refuse an id the graph does not contain, BEFORE marking anything.
    #    `plan_dirty` does not validate ids: asked for a frame that does not
    #    exist it returns a record for it quite happily. That record can never
    #    be resolved by a render (nothing matches it) and never clears, so it
    #    would sit in the ledger permanently and make every later dirty_only
    #    run believe there is outstanding work. Verified against the planner
    #    directly, not assumed.
    graph = NarrativeGraphV5.model_validate(load_graph_v5(project_root))
    known = _known_target_ids(graph, normalized)
    if target not in known:
        raise RenderBridgeError(
            f"unknown {normalized} id {target!r} — nothing was marked dirty and "
            "no render was attempted"
        )

    # 2. Declare the node stale. The planner also records the downstream
    #    cascade (a dirty frame dirties its clip and page); those records are
    #    left standing for their own lanes and are NOT rendered here, because
    #    `only` below admits just this target.
    records = mark_dirty(
        project_root,
        kind=normalized,
        target_id=target,
        reason=reason,
        source=source,
    )

    # 3. Read the ledger back rather than trusting the return value. mark_dirty
    #    returns [] on a legacy project and on any planner fault, and an empty
    #    scope is exactly what makes a dirty_only render go wide.
    if not _dirty_record_present(project_root, normalized, target):
        raise RenderBridgeError(
            f"no dirty record was planned for {normalized}:{target} — refusing to "
            "run a render that would not be scoped to it"
        )

    from pipeline.ensemble.media_runtime import run_render_operation
    from pipeline.ensemble.runner import EnsemblePipeline

    pipeline = EnsemblePipeline(project_root)
    pipeline.load_existing()
    report = run_render_operation(
        pipeline,
        operation,
        dirty_only=True,
        only=[target],
        multi_frame_r2v_verified=multi_frame_r2v_verified,
        spend_grant=spend_grant,
    )
    payload = report.to_dict()
    payload.update(
        {
            "ok": bool(report.complete),
            "operation": operation,
            "dirty_kind": normalized,
            "target_id": target,
            "planned_records": [
                {"kind": item.kind, "target_id": item.target_id} for item in records
            ],
        }
    )
    return payload


def _locate_cast_state(graph: NarrativeGraphV5, state_id: str) -> tuple[str, str, Any]:
    want = str(state_id or "").strip()
    if not want:
        raise RenderBridgeError("state render requires a state_id")
    for age in list(getattr(graph, "ages", None) or []):
        for state in list(getattr(age, "states", None) or []):
            if str(getattr(state, "state_id", "") or "") == want:
                age_id = str(
                    getattr(age, "source_age_id", "")
                    or getattr(age, "age_id", "")
                    or "default"
                )
                return str(age.cast_id), age_id, state
    for cast in list(getattr(graph, "cast", None) or []):
        for state in list(getattr(cast, "states", None) or []):
            if str(getattr(state, "state_id", "") or "") == want:
                age_id = str(getattr(state, "age_id", "") or "default")
                return str(cast.cast_id), age_id, state
    raise RenderBridgeError(
        f"unknown state id {want!r} — nothing was marked dirty and no render was attempted"
    )


def render_cast_state(
    project_root: Path,
    state_id: str,
    *,
    force: bool = True,
    spend_grant: Any = None,
) -> dict[str, Any]:
    """Regenerate ONE cast state plate. Does not redraw the base or other states.

    A missing bridal-red plate on a cast whose base already exists is this
    call, not ``render_target(kind='cast')`` — that one forces the whole tree.
    """
    from pipeline.ensemble.media_runtime import EnsembleMediaRuntime, MediaRenderReport
    from pipeline.ensemble.runner import EnsemblePipeline

    import asyncio

    root = Path(project_root)
    pipeline = EnsemblePipeline(root)
    pipeline.load_existing()
    runtime = EnsembleMediaRuntime(pipeline, spend_grant=spend_grant)
    graph = runtime._graph()
    cast_id, age_id, _state = _locate_cast_state(graph, state_id)
    report = MediaRenderReport(operation="reference_build")
    asyncio.run(
        runtime._render_cast_state_reference(
            report,
            None,
            cast_id=cast_id,
            source_age_id=age_id,
            state_id=str(state_id).strip(),
            force=force,
        )
    )
    payload = report.to_dict()
    rel = ""
    if report.rendered:
        rel = report.rendered[-1]
    elif report.skipped:
        rel = str(report.skipped[-1]).split("#", 1)[0]
    payload.update(
        {
            "ok": bool(report.complete) or bool(rel),
            "operation": "cast_state",
            "cast_id": cast_id,
            "state_id": str(state_id).strip(),
            "age_id": age_id,
            "graph_image_path": rel,
        }
    )
    return payload


__all__ = [
    "DIRTY_KIND_BY_NODE_TYPE",
    "OPERATION_BY_KIND",
    "RenderBridgeError",
    "list_dirty",
    "preview_dirty_cascade",
    "project_is_direct_v5",
    "render_cast_state",
    "render_target",
    "run_dirty_media",
]
