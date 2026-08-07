"""Single-writer invalidation surface converging on graph-v5 ``DirtyRecords``.

The authoritative dirty ledger is ``NarrativeGraphV5.dirty`` — the only
invalidation store persisted inside the content-hash-stamped graph.  The
workspace ``pipelineInvalidations`` rows and the spatial ``dirty.json``
ledger become projections emitted from this module, never peers written
independently by producers.

Pure helpers (``merge_dirty`` / ``clear_resolved`` / ``carry_over_dirty`` /
``dirty_targets``) operate on loaded graphs; the I/O entry points
(``record_graph_dirty`` / ``mark_dirty`` / ``clear_resolved_records``) always
route through the atomic graph writer so concurrent clears re-merge instead
of blind-overwriting the stamped file.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from pipeline.graph.v5.dirty import plan_dirty
from pipeline.graph.v5.models import DirtyRecord, NarrativeGraphV5

# Workspace projection per root dirty kind: (start phase, approvals cleared).
# Extracted verbatim from the rows web.workspace_graph.patch_graph_node and
# web.sidecar_dirty_markers emitted before convergence.
_ENTITY_APPROVALS = (
    "preAssetsApprovedAt",
    "referencesApprovedAt",
    "scriptApprovedAt",
    "timelineApprovedAt",
    "videoApprovedAt",
)
_SCRIPT_APPROVALS = ("scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt")
_TIMELINE_APPROVALS = ("timelineApprovedAt", "videoApprovedAt")

WORKSPACE_PROJECTION: dict[str, tuple[int, tuple[str, ...]]] = {
    "world": (4, _ENTITY_APPROVALS),
    "story": (4, _ENTITY_APPROVALS),
    "entity": (4, _ENTITY_APPROVALS),
    "scene": (5, _SCRIPT_APPROVALS),
    "beat": (5, _SCRIPT_APPROVALS),
    "act": (5, _SCRIPT_APPROVALS),
    "frame": (5, _TIMELINE_APPROVALS),
    "clip": (6, _TIMELINE_APPROVALS),
    "page": (6, _TIMELINE_APPROVALS),
}

# Legacy pipelineInvalidations phase each dirty-scoped render operation
# consumes when degrading (empty graph.dirty but legacy rows present).
LEGACY_PHASE_BY_OPERATION: dict[str, int] = {
    "references": 4,
    "frames": 5,
    "clips": 6,
    "pages": 6,
}

# Runner phase supersession: the dirty kinds each authoring phase rebuilds.
# Records of a rebuilt kind are superseded by the rerun and clear; every
# other record carries over (e.g. an ``entity`` record survives a phase-3
# beat rerun to drive a scoped reference re-render).  ``scene``/``beat``/
# ``act`` must clear on the phase that re-authors beats or the script gate
# wedges in ``generating_script`` (web.workspace_graph_v5.direct_script_status).
REBUILT_KINDS_BY_PHASE: dict[int, frozenset[str]] = {
    1: frozenset(
        {"world", "story", "entity", "scene", "beat", "act", "frame", "clip", "page"}
    ),
    2: frozenset({"beat", "act", "frame", "clip", "page"}),
    3: frozenset({"scene", "beat", "act", "frame", "clip", "page"}),
    4: frozenset({"beat", "act", "frame", "clip", "page"}),
}

# Field hints that route a spatial projection through
# pipeline.spatial.dirty.apply_graph_edit_cascade.  Spatial dirty.json stays
# a subordinate execution ledger — its world-rebuild-requires-confirm
# semantics have no DirtyRecord vocabulary and are never flattened into one.
SPATIAL_FIELD_CASCADE: dict[str, str] = {
    "location_ids": "primary_location",
    "primary_location": "primary_location",
    "cast_ids": "cast_present",
    "cast_present": "cast_present",
    "prop_ids": "props_present",
    "props_present": "props_present",
    "camera_facing": "camera_facing",
    "shot_kind": "shot_kind",
    "visual_flow_element": "visual_flow_element",
    "rank": "rank",
}


def merge_dirty(
    graph: NarrativeGraphV5, records: Iterable[DirtyRecord]
) -> NarrativeGraphV5:
    """Merge planned records into the graph ledger keyed on (kind, target_id)."""
    merged = {(item.kind, item.target_id): item for item in graph.dirty}
    merged.update({(item.kind, item.target_id): item for item in records})
    return graph.model_copy(update={"dirty": list(merged.values())})


def plan_and_merge(
    graph: NarrativeGraphV5,
    *,
    kind: str,
    target_id: str,
    reason: str,
) -> tuple[NarrativeGraphV5, list[DirtyRecord]]:
    """Plan the minimal downstream set and merge it into the graph ledger."""
    records = plan_dirty(graph, kind=kind, target_id=target_id, reason=reason)
    return merge_dirty(graph, records), records


def clear_resolved(
    graph: NarrativeGraphV5, resolved: Iterable[tuple[str, str]]
) -> NarrativeGraphV5:
    """Remove exactly the named (kind, target_id) records, never wholesale."""
    drop = {(str(kind), str(target_id)) for kind, target_id in resolved}
    if not drop:
        return graph
    return graph.model_copy(
        update={
            "dirty": [
                item
                for item in graph.dirty
                if (item.kind, item.target_id) not in drop
            ]
        }
    )


def carry_over_dirty(
    graph: NarrativeGraphV5, rebuilt_kinds: frozenset[str]
) -> list[DirtyRecord]:
    """Records that survive a phase rerun: kinds the phase did not rebuild."""
    return [item for item in graph.dirty if item.kind not in rebuilt_kinds]


def dirty_targets(graph: NarrativeGraphV5, kind: str) -> dict[str, DirtyRecord]:
    """Read API for render scoping: dirty records of one kind by target id."""
    return {item.target_id: item for item in graph.dirty if item.kind == kind}


def emit_workspace_projection(
    project_dir: Path,
    *,
    kind: str,
    reason: str,
    source: str = "ui",
    subject_type: str = "",
    subject_id: str = "",
) -> None:
    """Project one root dirty kind into the legacy workspace phase rows."""
    phase, clear_approvals = WORKSPACE_PROJECTION.get(kind, (4, _ENTITY_APPROVALS))
    from web.workspace_state import mark_pipeline_invalidation

    mark_pipeline_invalidation(
        project_dir,
        phase,
        reason,
        source=source,
        subject_type=subject_type,
        subject_id=subject_id,
        clear_approvals=clear_approvals,
    )


def emit_spatial_projection(
    project_dir: Path,
    *,
    scene_id: str,
    field_hints: Iterable[str],
    old_value: Any = None,
    new_value: Any = None,
    frame_ids: tuple[str, ...] = (),
) -> None:
    """Delegate location/cast/camera field edits to the spatial cascade."""
    from pipeline.spatial.dirty import apply_graph_edit_cascade

    for hint in field_hints:
        field = SPATIAL_FIELD_CASCADE.get(str(hint))
        if field is None:
            continue
        apply_graph_edit_cascade(
            project_dir,
            beat_id=scene_id,
            field=field,
            old_value=old_value,
            new_value=new_value,
            frame_ids=list(frame_ids) or None,
        )


def _load_direct(project_dir: Path) -> NarrativeGraphV5 | None:
    """The AUTHORED graph. This module reads to write, so it must not resolve.

    Every writer here — record_graph_dirty, clear_resolved_records,
    clear_legacy_rows — loads through this and saves the result. Loading the
    resolved graph would write an agent's inject into the authored node as a
    side effect of marking something dirty, and the override would stop being
    an override: the base would have absorbed it, silently, from a call that
    was only ever meant to touch the dirty ledger.

    Caught by a batch-edit test, which marked dirty after injecting and found
    the authored location renamed underneath it.
    """
    from web.workspace_graph_v5 import is_direct_graph, load_graph_v5_authored

    payload = load_graph_v5_authored(Path(project_dir))
    if not is_direct_graph(payload):
        return None
    return NarrativeGraphV5.model_validate(payload)


def _atomic_write(project_dir: Path, graph: NarrativeGraphV5) -> NarrativeGraphV5:
    from web.workspace_graph_v5 import _write_graph_v5

    return _write_graph_v5(Path(project_dir), graph)


def record_graph_dirty(
    project_dir: Path,
    *,
    kind: str,
    target_id: str,
    reason: str,
) -> list[DirtyRecord]:
    """Plan + merge + atomically save dirty records; no projections emitted.

    No-op (empty list) for legacy manifest projects or unknown targets so
    sidecar markers can call it unconditionally.
    """
    graph = _load_direct(project_dir)
    if graph is None:
        return []
    try:
        updated, records = plan_and_merge(
            graph, kind=kind, target_id=target_id, reason=reason
        )
    except (KeyError, ValueError):
        return []
    if not records:
        return []
    _atomic_write(project_dir, updated)
    return records


def mark_dirty(
    project_dir: Path,
    *,
    kind: str,
    target_id: str,
    reason: str,
    source: str = "ui",
    subject_type: str = "",
    subject_id: str = "",
    field_hints: tuple[str, ...] = (),
) -> list[DirtyRecord]:
    """Single choke point: record graph dirty, then emit both projections."""
    records = record_graph_dirty(
        project_dir, kind=kind, target_id=target_id, reason=reason
    )
    if not records:
        return []
    emit_workspace_projection(
        project_dir,
        kind=kind,
        reason=reason,
        source=source,
        subject_type=subject_type or kind,
        subject_id=subject_id or target_id,
    )
    if field_hints:
        emit_spatial_projection(
            project_dir,
            scene_id=target_id,
            field_hints=field_hints,
        )
    return records


def clear_resolved_records(
    project_dir: Path, resolved: Iterable[tuple[str, str]]
) -> bool:
    """Load-fresh + remove exactly the named records + atomic re-save.

    The read-modify-write goes through the same atomic writer as every
    producer so a concurrent ``mark_dirty`` is re-merged, never clobbered.
    """
    pairs = list(resolved)
    if not pairs:
        return False
    graph = _load_direct(project_dir)
    if graph is None:
        return False
    updated = clear_resolved(graph, pairs)
    if len(updated.dirty) == len(graph.dirty):
        return False
    _atomic_write(project_dir, updated)
    return True


def legacy_rows_present(project_dir: Path, operation: str) -> bool:
    """Degrade rule: does the project carry a legacy row for this render op?

    True when the project has the matching ``pipelineInvalidations`` phase
    row.  Combined with an empty ``graph.dirty``, a ``dirty_only`` render
    degrades to the full-operation behavior — no guessing coarse rows into
    fake node records, no double-render.
    """
    phase = LEGACY_PHASE_BY_OPERATION.get(operation)
    if phase is None:
        return False
    from web.workspace_state import load_pipeline_invalidations

    return f"phase_{phase}" in load_pipeline_invalidations(Path(project_dir))


def clear_legacy_rows(project_dir: Path, operation: str) -> None:
    """Clear the single legacy phase row a completed render op consumed."""
    phase = LEGACY_PHASE_BY_OPERATION.get(operation)
    if phase is None:
        return
    from web.workspace_state import clear_pipeline_invalidations

    clear_pipeline_invalidations(Path(project_dir), phase)


__all__ = [
    "LEGACY_PHASE_BY_OPERATION",
    "REBUILT_KINDS_BY_PHASE",
    "SPATIAL_FIELD_CASCADE",
    "WORKSPACE_PROJECTION",
    "carry_over_dirty",
    "clear_legacy_rows",
    "clear_resolved",
    "clear_resolved_records",
    "dirty_targets",
    "emit_spatial_projection",
    "emit_workspace_projection",
    "legacy_rows_present",
    "mark_dirty",
    "merge_dirty",
    "plan_and_merge",
    "record_graph_dirty",
]
