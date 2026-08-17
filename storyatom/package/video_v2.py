"""Deterministic compiler for the layered Story Atom video-directing contract.

The three video agents author decisions in separate fields on the canonical
opening ``video_`` leaf of each container. This module validates those decisions,
resolves canonical dialogue/entity state truth, and emits self-contained
``storyatom.video_generation.v2`` clip packages. It never chooses a boundary,
delivery, action, state, or provider strategy.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from storyatom import canon
from storyatom.package.contracts import Gap, PackageResult, picture_reference_bindings
from storyatom.package.surface import surface_for_frame

VIDEO_SCHEMA = "storyatom.video_generation.v2"
CLIP_PLAN_FIELD = "video_clip_plan_v2"
ACTING_PLAN_FIELD = "video_acting_plan_v2"
MOTION_PLAN_FIELD = "video_motion_plan_v2"
PRIMARY_MIN_S = 2
PRIMARY_MAX_S = 10
EXTENSION_MIN_S = 2
EXTENSION_MAX_S = 15
_ANCHOR_ROLES = frozenset({"opening_anchor", "intermediate_anchor", "terminal_anchor"})

__all__ = [
    "VIDEO_SCHEMA", "CLIP_PLAN_FIELD", "ACTING_PLAN_FIELD", "MOTION_PLAN_FIELD",
    "compile_container_v2", "has_video_v2_plan",
]


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return list(value)
    if isinstance(value, tuple):
        return list(value)
    return [value]


def _ids(value: Any, *prefixes: str) -> list[str]:
    found: list[str] = []
    def walk(item: Any) -> None:
        if isinstance(item, str):
            for _, _, cid in canon.find_cids(item):
                if (not prefixes or cid.startswith(prefixes)) and cid not in found:
                    found.append(cid)
        elif isinstance(item, dict):
            for child in item.values():
                walk(child)
        elif isinstance(item, (list, tuple)):
            for child in item:
                walk(child)
    walk(value)
    return found


def _fields(store: Any, cid: str) -> dict[str, Any]:
    node = store.node(cid)
    return {} if node is None else dict(node.fields or {})


def _canonical_opener(store: Any, frames: list[Any]) -> tuple[str, dict[str, Any]]:
    if not frames:
        return "", {}
    cid = f"video_{frames[0].cid}"
    return cid, _fields(store, cid)


def has_video_v2_plan(store: Any, frames: list[Any]) -> bool:
    _cid, opener = _canonical_opener(store, frames)
    return isinstance(opener.get(CLIP_PLAN_FIELD), dict)


def _int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _dialogue(store: Any, cid: str) -> tuple[str, str]:
    fields = _fields(store, cid)
    return (
        str(fields.get("line") or fields.get("text") or fields.get("dialogue") or ""),
        str(fields.get("speaker") or fields.get("speaker_id") or ""),
    )


def _container_dialogue_ids(store: Any, container_id: str, frames: list[Any]) -> list[str]:
    values: list[Any] = []
    container = _fields(store, container_id)
    values.append(container)
    for frame in frames:
        values.append(dict(frame.fields or {}))
    return _ids(values, "dlg_", "dlgx_")


def _frame_bindings(store: Any, frame: Any) -> dict[str, Any]:
    fields = dict(frame.fields or {})
    try:
        fields["resolved_surface"] = surface_for_frame(store, frame)
    except Exception:  # caller will surface missing state through bindings below
        pass
    return picture_reference_bindings({"cid": frame.cid, **fields})


def _entities(store: Any, frame_ids: list[str], frame_by_id: dict[str, Any]) -> tuple[list[dict[str, Any]], list[Gap]]:
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    gaps: list[Gap] = []
    for frame_id in frame_ids:
        frame = frame_by_id.get(frame_id)
        if frame is None:
            gaps.append(Gap("video_v2_frame_missing", frame_id, "clip frame does not resolve in this container"))
            continue
        bindings = _frame_bindings(store, frame)
        for cast in bindings.get("cast", []):
            cast_id = str(cast.get("cast_id") or "")
            if not cast_id:
                continue
            row = rows.setdefault(("cast", cast_id), {
                "entity_id": cast_id, "kind": "cast", "age_ids": [],
                "state_ids": [], "condition_state_ids": [], "frame_ids": [],
            })
            age_id = str(cast.get("age_id") or "")
            state_id = str(cast.get("state_id") or "")
            if age_id and age_id not in row["age_ids"]:
                row["age_ids"].append(age_id)
            if state_id and state_id not in row["state_ids"]:
                row["state_ids"].append(state_id)
            for cid in _as_list(cast.get("condition_state_ids")):
                cid = str(cid or "")
                if cid and cid not in row["condition_state_ids"]:
                    row["condition_state_ids"].append(cid)
            if frame_id not in row["frame_ids"]:
                row["frame_ids"].append(frame_id)
            if not age_id:
                gaps.append(Gap("video_v2_cast_age_missing", frame_id, f"{cast_id} is visible but has no age binding"))
            if not state_id:
                gaps.append(Gap("video_v2_cast_state_missing", frame_id, f"{cast_id} is visible but has no canonical wardrobe/state binding"))
        for entity_id in bindings.get("presence", []):
            kind = "crowd" if str(entity_id).startswith("crd_") else "extra"
            row = rows.setdefault((kind, str(entity_id)), {
                "entity_id": str(entity_id), "kind": kind, "frame_ids": [],
            })
            if frame_id not in row["frame_ids"]:
                row["frame_ids"].append(frame_id)
        for prop in bindings.get("props", []):
            prop_id = str(prop.get("prop_id") or "")
            if not prop_id:
                continue
            row = rows.setdefault(("prop", prop_id), {
                "entity_id": prop_id, "kind": "prop", "mode_ids": [], "frame_ids": [],
            })
            mode_id = str(prop.get("mode_id") or "")
            if mode_id and mode_id not in row["mode_ids"]:
                row["mode_ids"].append(mode_id)
            if frame_id not in row["frame_ids"]:
                row["frame_ids"].append(frame_id)
        for place in bindings.get("places", []):
            row = rows.setdefault(("place", str(place)), {
                "entity_id": str(place), "kind": "place", "frame_ids": [],
            })
            if frame_id not in row["frame_ids"]:
                row["frame_ids"].append(frame_id)
    return list(rows.values()), gaps


def _clip_frames(row: dict[str, Any]) -> list[dict[str, Any]]:
    frames = row.get("frames")
    return [dict(item) for item in frames if isinstance(item, dict)] if isinstance(frames, list) else []


def _motion_rows(motion_plan: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in _as_list(motion_plan.get("clips"))
        if isinstance(row, dict)
    ]


def _acting_rows(acting_plan: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(row) for row in _as_list(acting_plan.get("dialogue_ownership")) if isinstance(row, dict)]


def _reference_rows(clip_frames: list[dict[str, Any]], entities: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    required: list[dict[str, Any]] = []
    optional: list[dict[str, Any]] = []
    for frame in clip_frames:
        role = str(frame.get("role") or "")
        required.append({
            "reference_id": str(frame.get("frame_id") or ""),
            "role": role,
            "frame_id": str(frame.get("frame_id") or ""),
            # Every authored chronological anchor is required. The priority is
            # provider packing order, not permission to discard an intermediate.
            "required": True,
            "priority": 100 if role == "opening_anchor" else 95 if role == "terminal_anchor" else 60,
        })
    for entity in entities:
        kind = str(entity.get("kind") or "")
        entity_id = str(entity.get("entity_id") or "")
        if kind == "cast":
            for state_id in entity.get("state_ids") or []:
                required.append({
                    "reference_id": str(state_id), "role": "cast_state",
                    "entity_id": entity_id, "state_id": str(state_id),
                    "required": True, "priority": 80,
                })
        elif kind == "prop":
            optional.append({
                "reference_id": entity_id, "role": "prop_reference",
                "entity_id": entity_id, "required": False, "priority": 40,
            })
        elif kind == "place":
            optional.append({
                "reference_id": entity_id, "role": "location_reference",
                "entity_id": entity_id, "required": False, "priority": 35,
            })
    return {"required": required, "optional": optional}


def compile_container_v2(
    store: Any,
    container_id: str,
    frames: list[Any],
    *,
    sequence_start: int = 0,
) -> tuple[PackageResult, int]:
    """Compile one container when a v2 Clip Planner patch exists.

    Returns ``(result, last_sequence)``. If only the clip plan exists, packages are
    emitted fail-closed with findings so a partial three-wave run is visible and
    never mistaken for provider-ready work.
    """
    out = PackageResult()
    opener_id, opener = _canonical_opener(store, frames)
    clip_plan = opener.get(CLIP_PLAN_FIELD)
    if not isinstance(clip_plan, dict):
        return out, sequence_start
    acting_plan = opener.get(ACTING_PLAN_FIELD)
    motion_plan = opener.get(MOTION_PLAN_FIELD)
    if not isinstance(acting_plan, dict):
        out.gaps.append(Gap("video_v2_acting_missing", container_id, f"{opener_id} has no {ACTING_PLAN_FIELD}"))
        acting_plan = {}
    if not isinstance(motion_plan, dict):
        out.gaps.append(Gap("video_v2_motion_missing", container_id, f"{opener_id} has no {MOTION_PLAN_FIELD}"))
        motion_plan = {}

    expected_frames = [frame.cid for frame in frames]
    frame_by_id = {frame.cid: frame for frame in frames}
    frame_position = {frame_id: index for index, frame_id in enumerate(expected_frames)}
    clips = [dict(row) for row in _as_list(clip_plan.get("clips")) if isinstance(row, dict)]
    declared_count = _int(clip_plan.get("clip_count"))
    if declared_count is not None and declared_count != len(clips):
        out.gaps.append(Gap("video_v2_clip_count", container_id, f"clip_count {declared_count} != clips length {len(clips)}"))

    all_owned: list[str] = []
    clip_ids: list[str] = []
    sequences: list[int] = []
    rows_by_sequence: list[tuple[int, list[str]]] = []
    for row in clips:
        clip_id = str(row.get("clip_id") or "").strip()
        clip_ids.append(clip_id)
        if not clip_id:
            out.gaps.append(Gap("video_v2_clip_id_missing", container_id, "every Planner clip must carry clip_id"))
        seq = _int(row.get("sequence"))
        if seq is None or seq <= 0:
            out.gaps.append(Gap("video_v2_sequence_missing", clip_id or container_id, "every Planner clip must carry a positive sequence"))
        else:
            sequences.append(seq)
        frame_ids = [str(item.get("frame_id") or "") for item in _clip_frames(row) if item.get("frame_id")]
        all_owned.extend(frame_ids)
        if seq is not None:
            rows_by_sequence.append((seq, frame_ids))
        positions = [frame_position.get(frame_id) for frame_id in frame_ids]
        if frame_ids and all(position is not None for position in positions):
            numeric = [int(position) for position in positions if position is not None]
            if numeric != sorted(numeric):
                out.gaps.append(Gap("video_v2_frame_order", clip_id or container_id, "clip frames are not in canonical delivery order"))
            if numeric and numeric != list(range(numeric[0], numeric[0] + len(numeric))):
                out.gaps.append(Gap("video_v2_frame_noncontiguous", clip_id or container_id, "one logical clip must own consecutive canonical frames"))
    counts = Counter(all_owned)
    for frame_id in expected_frames:
        if counts[frame_id] == 0:
            out.gaps.append(Gap("video_v2_frame_unowned", container_id, f"{frame_id} belongs to no clip"))
        elif counts[frame_id] > 1:
            out.gaps.append(Gap("video_v2_frame_duplicated", container_id, f"{frame_id} belongs to {counts[frame_id]} clips"))
    for frame_id in all_owned:
        if frame_id not in frame_by_id:
            out.gaps.append(Gap("video_v2_frame_outside_container", container_id, f"{frame_id} is not an approved frame in this container"))
    if len(set(cid for cid in clip_ids if cid)) != len([cid for cid in clip_ids if cid]):
        out.gaps.append(Gap("video_v2_clip_id_duplicate", container_id, "clip_id values must be unique"))
    if len(set(sequences)) != len(sequences):
        out.gaps.append(Gap("video_v2_sequence_duplicate", container_id, "clip sequence values must be unique"))
    if rows_by_sequence:
        flattened = [frame_id for _seq, frame_ids in sorted(rows_by_sequence) for frame_id in frame_ids]
        if flattened != expected_frames:
            out.gaps.append(Gap("video_v2_clip_partition_order", container_id, "Planner clip sequence does not reproduce the canonical frame order exactly"))

    valid_clip_ids = {clip_id for clip_id in clip_ids if clip_id}
    canonical_dialogue = _container_dialogue_ids(store, container_id, frames)
    acting = _acting_rows(acting_plan)
    acting_counts = Counter(str(row.get("dialogue_id") or "") for row in acting if row.get("dialogue_id"))
    for assignment in acting:
        assigned_clip = str(assignment.get("clip_id") or "").strip()
        cid = str(assignment.get("dialogue_id") or "").strip()
        if assigned_clip not in valid_clip_ids:
            out.gaps.append(Gap(
                "video_v2_dialogue_clip_unknown",
                container_id,
                f"{cid or '(dialogue without id)'} is assigned to {assigned_clip or '(no clip)'}, which Clip Planner did not emit",
            ))
    for cid in canonical_dialogue:
        if acting_counts[cid] == 0:
            out.gaps.append(Gap("video_v2_dialogue_unowned", container_id, f"{cid} is not assigned to any provider invocation"))
        elif acting_counts[cid] > 1:
            out.gaps.append(Gap("video_v2_dialogue_duplicated", container_id, f"{cid} is assigned {acting_counts[cid]} times"))
    for cid in acting_counts:
        if cid not in canonical_dialogue:
            out.gaps.append(Gap("video_v2_dialogue_outside_container", container_id, f"{cid} is assigned but not represented by this container"))

    motion_rows = _motion_rows(motion_plan)
    motion_counts = Counter(str(row.get("clip_id") or "").strip() for row in motion_rows)
    for motion_clip, count in motion_counts.items():
        if not motion_clip or motion_clip not in valid_clip_ids:
            out.gaps.append(Gap(
                "video_v2_motion_clip_unknown",
                container_id,
                f"Motion row targets {motion_clip or '(no clip)'}, which Clip Planner did not emit",
            ))
        if motion_clip and count > 1:
            out.gaps.append(Gap("video_v2_motion_clip_duplicate", container_id, f"Motion authored {count} rows for {motion_clip}"))
    motion_by_clip = {
        str(row.get("clip_id") or "").strip(): row
        for row in motion_rows
        if str(row.get("clip_id") or "").strip()
    }

    last_sequence = sequence_start
    container_gaps = [gap for gap in out.gaps if gap.where == container_id]
    container_wide_gap_kinds = {gap.kind for gap in container_gaps}
    for index, row in enumerate(clips, start=1):
        clip_id = str(row.get("clip_id") or f"clip_{container_id}_{index:04d}")
        sequence = _int(row.get("sequence")) or index
        last_sequence += 1
        frame_rows = _clip_frames(row)
        frame_ids = [str(item.get("frame_id") or "") for item in frame_rows if item.get("frame_id")]
        local_gaps: list[Gap] = []
        if not frame_ids:
            local_gaps.append(Gap("video_v2_clip_empty", clip_id, "clip owns no frames"))
        roles = [str(item.get("role") or "") for item in frame_rows]
        invalid_roles = [role for role in roles if role not in _ANCHOR_ROLES]
        if invalid_roles:
            local_gaps.append(Gap("video_v2_anchor_role", clip_id, f"unknown anchor role(s): {', '.join(invalid_roles)}"))
        if roles and roles[0] != "opening_anchor":
            local_gaps.append(Gap("video_v2_opening_anchor", clip_id, "first frame must be opening_anchor"))
        if len(frame_rows) > 1 and roles[-1] != "terminal_anchor":
            local_gaps.append(Gap("video_v2_terminal_anchor", clip_id, "multi-anchor clip must end on terminal_anchor"))
        if len(frame_rows) > 2 and any(role != "intermediate_anchor" for role in roles[1:-1]):
            local_gaps.append(Gap("video_v2_intermediate_anchor", clip_id, "interior clip frames must be intermediate_anchor"))
        primary_s = _int(row.get("primary_duration_s"))
        extension_s = _int(row.get("extension_budget_s")) or 0
        if primary_s is None or not PRIMARY_MIN_S <= primary_s <= PRIMARY_MAX_S:
            local_gaps.append(Gap("video_v2_primary_duration", clip_id, f"primary_duration_s must be {PRIMARY_MIN_S}..{PRIMARY_MAX_S}"))
        if extension_s and not EXTENSION_MIN_S <= extension_s <= EXTENSION_MAX_S:
            local_gaps.append(Gap("video_v2_extension_duration", clip_id, f"extension_budget_s must be 0 or {EXTENSION_MIN_S}..{EXTENSION_MAX_S}"))

        owned_acting: list[dict[str, Any]] = []
        for assignment in acting:
            if str(assignment.get("clip_id") or "") != clip_id:
                continue
            cid = str(assignment.get("dialogue_id") or "")
            segment = str(assignment.get("segment") or "")
            if segment not in {"primary", "extension"}:
                local_gaps.append(Gap("video_v2_dialogue_segment", clip_id, f"{cid} has invalid segment {segment!r}"))
                continue
            text, canonical_speaker = _dialogue(store, cid)
            planned_speaker = str(assignment.get("speaker_id") or "")
            if not text:
                local_gaps.append(Gap("video_v2_dialogue_text_missing", clip_id, f"{cid} has no canonical text"))
            if canonical_speaker and planned_speaker != canonical_speaker:
                local_gaps.append(Gap("video_v2_dialogue_speaker", clip_id, f"{cid} canonical speaker {canonical_speaker} != planned {planned_speaker}"))
            start_s = _float(assignment.get("start_s")); end_s = _float(assignment.get("end_s"))
            budget = (primary_s or 0) if segment == "primary" else extension_s
            if start_s is None or end_s is None or start_s < 0 or end_s <= start_s or end_s > budget:
                local_gaps.append(Gap("video_v2_dialogue_timing", clip_id, f"{cid} timing must fit its {segment} budget"))
            owned_acting.append({
                "dialogue_id": cid,
                "speaker_id": canonical_speaker or planned_speaker,
                "text": text,
                "start_s": start_s,
                "end_s": end_s,
                "delivery": str(assignment.get("delivery") or ""),
                "pause_before_s": assignment.get("pause_before_s"),
                "reaction_after_s": assignment.get("reaction_after_s"),
                "overlap_with": list(_as_list(assignment.get("overlap_with"))),
                "segment": segment,
            })

        motion_row = motion_by_clip.get(clip_id, {})
        primary_motion = motion_row.get("primary") if isinstance(motion_row.get("primary"), dict) else {}
        extension_motion = motion_row.get("extension") if isinstance(motion_row.get("extension"), dict) else {}
        direction = str(primary_motion.get("direction") or "").strip()
        extension_direction = str(extension_motion.get("direction") or "").strip()
        if not direction:
            local_gaps.append(Gap("video_v2_motion_direction", clip_id, "primary motion direction is missing"))
        # Exact words must enter only through Acting/canonical resolution. Reject
        # either Motion invocation if it reintroduces a non-trivial canonical line.
        for assignment in owned_acting:
            text = str(assignment.get("text") or "").strip()
            if len(text) < 4:
                continue
            target = direction if assignment.get("segment") == "primary" else extension_direction
            if text.casefold() in target.casefold():
                local_gaps.append(Gap(
                    "video_v2_motion_quotes_dialogue",
                    clip_id,
                    f"{assignment.get('segment')} motion independently repeats {assignment['dialogue_id']}",
                ))
        if extension_s and not extension_direction:
            local_gaps.append(Gap("video_v2_extension_motion", clip_id, "logical extension has no motion direction"))

        entities, entity_gaps = _entities(store, frame_ids, frame_by_id)
        local_gaps.extend(entity_gaps)
        references = _reference_rows(frame_rows, entities)
        primary_dialogue = [item for item in owned_acting if item["segment"] == "primary"]
        extension_dialogue = [item for item in owned_acting if item["segment"] == "extension"]
        provider_ready = not local_gaps and not container_wide_gap_kinds and bool(acting_plan) and bool(motion_plan)
        blocking = [*container_gaps, *local_gaps]
        package = {
            "schema": VIDEO_SCHEMA,
            "package_kind": "clip",
            "package_id": clip_id,
            "clip_id": clip_id,
            "container_id": container_id,
            "sequence": last_sequence,
            "logical_sequence": sequence,
            "frames": frame_rows,
            "frames_consumed": frame_ids,
            "duration_s": primary_s,
            "event_ids": list(_as_list(row.get("event_ids"))),
            "movement_ids": list(_as_list(row.get("movement_ids"))),
            "entities": entities,
            "acting": {"dialogue": primary_dialogue},
            "motion": {
                "direction": direction,
                "timeline": list(_as_list(primary_motion.get("timeline"))),
            },
            "extension": {
                "required": bool(extension_s),
                "budget_s": extension_s,
                "dialogue": extension_dialogue,
                "motion_direction": extension_direction,
                "timeline": list(_as_list(extension_motion.get("timeline"))),
            },
            "references": references,
            "tail_state": row.get("tail_state") or {"intent": row.get("tail_intent") or ""},
            "provider_ready": provider_ready,
            "blocking_findings": [
                {"kind": gap.kind, "where": gap.where, "detail": gap.detail}
                for gap in blocking
            ],
        }
        out.packages.append(package)
        out.gaps.extend(local_gaps)
    return out, last_sequence
