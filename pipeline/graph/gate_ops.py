"""S5 — Beat-gate typed ops + dirty footprints.

Structural edits on the claim-mode graph (outline gate). Each op returns a
result with ``dirty_ledger_keys`` and optional re-projection. Callers run
``apply_gate_op`` then ``execute_dirty_reenrich`` to re-fill only the footprint.

Temporal state is beat-id-anchored: insert/reorder never ordinal-shifts
downstream enrichment slots.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Sequence

from pipeline.graph.field_enrichment import mark_fields_dirty, reenrich_dirty
from pipeline.graph.schema import BeatNode, CastNode, FrameNode, LocationNode, PropNode, StorySpine
from pipeline.graph.schema_support import Provenance
from pipeline.graph.story_projection import project_story
from pipeline.graph.thread_synthesis import materialize_presence


# Narrative beat fields (not enrichment ledger slots)
BEAT_NARRATIVE_FIELDS = frozenset(
    {
        "title",
        "beat_intent",
        "scene_intent",
        "entry_state",
        "exit_state",
        "arc_position",
        "what_happens",
        "line",
        "kind_hint",
        "time_of_day",
        "primary_location",
        "dialogue_gist",
        "has_dialogue",
    }
)

# Entity fields that dirty enrichment ledger
ENTITY_ENRICH_FIELDS = {
    "cast": ("summary", "appearance"),
    "location": ("description", "appearance"),
    "prop": ("description", "appearance", "use"),
}


@dataclass
class GateOpResult:
    op: str
    ok: bool = True
    message: str = ""
    dirty_ledger_keys: list[str] = field(default_factory=list)
    dirty_beats: list[str] = field(default_factory=list)
    reproject: bool = False
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": self.op,
            "ok": self.ok,
            "message": self.message,
            "dirtyLedgerKeys": list(self.dirty_ledger_keys),
            "dirtyBeats": list(self.dirty_beats),
            "reproject": self.reproject,
            "details": dict(self.details),
        }


def _prov() -> Provenance:
    return Provenance(source_prose_chunk="(gate_op)", generated_by="gate_ops")


def _ledger(graph: Any) -> dict[str, str]:
    if getattr(graph, "enrichment_ledger", None) is None:
        graph.enrichment_ledger = {}
    return graph.enrichment_ledger


def _mark(graph: Any, keys: Sequence[str]) -> list[str]:
    keys = [str(k) for k in keys if k]
    if keys:
        mark_fields_dirty(graph, keys)
    return list(keys)


def _entity_ledger_keys(kind: str, entity_id: str, field_name: str = "") -> list[str]:
    prefix = {"cast": "cast", "location": "loc", "prop": "prop"}.get(kind, kind)
    if field_name:
        # map appearance → summary for cast enrich slots we actually use
        if kind == "cast" and field_name in ("appearance", "wardrobe", "summary"):
            return [f"cast.{entity_id}.summary", f"cast.{entity_id}.appearance"]
        if kind == "location":
            return [f"loc.{entity_id}.{field_name}"]
        if kind == "prop":
            return [f"prop.{entity_id}.{field_name}"]
        return [f"{prefix}.{entity_id}.{field_name}"]
    fields = ENTITY_ENRICH_FIELDS.get(kind, ())
    out: list[str] = []
    for f in fields:
        if kind == "cast":
            out.append(f"cast.{entity_id}.{f if f != 'appearance' else 'summary'}")
            out.append(f"cast.{entity_id}.appearance")
        elif kind == "location":
            out.append(f"loc.{entity_id}.{f}")
        elif kind == "prop":
            out.append(f"prop.{entity_id}.{f}")
    # dedupe
    seen: set[str] = set()
    uniq: list[str] = []
    for k in out:
        if k not in seen:
            seen.add(k)
            uniq.append(k)
    return uniq


def _rebuild_presence(graph: Any) -> None:
    """Rebuild presence rows from current beats (cast/props/location)."""
    rows: list[dict[str, Any]] = []
    order = list(getattr(graph, "beat_order", None) or getattr(graph, "beats", {}).keys())
    beats = getattr(graph, "beats", {}) or {}
    for bid in order:
        beat = beats.get(bid)
        if beat is None:
            continue
        for cid in getattr(beat, "cast_present", None) or []:
            rows.append({"beat_id": bid, "entity_id": cid, "role_hint": "cast", "intensity": 1.0})
        for pid in getattr(beat, "props_present", None) or []:
            rows.append({"beat_id": bid, "entity_id": pid, "role_hint": "prop", "intensity": 0.8})
        loc = getattr(beat, "primary_location", None) or ""
        if loc:
            rows.append({"beat_id": bid, "entity_id": loc, "role_hint": "location", "intensity": 1.0})
    graph.beat_entity_presence = rows


def reproject_story(graph: Any) -> list[dict[str, Any]]:
    """Re-run story projection; store findings on graph."""
    beats_map = getattr(graph, "beats", {}) or {}
    order = list(getattr(graph, "beat_order", None) or beats_map.keys())
    rows = []
    for bid in order:
        b = beats_map.get(bid)
        if b is None:
            continue
        rows.append(
            {
                "id": bid,
                "entry_state": getattr(b, "entry_state", "") or "",
                "exit_state": getattr(b, "exit_state", "") or "",
                "beat_intent": getattr(b, "beat_intent", "") or "",
                "title": getattr(b, "title", "") or "",
            }
        )
    threads = list(getattr(graph, "narrative_threads", None) or [])
    presence = list(getattr(graph, "beat_entity_presence", None) or [])
    findings = project_story(beats=rows, threads=threads, presence=presence)
    graph.story_projection_findings = findings
    return findings


def edit_beat_field(
    graph: Any,
    beat_id: str,
    field: str,
    value: Any,
    *,
    project_dir: Any = None,
) -> GateOpResult:
    """Edit one narrative field on a beat; dirty recipe-dependent enrich slots."""
    beats = getattr(graph, "beats", {}) or {}
    beat = beats.get(beat_id)
    if beat is None:
        return GateOpResult(op="edit_beat_field", ok=False, message=f"unknown beat {beat_id}")
    fname = str(field or "").strip()
    if not fname:
        return GateOpResult(op="edit_beat_field", ok=False, message="field required")

    def _spatial_cascade(old_value: Any, new_value: Any) -> dict[str, Any]:
        if project_dir is None:
            return {}
        try:
            from pipeline.spatial.dirty import apply_graph_edit_cascade

            world_v = ""
            meta = getattr(graph, "claim_meta", None) or {}
            if isinstance(meta, dict):
                world_v = str(meta.get("mapcog_world_version") or meta.get("world_version") or "")
            proj = getattr(graph, "project", None)
            if not world_v and proj is not None:
                world_v = str(getattr(proj, "mapcog_world_version", "") or "")
            return apply_graph_edit_cascade(
                project_dir,
                beat_id=beat_id,
                field=fname,
                old_value=old_value,
                new_value=new_value,
                world_version=world_v,
            )
        except Exception:  # noqa: BLE001
            return {}

    if fname in ("cast_present", "props_present"):
        old = list(getattr(beat, fname, None) or [])
        setattr(beat, fname, list(value or []))
        _rebuild_presence(graph)
        spatial = _spatial_cascade(old, list(value or [])) if fname == "cast_present" else {}
        result = GateOpResult(
            op="edit_beat_field",
            message=f"set {beat_id}.{fname}",
            dirty_beats=[beat_id],
            reproject=True,
            details={"field": fname, "spatialDirty": spatial},
        )
        reproject_story(graph)
        return result

    if fname == "primary_location":
        old_loc = str(getattr(beat, "primary_location", "") or "")
        setattr(beat, fname, str(value or ""))
        _rebuild_presence(graph)
        spatial = _spatial_cascade(old_loc, str(value or ""))
        reproject_story(graph)
        return GateOpResult(
            op="edit_beat_field",
            message=f"set {beat_id}.primary_location",
            dirty_beats=[beat_id],
            reproject=True,
            details={"field": fname, "spatialDirty": spatial},
        )

    if not hasattr(beat, fname) and fname not in BEAT_NARRATIVE_FIELDS:
        return GateOpResult(op="edit_beat_field", ok=False, message=f"unsupported field {fname}")

    if hasattr(beat, fname):
        setattr(beat, fname, value)
    # Mirror scene_intent ↔ beat_intent
    if fname == "beat_intent" and hasattr(beat, "scene_intent"):
        beat.scene_intent = str(value or "")
    if fname == "scene_intent" and hasattr(beat, "beat_intent"):
        beat.beat_intent = str(value or "")

    dirty = []
    # Narrative-only: no enrich dirty unless field is enrichable (beats rarely are in S4)
    if fname in ("what_happens", "line"):
        # optional polish slots if ever registered
        pass

    reproject = fname in ("entry_state", "exit_state", "beat_intent", "arc_position")
    if reproject:
        reproject_story(graph)

    return GateOpResult(
        op="edit_beat_field",
        message=f"set {beat_id}.{fname}",
        dirty_ledger_keys=dirty,
        dirty_beats=[beat_id],
        reproject=reproject,
        details={"field": fname, "valuePreview": str(value)[:80]},
    )


def edit_spine(graph: Any, field: str, value: Any) -> GateOpResult:
    """Edit story_spine field; flag arc_position reconciliation if arc changed."""
    fname = str(field or "").strip()
    spine = getattr(graph, "story_spine", None)
    if spine is None:
        graph.story_spine = StorySpine()
        spine = graph.story_spine
    if fname not in ("logline", "arc", "throughline"):
        return GateOpResult(op="edit_spine", ok=False, message=f"unsupported spine field {fname}")

    if fname == "arc":
        if isinstance(value, str):
            arc = [value] if value.strip() else []
        else:
            arc = [str(a).strip() for a in (value or []) if str(a).strip()]
        spine.arc = arc
        dirty_beats = list(getattr(graph, "beat_order", None) or getattr(graph, "beats", {}).keys())
        # Flag reconciliation: store note on claim_meta
        meta = getattr(graph, "claim_meta", None)
        if not isinstance(meta, dict):
            graph.claim_meta = {}
            meta = graph.claim_meta
        meta["arc_position_reconcile"] = True
        reproject_story(graph)
        return GateOpResult(
            op="edit_spine",
            message="updated spine.arc; arc_position reconciliation flagged",
            dirty_beats=list(dirty_beats),
            reproject=True,
            details={"field": "arc", "arcLen": len(arc)},
        )

    setattr(spine, fname, str(value or ""))
    # Mirror on project if present
    project = getattr(graph, "project", None)
    if project is not None and getattr(project, "story_spine", None) is not None:
        setattr(project.story_spine, fname, str(value or ""))
    reproject_story(graph)
    return GateOpResult(
        op="edit_spine",
        message=f"updated spine.{fname}",
        reproject=True,
        details={"field": fname},
    )


def edit_thread(
    graph: Any,
    thread_id: str,
    *,
    name: Optional[str] = None,
    description: Optional[str] = None,
    beat_tags: Optional[Sequence[Mapping[str, Any]]] = None,
) -> GateOpResult:
    threads = list(getattr(graph, "narrative_threads", None) or [])
    found = None
    for th in threads:
        if str(th.get("thread_id") or "") == thread_id:
            found = th
            break
    if found is None:
        found = {
            "thread_id": thread_id,
            "name": name or thread_id,
            "description": description or "",
            "narrative_type": "story_narrative",
            "is_main_plot": False,
            "related_entity_ids": [],
            "beat_tags": [],
        }
        threads.append(found)
    if name is not None:
        found["name"] = name
    if description is not None:
        found["description"] = description
    if beat_tags is not None:
        found["beat_tags"] = [dict(t) for t in beat_tags]
    graph.narrative_threads = threads
    findings = reproject_story(graph)
    dirty_beats = [
        str(t.get("beat_id") or "")
        for t in (found.get("beat_tags") or [])
        if t.get("beat_id")
    ]
    return GateOpResult(
        op="edit_thread",
        message=f"updated thread {thread_id}",
        dirty_beats=dirty_beats,
        reproject=True,
        details={"findings": len(findings)},
    )


def retag_beat_thread(
    graph: Any,
    beat_id: str,
    thread_id: str,
    *,
    intensity: float = 0.5,
    remove: bool = False,
) -> GateOpResult:
    threads = list(getattr(graph, "narrative_threads", None) or [])
    th = None
    for t in threads:
        if str(t.get("thread_id") or "") == thread_id:
            th = t
            break
    if th is None:
        return GateOpResult(op="retag_beat_thread", ok=False, message=f"unknown thread {thread_id}")
    tags = [dict(x) for x in (th.get("beat_tags") or [])]
    tags = [x for x in tags if str(x.get("beat_id") or "") != beat_id]
    if not remove:
        tags.append({"beat_id": beat_id, "intensity": float(intensity)})
    th["beat_tags"] = tags
    graph.narrative_threads = threads
    reproject_story(graph)
    return GateOpResult(
        op="retag_beat_thread",
        message=f"{'removed' if remove else 'tagged'} {beat_id} on {thread_id}",
        dirty_beats=[beat_id],
        reproject=True,
    )


def add_beat(
    graph: Any,
    after_beat_id: str,
    seed: Optional[Mapping[str, Any]] = None,
) -> GateOpResult:
    """Insert a beat after ``after_beat_id`` (or at start if empty)."""
    seed = dict(seed or {})
    order = list(getattr(graph, "beat_order", None) or getattr(graph, "beats", {}).keys())
    beats = getattr(graph, "beats", {})
    if not isinstance(beats, dict):
        return GateOpResult(op="add_beat", ok=False, message="no beats registry")

    new_id = str(seed.get("beat_id") or seed.get("id") or "").strip()
    if not new_id:
        n = 1
        while f"beat_{n:03d}" in beats or f"beat_{n:03d}" in order:
            n += 1
        new_id = f"beat_{n:03d}"
    if new_id in beats:
        return GateOpResult(op="add_beat", ok=False, message=f"beat {new_id} exists")

    # Neighbor for entry/exit seed
    idx = order.index(after_beat_id) if after_beat_id in order else -1
    if idx >= 0:
        prev_id = order[idx]
        next_id = order[idx + 1] if idx + 1 < len(order) else ""
    else:
        prev_id = ""
        next_id = order[0] if order else ""

    prev_exit = ""
    if prev_id and prev_id in beats:
        prev_exit = str(getattr(beats[prev_id], "exit_state", "") or "")
    next_entry = ""
    if next_id and next_id in beats:
        next_entry = str(getattr(beats[next_id], "entry_state", "") or "")

    entry = str(seed.get("entry_state") or prev_exit or "")
    exit_s = str(seed.get("exit_state") or next_entry or "")

    # Default camera shell
    fid = f"{new_id}__f001"
    frame = FrameNode(
        frame_id=fid,
        scene_id=new_id,
        parent_beat_id=new_id,
        sequence_index=len(getattr(graph, "frame_order", None) or []),
        narrative_beat=str(seed.get("line") or seed.get("what_happens") or seed.get("title") or ""),
        rank=1,
        is_hero_camera=True,
        include_in_video=True,
        provenance=_prov(),
    )
    graph.frames[fid] = frame
    fo = list(getattr(graph, "frame_order", None) or [])
    fo.append(fid)
    graph.frame_order = fo

    beat = BeatNode(
        beat_id=new_id,
        node_kind="scene",
        title=str(seed.get("title") or new_id),
        beat_intent=str(seed.get("beat_intent") or ""),
        scene_intent=str(seed.get("beat_intent") or ""),
        entry_state=entry,
        exit_state=exit_s,
        what_happens=str(seed.get("what_happens") or ""),
        line=str(seed.get("line") or seed.get("what_happens") or ""),
        cast_present=list(seed.get("cast_present") or []),
        props_present=list(seed.get("props_present") or []),
        primary_location=str(seed.get("primary_location") or ""),
        frame_ids=[fid],
        provenance=_prov(),
    )
    beats[new_id] = beat
    if idx >= 0:
        order.insert(idx + 1, new_id)
    else:
        order.insert(0, new_id)
    graph.beat_order = order
    _rebuild_presence(graph)
    reproject_story(graph)
    dirty_beats = [b for b in (prev_id, new_id, next_id) if b]
    return GateOpResult(
        op="add_beat",
        message=f"added {new_id} after {after_beat_id or '(start)'}",
        dirty_beats=dirty_beats,
        reproject=True,
        details={"beatId": new_id, "frameId": fid},
    )


def remove_beat(graph: Any, beat_id: str) -> GateOpResult:
    beats = getattr(graph, "beats", {}) or {}
    if beat_id not in beats:
        return GateOpResult(op="remove_beat", ok=False, message=f"unknown beat {beat_id}")
    order = list(getattr(graph, "beat_order", None) or beats.keys())
    idx = order.index(beat_id) if beat_id in order else -1
    prev_id = order[idx - 1] if idx > 0 else ""
    next_id = order[idx + 1] if 0 <= idx < len(order) - 1 else ""

    beat = beats.pop(beat_id)
    frame_ids = list(getattr(beat, "frame_ids", None) or [])
    frames = getattr(graph, "frames", {}) or {}
    for fid in frame_ids:
        frames.pop(fid, None)
    graph.frame_order = [f for f in (getattr(graph, "frame_order", None) or []) if f not in frame_ids]
    graph.beat_order = [b for b in order if b != beat_id]
    # Presence / threads clean
    graph.beat_entity_presence = [
        r
        for r in (getattr(graph, "beat_entity_presence", None) or [])
        if str(r.get("beat_id") or "") != beat_id
    ]
    threads = list(getattr(graph, "narrative_threads", None) or [])
    for th in threads:
        tags = [t for t in (th.get("beat_tags") or []) if str(t.get("beat_id") or "") != beat_id]
        th["beat_tags"] = tags
    graph.narrative_threads = threads
    _rebuild_presence(graph)
    reproject_story(graph)
    return GateOpResult(
        op="remove_beat",
        message=f"removed {beat_id}",
        dirty_beats=[b for b in (prev_id, next_id) if b],
        reproject=True,
        details={"removedFrames": frame_ids},
    )


def reorder_beats(graph: Any, new_order: Sequence[str]) -> GateOpResult:
    beats = getattr(graph, "beats", {}) or {}
    order = [str(b) for b in new_order if str(b) in beats]
    # append any missing
    for bid in getattr(graph, "beat_order", None) or beats.keys():
        if bid not in order:
            order.append(bid)
    graph.beat_order = order
    reproject_story(graph)
    return GateOpResult(
        op="reorder_beats",
        message=f"reordered {len(order)} beats",
        dirty_beats=list(order),
        reproject=True,
        details={"order": order},
    )


def resize_frames(graph: Any, beat_id: str, n: int) -> GateOpResult:
    """Ensure beat has exactly n camera shells (hero rank=1)."""
    beats = getattr(graph, "beats", {}) or {}
    beat = beats.get(beat_id)
    if beat is None:
        return GateOpResult(op="resize_frames", ok=False, message=f"unknown beat {beat_id}")
    n = max(1, min(int(n), 8))
    frames = getattr(graph, "frames", {}) or {}
    existing = list(getattr(beat, "frame_ids", None) or [])
    # Drop extras
    while len(existing) > n:
        fid = existing.pop()
        frames.pop(fid, None)
    # Add shells
    while len(existing) < n:
        local = len(existing) + 1
        fid = f"{beat_id}__f{local:03d}"
        if fid in frames:
            fid = f"{beat_id}__f{local:03d}_x"
        frames[fid] = FrameNode(
            frame_id=fid,
            scene_id=beat_id,
            parent_beat_id=beat_id,
            sequence_index=len(getattr(graph, "frame_order", None) or []),
            rank=1 if local == 1 else local,
            is_hero_camera=(local == 1),
            include_in_video=(local == 1),
            provenance=_prov(),
        )
        existing.append(fid)
    beat.frame_ids = existing
    # Rebuild frame_order from beat_order
    fo: list[str] = []
    for bid in getattr(graph, "beat_order", None) or beats.keys():
        b = beats.get(bid)
        if b is not None:
            fo.extend(list(getattr(b, "frame_ids", None) or []))
    graph.frame_order = fo
    return GateOpResult(
        op="resize_frames",
        message=f"beat {beat_id} now has {n} frames",
        dirty_beats=[beat_id],
        details={"frameIds": existing},
    )


def edit_frame_bullet(
    graph: Any,
    beat_id: str,
    local_index: int,
    *,
    line: Optional[str] = None,
    kind_hint: Optional[str] = None,
) -> GateOpResult:
    beats = getattr(graph, "beats", {}) or {}
    beat = beats.get(beat_id)
    if beat is None:
        return GateOpResult(op="edit_frame_bullet", ok=False, message=f"unknown beat {beat_id}")
    fids = list(getattr(beat, "frame_ids", None) or [])
    if local_index < 1 or local_index > len(fids):
        return GateOpResult(op="edit_frame_bullet", ok=False, message="local_index out of range")
    fid = fids[local_index - 1]
    fr = (getattr(graph, "frames", {}) or {}).get(fid)
    if fr is None:
        return GateOpResult(op="edit_frame_bullet", ok=False, message=f"missing frame {fid}")
    if line is not None:
        fr.narrative_beat = str(line)
    if kind_hint is not None:
        fr.visual_flow_element = str(kind_hint)
    return GateOpResult(
        op="edit_frame_bullet",
        message=f"updated bullet {beat_id}#{local_index}",
        dirty_beats=[beat_id],
        details={"frameId": fid},
    )


def edit_entity(graph: Any, entity_id: str, field: str, value: Any) -> GateOpResult:
    """Edit entity structural/enrich field; dirty recipe dependents."""
    eid = str(entity_id or "").strip()
    fname = str(field or "").strip()
    kind = ""
    node = None
    if eid in (getattr(graph, "cast", None) or {}):
        kind, node = "cast", graph.cast[eid]
    elif eid in (getattr(graph, "locations", None) or {}):
        kind, node = "location", graph.locations[eid]
    elif eid in (getattr(graph, "props", None) or {}):
        kind, node = "prop", graph.props[eid]
    else:
        return GateOpResult(op="edit_entity", ok=False, message=f"unknown entity {eid}")

    if hasattr(node, fname):
        setattr(node, fname, value)
    elif fname in ("display_name", "name"):
        if hasattr(node, "display_name"):
            node.display_name = str(value or "")
        if hasattr(node, "name"):
            node.name = str(value or "")
    else:
        return GateOpResult(op="edit_entity", ok=False, message=f"unsupported field {fname}")

    dirty = _entity_ledger_keys(kind, eid, fname)
    # If structural name change, dirty all enrich fields
    if fname in ("display_name", "name", "age"):
        dirty = _entity_ledger_keys(kind, eid)
    _mark(graph, dirty)
    return GateOpResult(
        op="edit_entity",
        message=f"set {eid}.{fname}",
        dirty_ledger_keys=dirty,
        details={"entityId": eid, "kind": kind, "field": fname},
    )


def add_entity(
    graph: Any,
    kind: str,
    seed: Mapping[str, Any],
) -> GateOpResult:
    kind = str(kind or "").strip().lower()
    seed = dict(seed or {})
    eid = str(seed.get("id") or seed.get("entity_id") or "").strip()
    name = str(seed.get("display_name") or seed.get("name") or eid).strip()
    if not eid:
        return GateOpResult(op="add_entity", ok=False, message="id required")
    if kind == "cast":
        if eid in graph.cast:
            return GateOpResult(op="add_entity", ok=False, message="exists")
        graph.cast[eid] = CastNode(
            cast_id=eid, name=name, display_name=name, provenance=_prov()
        )
    elif kind == "location":
        if eid in graph.locations:
            return GateOpResult(op="add_entity", ok=False, message="exists")
        graph.locations[eid] = LocationNode(
            location_id=eid, name=name, provenance=_prov()
        )
    elif kind == "prop":
        if eid in graph.props:
            return GateOpResult(op="add_entity", ok=False, message="exists")
        graph.props[eid] = PropNode(prop_id=eid, name=name, provenance=_prov())
    else:
        return GateOpResult(op="add_entity", ok=False, message=f"bad kind {kind}")
    dirty = _entity_ledger_keys(kind, eid)
    _mark(graph, dirty)
    # also set pending for new
    for k in dirty:
        _ledger(graph)[k] = "pending"
    return GateOpResult(
        op="add_entity",
        message=f"added {kind} {eid}",
        dirty_ledger_keys=dirty,
        details={"entityId": eid, "kind": kind},
    )


def raw_write(graph: Any, path: str, value: Any) -> GateOpResult:
    """Escape hatch: dotted path write; dirties full entity/beat subtree."""
    path = str(path or "").strip().strip(".")
    parts = path.split(".")
    if not parts:
        return GateOpResult(op="raw_write", ok=False, message="path required")
    dirty: list[str] = []
    dirty_beats: list[str] = []

    if parts[0] == "story_spine" and len(parts) >= 2:
        return edit_spine(graph, parts[1], value)
    if parts[0] == "beats" and len(parts) >= 3:
        return edit_beat_field(graph, parts[1], parts[2], value)
    if parts[0] in ("cast", "locations", "props") and len(parts) >= 3:
        kind = {"cast": "cast", "locations": "location", "props": "prop"}[parts[0]]
        return edit_entity(graph, parts[1], parts[2], value)

    # Full subtree dirty for unknown deep writes
    if parts[0] == "cast" and len(parts) >= 2:
        dirty = _entity_ledger_keys("cast", parts[1])
    elif parts[0] == "locations" and len(parts) >= 2:
        dirty = _entity_ledger_keys("location", parts[1])
    elif parts[0] == "props" and len(parts) >= 2:
        dirty = _entity_ledger_keys("prop", parts[1])
    elif parts[0] == "beats" and len(parts) >= 2:
        dirty_beats = [parts[1]]
    _mark(graph, dirty)
    return GateOpResult(
        op="raw_write",
        ok=True,
        message=f"raw_write {path} (subtree dirty)",
        dirty_ledger_keys=dirty,
        dirty_beats=dirty_beats,
        details={"path": path},
    )


OPS = {
    "edit_beat_field": lambda g, **kw: edit_beat_field(
        g,
        kw["beat_id"],
        kw["field"],
        kw.get("value"),
        project_dir=kw.get("project_dir"),
    ),
    "edit_spine": lambda g, **kw: edit_spine(g, kw["field"], kw.get("value")),
    "edit_thread": lambda g, **kw: edit_thread(
        g,
        kw["thread_id"],
        name=kw.get("name"),
        description=kw.get("description"),
        beat_tags=kw.get("beat_tags"),
    ),
    "retag_beat_thread": lambda g, **kw: retag_beat_thread(
        g,
        kw["beat_id"],
        kw["thread_id"],
        intensity=float(kw.get("intensity") or 0.5),
        remove=bool(kw.get("remove")),
    ),
    "add_beat": lambda g, **kw: add_beat(g, kw.get("after") or kw.get("after_beat_id") or "", kw.get("seed")),
    "remove_beat": lambda g, **kw: remove_beat(g, kw["beat_id"]),
    "reorder_beats": lambda g, **kw: reorder_beats(g, kw.get("order") or []),
    "resize_frames": lambda g, **kw: resize_frames(g, kw["beat_id"], int(kw.get("n") or 1)),
    "edit_frame_bullet": lambda g, **kw: edit_frame_bullet(
        g,
        kw["beat_id"],
        int(kw.get("local_index") or 1),
        line=kw.get("line"),
        kind_hint=kw.get("kind_hint"),
    ),
    "edit_entity": lambda g, **kw: edit_entity(
        g, kw["entity_id"], kw["field"], kw.get("value")
    ),
    "add_entity": lambda g, **kw: add_entity(g, kw["kind"], kw.get("seed") or {}),
    "raw_write": lambda g, **kw: raw_write(g, kw["path"], kw.get("value")),
}


def apply_gate_op(graph: Any, op: str, **kwargs: Any) -> GateOpResult:
    """Dispatch a typed gate op by name."""
    fn = OPS.get(str(op or "").strip())
    if fn is None:
        return GateOpResult(op=str(op), ok=False, message=f"unknown op {op}")
    try:
        return fn(graph, **kwargs)
    except TypeError as exc:
        return GateOpResult(op=str(op), ok=False, message=f"bad args: {exc}")
    except Exception as exc:  # noqa: BLE001
        return GateOpResult(op=str(op), ok=False, message=str(exc)[:300])


def execute_dirty_reenrich(
    graph: Any,
    *,
    completer: Any = None,
    only_dirty: bool = True,
) -> dict[str, Any]:
    """Re-enrich ledger slots marked dirty (and failed). Gate B step 2."""
    if only_dirty:
        return _reenrich_dirty_only(graph, completer=completer)
    return reenrich_dirty(graph, completer=completer)


def _reenrich_dirty_only(graph: Any, *, completer: Any = None) -> dict[str, Any]:
    from pipeline.graph.field_enrichment import run_field_enrichment

    ledger = _ledger(graph)
    dirty_keys = {k for k, v in ledger.items() if v in ("dirty", "failed")}
    if not dirty_keys:
        return {
            "metrics": {
                "attempted": 0,
                "filled": 0,
                "failed": 0,
                "order": [],
                "footprintKeys": [],
            },
            "jobs": [],
        }

    # Hold non-target pending keys so the planner does not expand the footprint
    saved_pending = {
        k: v for k, v in ledger.items() if v == "pending" and k not in dirty_keys
    }
    for k in saved_pending:
        ledger[k] = "filled"
    try:
        result = run_field_enrichment(
            graph,
            completer=completer,
            only_statuses=("dirty", "failed"),
        )
        metrics = result.get("metrics") or {}
        metrics["footprintKeys"] = sorted(dirty_keys)
        # Keep order as completer actually saw it
        result["metrics"] = metrics
        return result
    finally:
        for k, v in saved_pending.items():
            if ledger.get(k) == "filled":
                ledger[k] = v


def list_ops() -> list[str]:
    return sorted(OPS.keys())


__all__ = [
    "BEAT_NARRATIVE_FIELDS",
    "GateOpResult",
    "OPS",
    "add_beat",
    "add_entity",
    "apply_gate_op",
    "edit_beat_field",
    "edit_entity",
    "edit_frame_bullet",
    "edit_spine",
    "edit_thread",
    "execute_dirty_reenrich",
    "list_ops",
    "raw_write",
    "remove_beat",
    "reorder_beats",
    "reproject_story",
    "resize_frames",
    "retag_beat_thread",
]
