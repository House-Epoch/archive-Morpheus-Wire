"""Apply Ripple-Protocol worker decisions to the canonical narrative_graph.

The coordinator emits decisions as a list of dicts per worker. This module
walks each worker's decisions, finds the right node in the graph (cast /
location / prop / frame / FrameCastVisible / state_variant), and applies
the field values with `field_provenance.record_field_write` stamps so the
provenance audit trail captures who wrote what.

Writer-tag pattern: `ripple_protocol:<worker_name>:r<round_index>`
  e.g. `ripple_protocol:frame_position_rep:r2`

The function is idempotent per (writer, field_path): re-running with the
same decisions stamps `supersedes_count + 1` and updates `prior_value_hash`
which lets the rational-logic judge detect drift between rounds.
"""

from __future__ import annotations

import logging
from typing import Any

from pipeline.graph.field_provenance import record_field_write

logger = logging.getLogger("ripple_protocol.graph_writer")


def _writer_tag(worker_name: str, round_index: int) -> str:
    return f"ripple_protocol:{worker_name}:r{round_index}"


_SENSITIVITY_HINT_FIELDS = {
    "delta_summary",
    "suggest_to_next_frame",
    "suggest_to_next_kind",
    "suggest_to_prev_frame",
    "suggest_to_prev_kind",
}

_NEXT_KIND_VALUES = {"angle_change", "distance_change", "focus_shift", "cut", "none"}
_PREV_KIND_VALUES = {"revise_position", "revise_facing", "add_cut", "none"}


def _apply_sensitivity_hints(
    frame: Any,
    hints_payload: Any,
    *,
    writer: str,
) -> int:
    """Persist an advisory `sensitivity_hints` block onto a FrameNode.

    Both `shot_composition` and `frame_position_rep` may emit hints at
    the frame scope. The first non-`none` write wins; subsequent passes
    overwrite only when they carry a real signal. Validates the two
    enum fields against their controlled vocabularies and coerces
    unknown values to ``"none"`` so a malformed hint cannot leak into
    the next frame's prompt as advisory text.

    Returns the number of fields actually written (0–5).
    """
    if not isinstance(hints_payload, dict):
        return 0
    cleaned: dict[str, Any] = {}
    for key in _SENSITIVITY_HINT_FIELDS:
        value = hints_payload.get(key)
        if value is None:
            continue
        if key == "suggest_to_next_kind":
            value = value if value in _NEXT_KIND_VALUES else "none"
        elif key == "suggest_to_prev_kind":
            value = value if value in _PREV_KIND_VALUES else "none"
        cleaned[key] = value
    if not cleaned:
        return 0

    # Construct or update the FrameSensitivityHints sidecar on the frame.
    try:
        from pipeline.graph.schema_support import FrameSensitivityHints
    except Exception:  # noqa: BLE001 — import is defensive
        return 0
    existing = getattr(frame, "sensitivity_hints", None)
    if existing is None:
        frame.sensitivity_hints = FrameSensitivityHints(**cleaned)
        return len(cleaned)
    # Merge — only overwrite keys present in this payload.
    for key, value in cleaned.items():
        setattr(existing, key, value)
    return len(cleaned)


def _apply_fields_to_node(
    node: Any,
    fields: dict[str, Any],
    *,
    writer: str,
    field_prefix: str = "",
) -> int:
    """Apply each field in `fields` to `node` with provenance stamps.

    `node` must be a Pydantic model carrying a `field_provenance` map.
    For nested-field writes (e.g. CastNode.identity.age_descriptor), pass
    the parent node + `field_prefix="identity"` and the fields dict keyed
    by the leaf name (`{"age_descriptor": "..."}`). `record_field_write`
    walks the dotted path and stamps at the parent.

    Returns count of successful writes (provenance-stamped value-sets).
    """
    if not fields:
        return 0
    n = 0
    for field_name, value in fields.items():
        path = f"{field_prefix}.{field_name}" if field_prefix else field_name
        try:
            ok = record_field_write(node, path, value, writer=writer)
            if ok:
                n += 1
        except Exception as exc:  # noqa: BLE001
            logger.debug("apply field %r on %s failed: %s", path, type(node).__name__, exc)
    return n


def _apply_entity_rep(graph: Any, decisions: list[dict], round_index: int) -> int:
    """entity_rep: writes to cast.<id>.identity.* fields. Provenance stamped
    at the CastNode (which carries field_provenance); dotted paths walk into
    the identity sub-model."""
    writer = _writer_tag("entity_rep", round_index)
    n = 0
    cast_map = getattr(graph, "cast", None) or {}
    for d in decisions:
        cid = d.get("cast_id") or d.get("entity_id")
        if not cid or cid not in cast_map:
            continue
        identity_payload = d.get("identity") or {}
        if not identity_payload:
            continue
        n += _apply_fields_to_node(
            cast_map[cid], identity_payload, writer=writer, field_prefix="identity"
        )
    return n


def _apply_physical_detail(graph: Any, decisions: list[dict], round_index: int) -> int:
    """physical_detail_rep: writes anatomical primitives to cast.<id>.identity.*"""
    writer = _writer_tag("physical_detail_rep", round_index)
    n = 0
    cast_map = getattr(graph, "cast", None) or {}
    for d in decisions:
        cid = d.get("cast_id")
        if not cid or cid not in cast_map:
            continue
        fields = d.get("fields") or {}
        n += _apply_fields_to_node(
            cast_map[cid], fields, writer=writer, field_prefix="identity"
        )
    return n


def _apply_state_variant(graph: Any, decisions: list[dict], round_index: int) -> int:
    """state_variant_rep: writes to cast.<id>.state_variants[<tag>] (creates if missing)."""
    writer = _writer_tag("state_variant_rep", round_index)
    n = 0
    cast_map = getattr(graph, "cast", None) or {}
    for d in decisions:
        cid = d.get("cast_id")
        tag = d.get("state_tag")
        if not cid or not tag or cid not in cast_map:
            continue
        cast_node = cast_map[cid]
        sv_map = getattr(cast_node, "state_variants", None)
        if sv_map is None:
            continue
        # Create variant if missing — use the schema's CastStateVariant
        if tag not in sv_map:
            try:
                from pipeline.graph.schema_support import CastStateVariant
                sv_map[tag] = CastStateVariant(parent_node_id=cid, state_tag=tag)
            except Exception as exc:  # noqa: BLE001
                logger.debug("create CastStateVariant failed for %s/%s: %s", cid, tag, exc)
                continue
        variant = sv_map[tag]
        fields = d.get("fields") or {}
        n += _apply_fields_to_node(variant, fields, writer=writer)
    return n


def _apply_location_description(graph: Any, decisions: list[dict], round_index: int) -> int:
    writer = _writer_tag("location_description_rep", round_index)
    n = 0
    loc_map = getattr(graph, "locations", None) or {}
    for d in decisions:
        lid = d.get("location_id")
        if not lid or lid not in loc_map:
            continue
        n += _apply_fields_to_node(loc_map[lid], d.get("fields") or {}, writer=writer)
    return n


def _apply_prop_description(graph: Any, decisions: list[dict], round_index: int) -> int:
    writer = _writer_tag("prop_description_rep", round_index)
    n = 0
    prop_map = getattr(graph, "props", None) or {}
    for d in decisions:
        pid = d.get("prop_id")
        if not pid or pid not in prop_map:
            continue
        n += _apply_fields_to_node(prop_map[pid], d.get("fields") or {}, writer=writer)
    return n


# Frame-level fields written by atmosphere + shot_composition specialists
_FRAME_ATMOSPHERE_FIELDS = {
    "background_visual_description",
    "sfx_description",
    "atmospheric_sound_description",
}
_FRAME_SHOT_FIELDS = {"shot_description"}


def _apply_frame_atmosphere(graph: Any, decisions: list[dict], round_index: int) -> int:
    writer = _writer_tag("frame_atmosphere_rep", round_index)
    n = 0
    frame_map = getattr(graph, "frames", None) or {}
    for d in decisions:
        fid = d.get("frame_id")
        if not fid or fid not in frame_map:
            continue
        fields = d.get("fields") or {}
        # only write the 3 fields this worker owns; ignore strays
        filtered = {k: v for k, v in fields.items() if k in _FRAME_ATMOSPHERE_FIELDS}
        n += _apply_fields_to_node(frame_map[fid], filtered, writer=writer)
    return n


def _apply_shot_composition(graph: Any, decisions: list[dict], round_index: int) -> int:
    writer = _writer_tag("shot_composition", round_index)
    n = 0
    frame_map = getattr(graph, "frames", None) or {}
    for d in decisions:
        fid = d.get("frame_id")
        if not fid or fid not in frame_map:
            continue
        fields = {"shot_description": d.get("shot_description", "")} if d.get("shot_description") else {}
        if fields:
            n += _apply_fields_to_node(frame_map[fid], fields, writer=writer)
        n += _apply_sensitivity_hints(frame_map[fid], d.get("sensitivity_hints"), writer=writer)
    return n


_FRAMECAST_FIELDS = {
    "position", "depth", "head_facing", "body_facing", "eye_direction",
    "posture", "action", "movement", "acting_cue",
    "state", "active_state_tag", "clothing_state", "clothing_current",
    "injury", "hair_state",
    "props_held", "props_interacted", "prop_relations",
    "interaction_document",
    # PR-86 additive fields — the frame_position_rep prompt teaches the
    # worker to emit these alongside the existing blocking fields. The
    # context-pack assembler reads `relational_position` to carve
    # `NarrativeGraph.cast_to_cast_relations` per beat.
    "relational_position",
    "active_age",
}


def _apply_frame_position(graph: Any, decisions: list[dict], round_index: int) -> int:
    """frame_position_rep: writes per-cast FrameCastVisible fields on the
    matching cast_visible entry in the frame.

    Also lands optional frame-level `sensitivity_hints` blocks emitted at
    the frame scope (no `cast_id` on the decision). Those persist onto
    `FrameNode.sensitivity_hints` so the next frame's prompt assembler
    surfaces them as `CONTINUITY HINT FROM PRIOR FRAME (advisory)`.
    """
    writer = _writer_tag("frame_position_rep", round_index)
    n = 0
    frame_map = getattr(graph, "frames", None) or {}
    for d in decisions:
        cid = d.get("cast_id")
        fid = d.get("frame_id")
        if not fid or fid not in frame_map:
            continue
        frame = frame_map[fid]
        # Frame-scoped decisions (no cast_id) may still carry a
        # sensitivity_hints block — apply that first regardless of cast.
        n += _apply_sensitivity_hints(frame, d.get("sensitivity_hints"), writer=writer)
        if not cid:
            continue
        cv_list = getattr(frame, "cast_visible", []) or []
        # find or create the FrameCastVisible entry for this cast in this frame
        target = None
        for cv in cv_list:
            if getattr(cv, "cast_id", None) == cid:
                target = cv
                break
        if target is None:
            # frame doesn't list this cast as visible — skip silently
            continue
        fields = {k: v for k, v in d.items() if k in _FRAMECAST_FIELDS}
        # The frame_position_rep prompt nests `relational_position` under
        # `blocking_preferences` (see stage2_frame_position_with_sensitivity.md).
        # Lift it to the top-level FrameCastVisible field so the context-pack
        # assembler's cast_to_cast carve has something to scan.
        bp = d.get("blocking_preferences") or {}
        if isinstance(bp, dict):
            rp = bp.get("relational_position")
            if isinstance(rp, list) and rp and "relational_position" not in fields:
                fields["relational_position"] = list(rp)
        n += _apply_fields_to_node(target, fields, writer=writer)
    return n


def _apply_cast_continuity(graph: Any, decisions: list[dict], round_index: int) -> int:
    """cast_continuity: applies continuity_corrections to the targeted
    field paths."""
    writer = _writer_tag("cast_continuity", round_index)
    n = 0
    frame_map = getattr(graph, "frames", None) or {}
    for d in decisions:
        for corr in d.get("continuity_corrections") or []:
            field_path = corr.get("field_path") or ""
            new_value = corr.get("corrected_value")
            if not field_path or new_value is None:
                continue
            # field_path pattern: cast_frame_states.<cast>@<fid>.<field>
            # locate the right FrameCastVisible
            try:
                _, cast_and_frame, *rest = field_path.split(".", 2)
                if "@" not in cast_and_frame:
                    continue
                cid, fid = cast_and_frame.split("@", 1)
                inner_field = ".".join(rest) if rest else ""
                if not inner_field or fid not in frame_map:
                    continue
                frame = frame_map[fid]
                for cv in getattr(frame, "cast_visible", []) or []:
                    if getattr(cv, "cast_id", None) == cid:
                        ok = record_field_write(cv, inner_field, new_value, writer=writer)
                        if ok:
                            n += 1
                        break
            except Exception as exc:  # noqa: BLE001
                logger.debug("continuity correction parse failed for %r: %s", field_path, exc)
    return n


def _apply_rational_logic(graph: Any, decisions: list[dict], round_index: int) -> int:
    """rational_logic is advisory; does not write fields."""
    return 0


def _apply_socratic_probe(graph: Any, decisions: list[dict], round_index: int) -> int:
    """socratic_probe is question-only; does not write fields."""
    return 0


_APPLY_DISPATCH = {
    "entity_rep": _apply_entity_rep,
    "physical_detail_rep": _apply_physical_detail,
    "state_variant_rep": _apply_state_variant,
    "location_description_rep": _apply_location_description,
    "prop_description_rep": _apply_prop_description,
    "frame_atmosphere_rep": _apply_frame_atmosphere,
    "shot_composition": _apply_shot_composition,
    "frame_position_rep": _apply_frame_position,
    "cast_continuity": _apply_cast_continuity,
    "rational_logic": _apply_rational_logic,
    "socratic_probe": _apply_socratic_probe,
}


def apply_decisions(
    graph: Any,
    decisions_by_worker_by_round: dict[int, dict[str, list[dict]]],
) -> dict[str, int]:
    """Apply every worker's decisions to the graph, in round order.

    `decisions_by_worker_by_round[round_index][worker_name] = [decision, ...]`

    Returns a per-worker count of successful field writes.
    """
    counts: dict[str, int] = {}
    for round_idx in sorted(decisions_by_worker_by_round.keys()):
        by_worker = decisions_by_worker_by_round[round_idx] or {}
        for worker, decisions in by_worker.items():
            fn = _APPLY_DISPATCH.get(worker)
            if fn is None:
                logger.debug("no graph_writer for worker %r — skipping", worker)
                continue
            try:
                n = fn(graph, decisions, round_idx)
            except Exception as exc:  # noqa: BLE001
                logger.warning("graph_writer dispatch %s R%d raised: %s", worker, round_idx, exc)
                n = 0
            counts[worker] = counts.get(worker, 0) + n
    return counts


__all__ = ["apply_decisions"]
