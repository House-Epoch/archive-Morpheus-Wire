"""Apply insertable sketch corrections to NarrativeGraph.

Correctors (grok-latest / coding agents) emit CorrectionOp lists.
This module validates allowlisted fields and mutates the graph in place,
appending successful ops to ``graph.correction_ledger``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping, MutableMapping, Optional, Sequence, Union

from pipeline.graph.schema import BeatNode, CastNode, FrameNode, LocationNode, PropNode, SceneNode
from pipeline.graph.schema_support import Provenance
from pipeline.graph.sketch_types import CorrectionOp, CulledItem


# Allowlisted patch fields per target kind (sketch + thin narrative only).
_BEAT_FIELDS = frozenset({
    "title", "line", "what_happens", "prose_span", "beat_intent", "scene_intent",
    "entry_state", "exit_state", "arc_position", "kind_hint", "beat_type",
    "primary_location", "cast_present", "props_present", "has_dialogue",
    "dialogue_gist", "item_text", "item_entity_id", "verb_canonical",
    "verb_original", "object_text", "object_entity_id", "shorthand_line",
    "is_attempted", "is_confirmed", "beat_origin", "extract_confidence",
})
_FRAME_FIELDS = frozenset({
    "narrative_beat", "source_text", "cast_ids", "prop_ids", "location_id",
    "visual_flow_element", "is_dialogue", "shot_description", "emotion",
    "lighting", "attachment_ids", "sketch_signals", "coverage_rank", "rank",
})
_SCENE_FIELDS = frozenset({
    "title", "time_of_day", "primary_location", "cast_present", "props_present",
    "scene_intent", "entry_state", "exit_state", "arc_position", "boundary_reason",
    "int_ext", "location_text", "explicit_time",
})
_ENTITY_FIELDS = frozenset({
    "name", "display_name", "summary", "significance", "sketch_status",
    "extract_confidence", "mention_count", "aliases", "evidence", "merged_from",
    "age", "role",
})
_SPINE_FIELDS = frozenset({
    "logline", "arc", "throughline",
})
_WORLD_FIELDS = frozenset({
    "era", "culture", "technology_level", "principles",
    "architecture_style", "world_description", "visuals",
})


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _as_ops(ops: Sequence[Union[CorrectionOp, Mapping[str, Any]]]) -> list[CorrectionOp]:
    out: list[CorrectionOp] = []
    for op in ops:
        if isinstance(op, CorrectionOp):
            out.append(op)
        else:
            out.append(CorrectionOp.model_validate(dict(op)))
    return out


def _filter_fields(kind: str, fields: Mapping[str, Any]) -> dict[str, Any]:
    allow = {
        "beat": _BEAT_FIELDS,
        "frame": _FRAME_FIELDS,
        "scene": _SCENE_FIELDS,
        "cast": _ENTITY_FIELDS,
        "location": _ENTITY_FIELDS,
        "prop": _ENTITY_FIELDS,
        "spine": _SPINE_FIELDS,
        "story_spine": _SPINE_FIELDS,
        "world": _WORLD_FIELDS,
        "graph": _SPINE_FIELDS | _WORLD_FIELDS,
    }.get(kind, frozenset())
    return {k: v for k, v in fields.items() if k in allow}


def _set_attrs(obj: Any, fields: Mapping[str, Any]) -> list[str]:
    applied: list[str] = []
    for k, v in fields.items():
        if not hasattr(obj, k):
            continue
        try:
            setattr(obj, k, v)
            applied.append(k)
        except Exception:  # noqa: BLE001
            continue
    return applied


def _entity_registry(graph: Any, kind: str) -> Optional[MutableMapping[str, Any]]:
    if kind == "cast":
        return graph.cast
    if kind == "location":
        return graph.locations
    if kind == "prop":
        return graph.props
    if kind == "beat":
        return graph.beats
    if kind == "frame":
        return graph.frames
    if kind == "scene":
        return getattr(graph, "scene_nodes", None) or {}
    return None


def apply_correction_ops(
    graph: Any,
    ops: Sequence[Union[CorrectionOp, Mapping[str, Any]]],
    *,
    actor: str = "corrector",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Apply correction ops. Returns report with applied/skipped/errors.

    Supported ops:
      patch, confirm, drop, merge, restore, add_entity
    """
    parsed = _as_ops(ops)
    report: dict[str, Any] = {
        "applied": [],
        "skipped": [],
        "errors": [],
        "dry_run": dry_run,
    }
    ledger: list[CorrectionOp] = list(getattr(graph, "correction_ledger", None) or [])

    for raw in parsed:
        op = raw.model_copy(deep=True)
        if not op.at:
            op.at = _now_iso()
        if not op.by:
            op.by = actor
        kind = (op.target_kind or "").strip().lower()
        action = (op.op or "").strip().lower()
        tid = (op.target_id or "").strip()

        try:
            if action == "patch":
                if not kind:
                    report["skipped"].append({"op": action, "reason": "missing kind/id"})
                    continue
                # Graph-level targets: story_spine / world (coding-agent spine/world patches)
                node = None
                if kind in {"spine", "story_spine"} or (
                    kind == "graph" and tid in {"story_spine", "spine", ""}
                ):
                    node = getattr(graph, "story_spine", None)
                    kind = "spine"
                    tid = tid or "story_spine"
                elif kind == "world" or (kind == "graph" and tid == "world"):
                    node = getattr(graph, "world", None)
                    kind = "world"
                    tid = tid or "world"
                else:
                    if not tid:
                        report["skipped"].append({"op": action, "reason": "missing kind/id"})
                        continue
                    reg = _entity_registry(graph, kind)
                    if reg is None or tid not in reg:
                        report["errors"].append({"op": action, "id": tid, "reason": "target_not_found"})
                        continue
                    node = reg[tid]
                if node is None:
                    report["errors"].append({"op": action, "id": tid, "reason": "target_not_found"})
                    continue
                fields = _filter_fields(kind, op.fields or {})
                if not fields:
                    report["skipped"].append({"op": action, "id": tid, "reason": "no_allowlisted_fields"})
                    continue
                if not dry_run:
                    applied_keys = _set_attrs(node, fields)
                    prov = getattr(node, "provenance", None)
                    if prov is not None and hasattr(prov, "last_modified_by"):
                        prov.last_modified_by = actor
                        prov.last_modified_at = op.at
                else:
                    applied_keys = list(fields.keys())
                op.fields = {k: fields[k] for k in applied_keys if k in fields}
                report["applied"].append({"op": action, "kind": kind, "id": tid, "fields": applied_keys})
                if not dry_run:
                    ledger.append(op)

            elif action == "confirm":
                if not kind or not tid:
                    report["skipped"].append({"op": action, "reason": "missing kind/id"})
                    continue
                reg = _entity_registry(graph, kind)
                if reg is None or tid not in reg:
                    report["errors"].append({"op": action, "id": tid, "reason": "target_not_found"})
                    continue
                node = reg[tid]
                if not dry_run:
                    if hasattr(node, "sketch_status"):
                        node.sketch_status = "confirmed"
                    if hasattr(node, "is_confirmed"):
                        node.is_confirmed = True
                report["applied"].append({"op": action, "kind": kind, "id": tid})
                if not dry_run:
                    ledger.append(op)

            elif action == "drop":
                if not kind or not tid:
                    report["skipped"].append({"op": action, "reason": "missing kind/id"})
                    continue
                reg = _entity_registry(graph, kind)
                if reg is None or tid not in reg:
                    report["errors"].append({"op": action, "id": tid, "reason": "target_not_found"})
                    continue
                node = reg[tid]
                name = (
                    getattr(node, "display_name", None)
                    or getattr(node, "name", None)
                    or tid
                )
                if not dry_run:
                    if hasattr(node, "sketch_status"):
                        node.sketch_status = "dropped"
                    if kind in {"cast", "location", "prop"}:
                        culled = list(getattr(graph, "culled_items", None) or [])
                        culled.append(
                            CulledItem(
                                name=str(name),
                                kind_guess=kind,
                                reason=op.note or "corrector_drop",
                                source="corrector",
                                original_candidate_id=tid,
                                suggested_op="ignore",
                            )
                        )
                        graph.culled_items = culled
                        # Hard-remove from registry so Stage 1 / script UI stay clean.
                        # History is preserved on culled_items + correction_ledger.
                        try:
                            del reg[tid]
                        except Exception:  # noqa: BLE001
                            pass
                        # Rewrite cast_present / cast_ids / location refs
                        if kind == "cast":
                            for beat in (graph.beats or {}).values():
                                cp = list(getattr(beat, "cast_present", None) or [])
                                if tid in cp:
                                    beat.cast_present = [x for x in cp if x != tid]
                            for fr in (graph.frames or {}).values():
                                cids = list(getattr(fr, "cast_ids", None) or [])
                                if tid in cids:
                                    fr.cast_ids = [x for x in cids if x != tid]
                        if kind == "location":
                            for beat in (graph.beats or {}).values():
                                if str(getattr(beat, "primary_location", "") or "") == tid:
                                    try:
                                        beat.primary_location = ""
                                    except Exception:  # noqa: BLE001
                                        pass
                            for fr in (graph.frames or {}).values():
                                if str(getattr(fr, "location_id", "") or "") == tid:
                                    try:
                                        fr.location_id = ""
                                    except Exception:  # noqa: BLE001
                                        pass
                    if kind == "beat" and tid in graph.beats:
                        # Soft: mark origin; do not hard-delete topology without care
                        beat = graph.beats[tid]
                        beat.beat_origin = "corrector"
                        beat.is_confirmed = False
                report["applied"].append({"op": action, "kind": kind, "id": tid, "soft": False})
                if not dry_run:
                    ledger.append(op)

            elif action == "merge":
                into = (op.into_id or "").strip()
                if not kind or not tid or not into:
                    report["skipped"].append({"op": action, "reason": "need target_id + into_id"})
                    continue
                reg = _entity_registry(graph, kind)
                if reg is None or tid not in reg or into not in reg:
                    report["errors"].append({"op": action, "id": tid, "reason": "merge_targets_missing"})
                    continue
                if not dry_run:
                    src = reg[tid]
                    dst = reg[into]
                    src_name = str(getattr(src, "display_name", None) or getattr(src, "name", "") or tid)
                    aliases = list(getattr(dst, "aliases", None) or [])
                    if src_name and src_name not in aliases:
                        aliases.append(src_name)
                    if hasattr(dst, "aliases"):
                        dst.aliases = aliases
                    merged_from = list(getattr(dst, "merged_from", None) or [])
                    if tid not in merged_from:
                        merged_from.append(tid)
                    if hasattr(dst, "merged_from"):
                        dst.merged_from = merged_from
                    if hasattr(src, "sketch_status"):
                        src.sketch_status = "dropped"
                    # Rewrite cast_present / cast_ids / location refs on beats/frames
                    if kind == "cast":
                        for beat in (graph.beats or {}).values():
                            cp = list(getattr(beat, "cast_present", None) or [])
                            if tid in cp:
                                beat.cast_present = [into if x == tid else x for x in cp]
                                # de-dupe
                                seen: set[str] = set()
                                beat.cast_present = [
                                    x for x in beat.cast_present
                                    if not (x in seen or seen.add(x))  # type: ignore[func-returns-value]
                                ]
                        for fr in (graph.frames or {}).values():
                            cids = list(getattr(fr, "cast_ids", None) or [])
                            if tid in cids:
                                fr.cast_ids = [into if x == tid else x for x in cids]
                                seen2: set[str] = set()
                                fr.cast_ids = [
                                    x for x in fr.cast_ids
                                    if not (x in seen2 or seen2.add(x))  # type: ignore[func-returns-value]
                                ]
                    if kind == "location":
                        for beat in (graph.beats or {}).values():
                            if str(getattr(beat, "primary_location", "") or "") == tid:
                                try:
                                    beat.primary_location = into
                                except Exception:  # noqa: BLE001
                                    pass
                        for fr in (graph.frames or {}).values():
                            if str(getattr(fr, "location_id", "") or "") == tid:
                                try:
                                    fr.location_id = into
                                except Exception:  # noqa: BLE001
                                    pass
                    # Hard-delete source shell (aliases live on keeper)
                    try:
                        del reg[tid]
                    except Exception:  # noqa: BLE001
                        pass
                report["applied"].append({"op": action, "kind": kind, "from": tid, "into": into})
                if not dry_run:
                    ledger.append(op)

            elif action == "restore":
                # Restore from culled_items by name or original_candidate_id
                name = (op.from_culled or op.target_id or "").strip()
                if not name:
                    report["skipped"].append({"op": action, "reason": "missing from_culled"})
                    continue
                culled = list(getattr(graph, "culled_items", None) or [])
                match = None
                for c in culled:
                    cname = getattr(c, "name", None) if not isinstance(c, Mapping) else c.get("name")
                    cid = getattr(c, "original_candidate_id", None) if not isinstance(c, Mapping) else c.get("original_candidate_id")
                    if str(cname) == name or str(cid) == name:
                        match = c
                        break
                if match is None:
                    report["errors"].append({"op": action, "name": name, "reason": "not_in_culled"})
                    continue
                kind_guess = (
                    getattr(match, "kind_guess", None)
                    if not isinstance(match, Mapping)
                    else match.get("kind_guess")
                ) or "cast"
                new_id = tid or (
                    getattr(match, "original_candidate_id", None)
                    if not isinstance(match, Mapping)
                    else match.get("original_candidate_id")
                ) or ""
                display = (
                    getattr(match, "name", None)
                    if not isinstance(match, Mapping)
                    else match.get("name")
                ) or name
                if not new_id:
                    slug = "".join(ch if ch.isalnum() else "_" for ch in str(display).lower()).strip("_")
                    prefix = "cast" if kind_guess in {"cast", "character"} else ("loc" if kind_guess == "location" else "prop")
                    new_id = f"{prefix}_{slug}" if slug else f"{prefix}_restored"
                if not dry_run:
                    prov = Provenance(source_prose_chunk="(restore)", generated_by=actor, confidence=0.6)
                    if kind_guess in {"cast", "character"} and new_id not in graph.cast:
                        graph.cast[new_id] = CastNode(
                            cast_id=new_id,
                            name=str(display),
                            display_name=str(display),
                            sketch_status="culled_restored",
                            evidence=list(
                                getattr(match, "evidence", None)
                                if not isinstance(match, Mapping)
                                else match.get("evidence")
                                or []
                            )[:5],
                            provenance=prov,
                        )
                    elif kind_guess == "location" and new_id not in graph.locations:
                        graph.locations[new_id] = LocationNode(
                            location_id=new_id,
                            name=str(display),
                            sketch_status="culled_restored",
                            provenance=prov,
                        )
                    elif kind_guess == "prop" and new_id not in graph.props:
                        graph.props[new_id] = PropNode(
                            prop_id=new_id,
                            name=str(display),
                            sketch_status="culled_restored",
                            provenance=prov,
                        )
                report["applied"].append({"op": action, "id": new_id, "name": display})
                if not dry_run:
                    op.target_id = new_id
                    ledger.append(op)

            elif action == "add_entity":
                fields = dict(op.fields or {})
                kind = kind or str(fields.get("kind") or "cast")
                new_id = tid or str(fields.get("id") or "")
                display = str(fields.get("name") or fields.get("display_name") or new_id)
                if not new_id:
                    report["skipped"].append({"op": action, "reason": "missing id"})
                    continue
                if not dry_run:
                    prov = Provenance(source_prose_chunk="(add_entity)", generated_by=actor, confidence=0.7)
                    if kind == "cast" and new_id not in graph.cast:
                        graph.cast[new_id] = CastNode(
                            cast_id=new_id,
                            name=display,
                            display_name=display,
                            sketch_status="confirmed",
                            significance=str(fields.get("significance") or ""),
                            provenance=prov,
                        )
                    elif kind == "location" and new_id not in graph.locations:
                        graph.locations[new_id] = LocationNode(
                            location_id=new_id,
                            name=display,
                            sketch_status="confirmed",
                            provenance=prov,
                        )
                    elif kind == "prop" and new_id not in graph.props:
                        graph.props[new_id] = PropNode(
                            prop_id=new_id,
                            name=display,
                            sketch_status="confirmed",
                            provenance=prov,
                        )
                    else:
                        report["skipped"].append({"op": action, "id": new_id, "reason": "exists_or_bad_kind"})
                        continue
                report["applied"].append({"op": action, "kind": kind, "id": new_id})
                if not dry_run:
                    ledger.append(op)

            else:
                report["skipped"].append({"op": action, "reason": "unknown_op"})

        except Exception as exc:  # noqa: BLE001
            report["errors"].append({"op": action, "id": tid, "reason": str(exc)})

    if not dry_run:
        graph.correction_ledger = ledger
        try:
            graph.build_log.append(
                f"sketch_correct: applied={len(report['applied'])} "
                f"skipped={len(report['skipped'])} errors={len(report['errors'])}"
            )
        except Exception:  # noqa: BLE001
            pass

    report["ledger_len"] = len(getattr(graph, "correction_ledger", None) or [])
    return report


__all__ = [
    "apply_correction_ops",
]
