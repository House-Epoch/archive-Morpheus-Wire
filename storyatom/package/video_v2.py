"""Deterministic compiler for the layered Story Atom video-directing contract.

The three Video agents author decisions in separate fields on the canonical
opening ``video_`` leaf of each container. This module may validate authored
decisions, mechanically gather graph edges from the exact frames those
decisions own, resolve canonical references, and serialize the result. It must
never repair, coerce, infer, or improve an agent decision. Malformed authored
decisions remain malformed findings and fail closed.
"""
from __future__ import annotations

from copy import deepcopy
from collections import Counter
from typing import Any

from storyatom import canon
from storyatom.package.contracts import Gap, PackageResult, picture_reference_bindings
from storyatom.package.surface import surface_for_frame
from storyatom.package.video_contract import complete_clip_speech, effective_dialogue_row, effective_speech_tags

VIDEO_SCHEMA = "storyatom.video_generation.v2"
CLIP_PLAN_FIELD = "video_clip_plan_v2"
ACTING_PLAN_FIELD = "video_acting_plan_v2"
MOTION_PLAN_FIELD = "video_motion_plan_v2"
PRIMARY_MIN_S = 2
PRIMARY_MAX_S = 10
EXTENSION_MIN_S = 2
EXTENSION_MAX_S = 15
_ANCHOR_ROLES = frozenset({"opening_anchor", "intermediate_anchor", "terminal_anchor"})
_REFERENCE_ROLES = _ANCHOR_ROLES | frozenset({
    "cast_state",
    "cast_identity",
    "extra_identity",
    "prop_reference",
    "prop_state",
    "location_reference",
})
_VOICE_FIELDS = ("pitch", "timbre", "tone", "delivery")

__all__ = [
    "VIDEO_SCHEMA",
    "CLIP_PLAN_FIELD",
    "ACTING_PLAN_FIELD",
    "MOTION_PLAN_FIELD",
    "compile_container_v2",
    "has_video_v2_plan",
]


def _graph_list(value: Any) -> list[Any]:
    """Normalize canonical store collection representations, never agent output."""
    if value is None:
        return []
    if isinstance(value, list):
        return list(value)
    if isinstance(value, tuple):
        return list(value)
    return [value]


def _authored_list(value: Any) -> list[Any] | None:
    """Return an agent-authored list only when it really is a JSON list."""
    return list(value) if isinstance(value, list) else None


def _strict_int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _strict_number(value: Any) -> float | int | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _strict_text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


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


def _anchor_contexts(
    store: Any,
    frame_rows: list[dict[str, Any]],
    frame_by_id: dict[str, Any],
) -> list[dict[str, Any]]:
    """Copy exact frame truth into the clip's required textual anchor context.

    Anchor ownership is not image conditioning. Morpheus always receives these
    authored frame details, even when both image-reference lists are empty.
    Nothing here selects visually important fields or rewrites their meaning.
    """
    contexts: list[dict[str, Any]] = []
    for row in frame_rows:
        frame_id = _strict_text(row.get("frame_id"))
        frame = frame_by_id.get(frame_id)
        if frame is None:
            continue
        contexts.append({
            "frame_id": frame_id,
            "role": row.get("role"),
            "order": row.get("order"),
            "authored_frame": deepcopy(dict(frame.fields or {})),
            "image_package": deepcopy(_fields(store, f"image_{frame_id}")),
        })
    return contexts


def _clip_edge_ids(
    store: Any,
    frame_ids: list[str],
    frame_by_id: dict[str, Any],
) -> tuple[list[str], list[str]]:
    """Collect exact event and Movement pointers already carried by frames.

    This is set-preserving packaging: first authored appearance wins ordering;
    no event or movement is inferred from prose.
    """
    events: list[str] = []
    movements: list[str] = []
    for frame_id in frame_ids:
        frame = frame_by_id.get(frame_id)
        if frame is None:
            continue
        fields = dict(frame.fields or {})
        event_id = _strict_text(fields.get("evt_id"))
        if event_id and event_id not in events:
            events.append(event_id)
        video = _fields(store, f"video_{frame_id}")
        for movement_id in _ids(
            [
                fields.get("motion_phase"),
                fields.get("movement"),
                fields.get("movements"),
                video.get("movements"),
            ],
            "mov_",
        ):
            if movement_id not in movements:
                movements.append(movement_id)
    return events, movements


def _motion_repeats_dialogue(value: Any, canonical_text: dict[str, str]) -> list[str]:
    """Return dialogue ids whose exact canonical text appears in Motion prose."""
    strings: list[str] = []

    def walk(item: Any) -> None:
        if isinstance(item, str):
            strings.append(item)
        elif isinstance(item, dict):
            for child in item.values():
                walk(child)
        elif isinstance(item, list):
            for child in item:
                walk(child)

    walk(value)
    return [
        dialogue_id
        for dialogue_id, text in canonical_text.items()
        if text.strip() and any(text.strip() in candidate for candidate in strings)
    ]


def has_video_v2_plan(store: Any, frames: list[Any]) -> bool:
    """Whether any Video-v2 agent field claims this container.

    Intent is presence, not successful parsing on whichever frame a fallback
    sort happened to put first.  Once any layer has authored a v2 field the
    container must never silently execute a legacy v1 package.
    """
    for frame in frames:
        fields = _fields(store, f"video_{frame.cid}")
        if any(key in fields for key in (CLIP_PLAN_FIELD, ACTING_PLAN_FIELD, MOTION_PLAN_FIELD)):
            return True
    return False


def _dialogue(store: Any, cid: str) -> tuple[str, str]:
    fields = _fields(store, cid)
    return (
        str(fields.get("line") or fields.get("text") or fields.get("dialogue") or ""),
        str(fields.get("speaker") or fields.get("speaker_id") or ""),
    )


def _container_dialogue_ids(store: Any, container_id: str, frames: list[Any]) -> list[str]:
    """Dialogue explicitly assigned to this container/picture sequence.

    Scanning every prose field for a ``dlg_`` token would turn a mention into an
    ownership claim.  Only the fields whose contract declares dialogue are
    mechanical graph pointers.
    """
    values: list[Any] = []
    for fields in [_fields(store, container_id), *(dict(frame.fields or {}) for frame in frames)]:
        values.extend((fields.get("dialogue"), fields.get("dialogue_ids")))
    return _ids(values, "spk_", "dlg_", "dlgx_")


def _frame_bindings(store: Any, frame: Any) -> dict[str, Any]:
    fields = dict(frame.fields or {})
    try:
        fields["resolved_surface"] = surface_for_frame(store, frame)
    except Exception:
        pass
    return picture_reference_bindings({"cid": frame.cid, **fields})


def _entities(
    store: Any,
    frame_ids: list[str],
    frame_by_id: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[Gap]]:
    """Resolve canonical entities while preserving per-anchor state/mode appearance."""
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
                "entity_id": cast_id,
                "kind": "cast",
                "age_ids": [],
                "state_ids": [],
                "condition_state_ids": [],
                "frame_ids": [],
                "appearances": [],
            })
            age_id = str(cast.get("age_id") or "")
            state_id = str(cast.get("state_id") or "")
            conditions = [str(cid) for cid in _graph_list(cast.get("condition_state_ids")) if str(cid or "")]
            if age_id and age_id not in row["age_ids"]:
                row["age_ids"].append(age_id)
            if state_id and state_id not in row["state_ids"]:
                row["state_ids"].append(state_id)
            for cid in conditions:
                if cid not in row["condition_state_ids"]:
                    row["condition_state_ids"].append(cid)
            if frame_id not in row["frame_ids"]:
                row["frame_ids"].append(frame_id)
            row["appearances"].append({
                "frame_id": frame_id,
                "age_id": age_id,
                "state_id": state_id,
                "condition_state_ids": conditions,
            })
            if not age_id:
                gaps.append(Gap("video_v2_cast_age_missing", frame_id, f"{cast_id} is visible but has no age binding"))
            if not state_id:
                gaps.append(Gap("video_v2_cast_state_missing", frame_id, f"{cast_id} is visible but has no canonical wardrobe/state binding"))
        for entity_id in bindings.get("presence", []):
            kind = "crowd" if str(entity_id).startswith("crd_") else "extra"
            row = rows.setdefault((kind, str(entity_id)), {
                "entity_id": str(entity_id),
                "kind": kind,
                "frame_ids": [],
                "appearances": [],
            })
            if frame_id not in row["frame_ids"]:
                row["frame_ids"].append(frame_id)
            row["appearances"].append({"frame_id": frame_id})
        for prop in bindings.get("props", []):
            prop_id = str(prop.get("prop_id") or "")
            if not prop_id:
                continue
            row = rows.setdefault(("prop", prop_id), {
                "entity_id": prop_id,
                "kind": "prop",
                "mode_ids": [],
                "frame_ids": [],
                "appearances": [],
            })
            mode_id = str(prop.get("mode_id") or "")
            if mode_id and mode_id not in row["mode_ids"]:
                row["mode_ids"].append(mode_id)
            if frame_id not in row["frame_ids"]:
                row["frame_ids"].append(frame_id)
            row["appearances"].append({"frame_id": frame_id, "mode_id": mode_id})
        for place in bindings.get("places", []):
            row = rows.setdefault(("place", str(place)), {
                "entity_id": str(place),
                "kind": "place",
                "frame_ids": [],
                "appearances": [],
            })
            if frame_id not in row["frame_ids"]:
                row["frame_ids"].append(frame_id)
            row["appearances"].append({"frame_id": frame_id})
    return list(rows.values()), gaps


def _voice_for(store: Any, cast_id: str, age_id: str = "") -> dict[str, str]:
    cast = _fields(store, cast_id)
    age = _fields(store, age_id) if age_id else {}
    card: dict[str, str] = {"cast_id": cast_id}
    if age_id:
        card["age_id"] = age_id
    for key in _VOICE_FIELDS:
        value = age.get(key) or cast.get(key)
        if value not in (None, ""):
            card[key] = str(value)
    return card


def _voices_for_clip(
    store: Any,
    owned_acting: list[dict[str, Any]],
    entities: list[dict[str, Any]],
    clip_id: str,
) -> tuple[list[dict[str, str]], list[Gap]]:
    """Resolve canonical voice cards for speaking featured cast only."""
    speakers = list(dict.fromkeys(
        row.get("speaker_id")
        for row in owned_acting
        if isinstance(row.get("speaker_id"), str) and row["speaker_id"].startswith("cast_")
    ))
    entities_by_id = {
        str(row.get("entity_id") or ""): row
        for row in entities
        if isinstance(row, dict) and row.get("entity_id")
    }
    cards: list[dict[str, str]] = []
    gaps: list[Gap] = []
    for speaker in speakers:
        entity = entities_by_id.get(speaker) or {}
        age_ids = [str(value) for value in _graph_list(entity.get("age_ids")) if str(value or "")]
        age_ids = list(dict.fromkeys(age_ids))
        if len(age_ids) > 1:
            gaps.append(Gap(
                "video_v2_voice_age_ambiguous",
                clip_id,
                f"{speaker} speaks while the clip spans multiple age baselines: {', '.join(age_ids)}",
            ))
            continue
        card = _voice_for(store, speaker, age_ids[0] if age_ids else "")
        missing = [key for key in _VOICE_FIELDS if not card.get(key)]
        if missing:
            gaps.append(Gap(
                "video_v2_voice_baseline_missing",
                clip_id,
                f"{speaker} missing canonical voice field(s): {', '.join(missing)}",
            ))
            continue
        cards.append(card)
    return cards, gaps


def _reference_ids(frame_ids: list[str], entities: list[dict[str, Any]]) -> set[str]:
    """Canonical ids Clip Planner may select, without selecting any of them."""
    found = set(frame_ids)
    for entity in entities:
        if not isinstance(entity, dict):
            continue
        for key in (
            "entity_id", "age_ids", "state_ids", "condition_state_ids",
            "mode_ids", "frame_ids",
        ):
            for item in _graph_list(entity.get(key)):
                if isinstance(item, str) and item:
                    found.add(item)
        for appearance in _graph_list(entity.get("appearances")):
            if not isinstance(appearance, dict):
                continue
            for key in ("frame_id", "age_id", "state_id", "mode_id"):
                item = appearance.get(key)
                if isinstance(item, str) and item:
                    found.add(item)
            for item in _graph_list(appearance.get("condition_state_ids")):
                if isinstance(item, str) and item:
                    found.add(item)
    return found


def _authored_references(
    value: Any,
    *,
    clip_id: str,
    allowed_ids: set[str],
    frame_roles: dict[str, str],
) -> tuple[Any, list[Gap]]:
    """Validate and preserve Clip Planner's ordered reference plan verbatim.

    Requiredness, role, and ordering affect provider execution.  They are agent
    decisions, not values packaging may derive from anchor or entity kind.
    Missing/malformed plans therefore remain visible and block readiness.
    """
    preserved = deepcopy(value)
    if not isinstance(value, dict):
        return preserved, [Gap(
            "video_v2_references_shape", clip_id,
            "references must be an agent-authored object with required and optional lists",
        )]

    gaps: list[Gap] = []
    seen: set[str] = set()
    for bucket, required in (("required", True), ("optional", False)):
        rows = value.get(bucket)
        if not isinstance(rows, list):
            gaps.append(Gap(
                "video_v2_references_shape", clip_id,
                f"references.{bucket} must be an agent-authored JSON list",
            ))
            continue
        for index, item in enumerate(rows):
            where = f"references.{bucket}[{index}]"
            if not isinstance(item, dict):
                gaps.append(Gap(
                    "video_v2_reference_row_shape", clip_id, f"{where} must be an object",
                ))
                continue
            reference_id = _strict_text(item.get("reference_id"))
            role = _strict_text(item.get("role"))
            authored_required = item.get("required")
            if not reference_id:
                gaps.append(Gap(
                    "video_v2_reference_id_missing", clip_id,
                    f"{where} must carry an authored string reference_id",
                ))
            elif reference_id not in allowed_ids:
                gaps.append(Gap(
                    "video_v2_reference_outside_clip", clip_id,
                    f"{where} names {reference_id}, which is not bound to this clip",
                ))
            elif reference_id in seen:
                gaps.append(Gap(
                    "video_v2_reference_duplicate", clip_id,
                    f"{reference_id} appears more than once in the authored reference plan",
                ))
            else:
                seen.add(reference_id)
            if not role:
                gaps.append(Gap(
                    "video_v2_reference_role_missing", clip_id,
                    f"{where} must carry an authored string role",
                ))
            elif role not in _REFERENCE_ROLES:
                gaps.append(Gap(
                    "video_v2_reference_role_unknown", clip_id,
                    f"{where} carries unknown reference role {role!r}",
                ))
            if reference_id in frame_roles:
                if role and role != frame_roles[reference_id]:
                    gaps.append(Gap(
                        "video_v2_frame_reference_role", clip_id,
                        f"{reference_id} reference role {role!r} does not match its authored clip role {frame_roles[reference_id]!r}",
                    ))
            if not isinstance(authored_required, bool) or authored_required is not required:
                gaps.append(Gap(
                    "video_v2_reference_requirement", clip_id,
                    f"{where}.required must be the authored boolean {str(required).lower()}",
                ))
    return preserved, gaps


def _clip_binds_cast(
    store: Any,
    entities: list[dict[str, Any]],
    frame_ids: list[str],
    frame_by_id: dict[str, Any],
) -> bool:
    """Whether a cast subject is bound to this clip.

    Read from the resolved ``entities`` first — it is already the aggregate of
    every owned frame's ``picture_reference_bindings`` — and, only if that is
    empty, from the opening frame's own bindings directly. The second read is
    not a fallback for a different answer; ``entities`` is derived from exactly
    these bindings, so it exists to stay correct even if a caller ever passes
    an ``entities`` list assembled a different way.
    """
    if any(isinstance(entity, dict) and entity.get("kind") == "cast" for entity in entities):
        return True
    if not frame_ids:
        return False
    opening_frame = frame_by_id.get(frame_ids[0])
    if opening_frame is None:
        return False
    return bool(_frame_bindings(store, opening_frame).get("cast"))


def _clip_reference_advisories(
    store: Any,
    clip_id: str,
    references: Any,
    entities: list[dict[str, Any]],
    frame_ids: list[str],
    frame_by_id: dict[str, Any],
) -> list[dict[str, str]]:
    """Advisory only: a clip authored with no image conditioning at all.

    Never a :class:`Gap` and never folded into ``blocking_findings`` or
    ``provider_ready`` — an empty reference plan is a legitimate authored
    decision on plenty of clips (a wide establishing shot, an unpeopled
    cutaway). It is only worth flagging when the clip's own cast binding says
    a subject is on screen and the provider still has nothing to condition
    that subject's likeness on. The take is still playable; this is a
    prompt-tuning signal for whoever authored ``references``, the same way
    Motion's advisory findings are.
    """
    required = references.get("required") if isinstance(references, dict) else None
    optional = references.get("optional") if isinstance(references, dict) else None
    if required or optional:
        return []
    if not _clip_binds_cast(store, entities, frame_ids, frame_by_id):
        return []
    return [{
        "kind": "clip_references_empty",
        "where": clip_id,
        "detail": (
            f"{clip_id} authored no references.required or references.optional "
            "though a cast subject is bound to this clip"
        ),
    }]


def compile_container_v2(
    store: Any,
    container_id: str,
    frames: list[Any],
    *,
    sequence_start: int = 0,
) -> tuple[PackageResult, int]:
    """Validate and serialize one authored Video v2 container without repair."""
    # ``sequence_start`` is retained for source compatibility only.  A previous
    # compiler used it to mint a scope-wide clip sequence.  Clip Planner cannot
    # see sibling containers, so that number was never agent-authored.  Manifest
    # list order now composes authored container order with each Planner-local
    # sequence; the package field itself preserves the latter exactly.
    del sequence_start
    out = PackageResult()
    frames = sorted(
        frames,
        key=lambda frame: (
            _strict_int(dict(frame.fields or {}).get("delivery_order")) is None,
            _strict_int(dict(frame.fields or {}).get("delivery_order")) or 0,
            frame.cid,
        ),
    )
    opener_id, opener = _canonical_opener(store, frames)
    intent_leaves: list[tuple[str, tuple[str, ...]]] = []
    for frame in frames:
        video_id = f"video_{frame.cid}"
        fields = _fields(store, video_id)
        present = tuple(
            key for key in (CLIP_PLAN_FIELD, ACTING_PLAN_FIELD, MOTION_PLAN_FIELD)
            if key in fields
        )
        if present:
            intent_leaves.append((video_id, present))
    for video_id, present in intent_leaves:
        if video_id == opener_id:
            continue
        out.gaps.append(Gap(
            "video_v2_field_on_non_opener", container_id,
            f"{video_id} carries {', '.join(present)}; all v2 layers must be authored on explicit opener {opener_id}",
        ))

    expected_frames = [frame.cid for frame in frames]
    frame_by_id = {frame.cid: frame for frame in frames}
    frame_position = {frame_id: index for index, frame_id in enumerate(expected_frames)}
    frame_orders: dict[str, int] = {}
    seen_frame_orders: set[int] = set()
    for frame in frames:
        order = _strict_int(dict(frame.fields or {}).get("delivery_order"))
        if order is None or order <= 0:
            out.gaps.append(Gap(
                "video_v2_frame_delivery_order", container_id,
                f"{frame.cid} must carry an authored positive integer delivery_order",
            ))
            continue
        if order in seen_frame_orders:
            out.gaps.append(Gap(
                "video_v2_frame_delivery_order_duplicate", container_id,
                f"delivery_order {order} is duplicated in this container",
            ))
        seen_frame_orders.add(order)
        frame_orders[frame.cid] = order
    if frame_orders and sorted(frame_orders.values()) != list(range(1, len(frames) + 1)):
        out.gaps.append(Gap(
            "video_v2_frame_delivery_order_sequence", container_id,
            "Frame delivery_order must be the authored contiguous sequence 1..N",
        ))

    clip_plan = opener.get(CLIP_PLAN_FIELD)
    if not isinstance(clip_plan, dict) or not clip_plan:
        if intent_leaves:
            out.gaps.append(Gap(
                "video_v2_clip_plan_shape", container_id,
                f"{opener_id} must carry a non-empty agent-authored {CLIP_PLAN_FIELD} object",
            ))
        return out, 0

    acting_plan = opener.get(ACTING_PLAN_FIELD)
    motion_plan = opener.get(MOTION_PLAN_FIELD)
    if not isinstance(acting_plan, dict) or not acting_plan:
        out.gaps.append(Gap("video_v2_acting_missing", container_id, f"{opener_id} has no usable {ACTING_PLAN_FIELD}"))
        acting_plan = {}
    if not isinstance(motion_plan, dict) or not motion_plan:
        out.gaps.append(Gap("video_v2_motion_missing", container_id, f"{opener_id} has no usable {MOTION_PLAN_FIELD}"))
        motion_plan = {}

    for field, value, expected_format in (
        (CLIP_PLAN_FIELD, clip_plan, "storyatom.video_clip_plan.v2"),
        (ACTING_PLAN_FIELD, acting_plan, "storyatom.video_acting_plan.v2"),
        (MOTION_PLAN_FIELD, motion_plan, "storyatom.video_motion_plan.v2"),
    ):
        if not value:
            continue
        if _strict_text(value.get("format")) != expected_format:
            out.gaps.append(Gap(
                "video_v2_plan_format", container_id,
                f"{field}.format must be exactly {expected_format}",
            ))
        if _strict_text(value.get("container_id")) != container_id:
            out.gaps.append(Gap(
                "video_v2_plan_container", container_id,
                f"{field}.container_id must be exactly {container_id}",
            ))

    clips_value = clip_plan.get("clips")
    clips = [dict(row) for row in clips_value if isinstance(row, dict)] if isinstance(clips_value, list) else []
    if clips:
        # The stored plan already carries every effective line (the runner
        # completes it when Clip Planner writes). This is the safety net for
        # plans stored before that: place any line still missing so
        # ownership stays complete, but never grow a clock Motion never saw.
        clips = complete_clip_speech(store, container_id, frames, clips, grow_extension=False)
    if not isinstance(clips_value, list):
        out.gaps.append(Gap("video_v2_clips_shape", container_id, "clips must be an authored JSON list"))
    else:
        for index, row in enumerate(clips_value):
            if not isinstance(row, dict):
                out.gaps.append(Gap(
                    "video_v2_clip_row_shape", container_id,
                    f"clips[{index}] must be an authored JSON object",
                ))
    declared_count = _strict_int(clip_plan.get("clip_count"))
    if declared_count is None:
        out.gaps.append(Gap("video_v2_clip_count", container_id, "clip_count must be an authored integer"))
    elif declared_count != len(clips):
        out.gaps.append(Gap("video_v2_clip_count", container_id, f"clip_count {declared_count} != clips length {len(clips)}"))

    all_owned: list[str] = []
    clip_ids: list[str] = []
    sequences: list[int] = []
    rows_by_sequence: list[tuple[int, list[str]]] = []
    valid_rows: list[tuple[dict[str, Any], str, int]] = []

    for row_index, row in enumerate(clips):
        clip_id = _strict_text(row.get("clip_id"))
        sequence = _strict_int(row.get("sequence"))
        if not clip_id:
            out.gaps.append(Gap("video_v2_clip_id_missing", container_id, f"clips[{row_index}] must carry an authored string clip_id"))
        else:
            clip_ids.append(clip_id)
        if sequence is None or sequence <= 0:
            out.gaps.append(Gap("video_v2_sequence_missing", clip_id or container_id, "sequence must be an authored positive integer"))
        else:
            sequences.append(sequence)

        frame_rows_value = row.get("frames")
        frame_rows = [dict(item) for item in frame_rows_value if isinstance(item, dict)] if isinstance(frame_rows_value, list) else []
        if not isinstance(frame_rows_value, list):
            out.gaps.append(Gap("video_v2_frames_shape", clip_id or container_id, "frames must be an authored JSON list"))
        else:
            for frame_index, item in enumerate(frame_rows_value):
                if not isinstance(item, dict):
                    out.gaps.append(Gap(
                        "video_v2_frame_row_shape", clip_id or container_id,
                        f"frames[{frame_index}] must be an authored JSON object",
                    ))
        if len(frame_rows) not in (1, 2):
            out.gaps.append(Gap(
                "video_v2_frame_clip_cardinality",
                clip_id or container_id,
                f"one logical clip owns its opening frame and at most one terminal frame; got {len(frame_rows)}",
            ))
        frame_ids: list[str] = []
        roles: list[str] = []
        for frame_index, item in enumerate(frame_rows):
            frame_id = _strict_text(item.get("frame_id"))
            role = _strict_text(item.get("role"))
            authored_order = _strict_int(item.get("order"))
            if not frame_id:
                out.gaps.append(Gap("video_v2_frame_id_missing", clip_id or container_id, f"frames[{frame_index}] has no authored string frame_id"))
                continue
            frame_ids.append(frame_id)
            all_owned.append(frame_id)
            roles.append(role)
            if frame_id not in frame_by_id:
                out.gaps.append(Gap("video_v2_frame_outside_container", container_id, f"{frame_id} is not an approved frame in this container"))
            elif authored_order is None or authored_order <= 0:
                out.gaps.append(Gap(
                    "video_v2_frame_order_missing", clip_id or container_id,
                    f"{frame_id} must carry an authored positive integer order",
                ))
            elif authored_order != frame_index + 1:
                out.gaps.append(Gap(
                    "video_v2_frame_order_mismatch", clip_id or container_id,
                    f"{frame_id} order {authored_order} != clip-local order {frame_index + 1}",
                ))
            if role not in _ANCHOR_ROLES:
                out.gaps.append(Gap("video_v2_anchor_role", clip_id or container_id, f"{frame_id} has invalid authored role {role!r}"))

        positions = [frame_position[frame_id] for frame_id in frame_ids if frame_id in frame_position]
        if positions and positions != sorted(positions):
            out.gaps.append(Gap("video_v2_frame_order", clip_id or container_id, "clip frames are not in canonical delivery order"))
        if positions and positions != list(range(positions[0], positions[0] + len(positions))):
            out.gaps.append(Gap("video_v2_frame_noncontiguous", clip_id or container_id, "one logical clip must own consecutive canonical frames"))
        if roles and roles[0] != "opening_anchor":
            out.gaps.append(Gap("video_v2_opening_anchor", clip_id or container_id, "first frame must be opening_anchor"))
        if len(roles) > 1 and roles[-1] != "terminal_anchor":
            out.gaps.append(Gap("video_v2_terminal_anchor", clip_id or container_id, "multi-anchor clip must end on terminal_anchor"))
        if len(roles) > 2 and any(role != "intermediate_anchor" for role in roles[1:-1]):
            out.gaps.append(Gap("video_v2_intermediate_anchor", clip_id or container_id, "interior clip frames must be intermediate_anchor"))

        primary = _strict_int(row.get("primary_duration_s"))
        extension = _strict_int(row.get("extension_budget_s"))
        if primary is None or not PRIMARY_MIN_S <= primary <= PRIMARY_MAX_S:
            out.gaps.append(Gap("video_v2_primary_duration", clip_id or container_id, f"primary_duration_s must be an authored integer {PRIMARY_MIN_S}..{PRIMARY_MAX_S}"))
        if extension is None or (extension != 0 and not EXTENSION_MIN_S <= extension <= EXTENSION_MAX_S):
            out.gaps.append(Gap("video_v2_extension_duration", clip_id or container_id, f"extension_budget_s must be an authored 0 or integer {EXTENSION_MIN_S}..{EXTENSION_MAX_S}"))

        if sequence is not None:
            rows_by_sequence.append((sequence, frame_ids))
        if clip_id and sequence is not None and sequence > 0:
            valid_rows.append((row, clip_id, sequence))

    counts = Counter(all_owned)
    for frame_id in expected_frames:
        if counts[frame_id] == 0:
            out.gaps.append(Gap("video_v2_frame_unowned", container_id, f"{frame_id} belongs to no clip"))
        elif counts[frame_id] > 1:
            out.gaps.append(Gap("video_v2_frame_duplicated", container_id, f"{frame_id} belongs to {counts[frame_id]} clips"))
    if len(clip_ids) != len(set(clip_ids)):
        out.gaps.append(Gap("video_v2_clip_id_duplicate", container_id, "clip_id values must be unique"))
    if len(sequences) != len(set(sequences)):
        out.gaps.append(Gap("video_v2_sequence_duplicate", container_id, "sequence values must be unique"))
    if sequences and sorted(sequences) != list(range(1, len(clips) + 1)):
        out.gaps.append(Gap(
            "video_v2_sequence_range", container_id,
            "Planner sequence must be the authored contiguous sequence 1..N",
        ))
    if rows_by_sequence:
        flattened = [frame_id for _seq, frame_ids in sorted(rows_by_sequence) for frame_id in frame_ids]
        if flattened != expected_frames:
            out.gaps.append(Gap("video_v2_clip_partition_order", container_id, "Planner clip sequence does not reproduce canonical frame order exactly"))

    valid_clip_ids = set(clip_ids)
    canonical_dialogue = list(
        effective_speech_tags(store, container_id, frames)
    )
    canonical_dialogue_text = {
        cid: _dialogue(store, cid)[0]
        for cid in canonical_dialogue
    }
    acting_value = acting_plan.get("dialogue_ownership") if acting_plan else None
    acting = [dict(row) for row in acting_value if isinstance(row, dict)] if isinstance(acting_value, list) else []
    if acting_plan and not isinstance(acting_value, list):
        out.gaps.append(Gap("video_v2_acting_shape", container_id, "dialogue_ownership must be an authored JSON list"))
    elif isinstance(acting_value, list):
        for index, row in enumerate(acting_value):
            if not isinstance(row, dict):
                out.gaps.append(Gap(
                    "video_v2_acting_row_shape", container_id,
                    f"dialogue_ownership[{index}] must be an authored JSON object",
                ))
    acting_counts = Counter(
        row.get("dialogue_id")
        for row in acting
        if isinstance(row.get("dialogue_id"), str) and row.get("dialogue_id")
    )
    for assignment in acting:
        dialogue_id = _strict_text(assignment.get("dialogue_id"))
        assigned_clip = _strict_text(assignment.get("clip_id"))
        if assigned_clip not in valid_clip_ids:
            out.gaps.append(Gap(
                "video_v2_dialogue_clip_unknown",
                container_id,
                f"{dialogue_id or '(dialogue without id)'} is assigned to {assigned_clip or '(no clip)'}, which Clip Planner did not emit",
            ))
    for cid in canonical_dialogue:
        if acting_counts[cid] == 0:
            out.gaps.append(Gap("video_v2_dialogue_unowned", container_id, f"{cid} is not assigned to any provider invocation"))
        elif acting_counts[cid] > 1:
            out.gaps.append(Gap("video_v2_dialogue_duplicated", container_id, f"{cid} is assigned {acting_counts[cid]} times"))
    for cid in acting_counts:
        if cid not in canonical_dialogue:
            out.gaps.append(Gap("video_v2_dialogue_outside_container", container_id, f"{cid} is assigned but not represented by this container"))

    motion_value = motion_plan.get("clips") if motion_plan else None
    motion_rows = [dict(row) for row in motion_value if isinstance(row, dict)] if isinstance(motion_value, list) else []
    if motion_plan and not isinstance(motion_value, list):
        out.gaps.append(Gap("video_v2_motion_shape", container_id, "motion clips must be an authored JSON list"))
    elif isinstance(motion_value, list):
        for index, row in enumerate(motion_value):
            if not isinstance(row, dict):
                out.gaps.append(Gap(
                    "video_v2_motion_row_shape", container_id,
                    f"motion clips[{index}] must be an authored JSON object",
                ))
    motion_counts = Counter(
        row.get("clip_id")
        for row in motion_rows
        if isinstance(row.get("clip_id"), str) and row.get("clip_id")
    )
    for motion_clip, count in motion_counts.items():
        if motion_clip not in valid_clip_ids:
            out.gaps.append(Gap("video_v2_motion_clip_unknown", container_id, f"Motion row targets {motion_clip}, which Clip Planner did not emit"))
        if count > 1:
            out.gaps.append(Gap("video_v2_motion_clip_duplicate", container_id, f"Motion authored {count} rows for {motion_clip}"))
    motion_by_clip = {
        row["clip_id"]: row
        for row in motion_rows
        if isinstance(row.get("clip_id"), str) and row.get("clip_id")
    }

    container_gaps = [gap for gap in out.gaps if gap.where == container_id]
    container_wide_gap_kinds = {gap.kind for gap in container_gaps}
    structural_gaps_by_clip = {
        clip_id: [gap for gap in out.gaps if gap.where == clip_id]
        for clip_id in valid_clip_ids
    }
    last_sequence = 0

    for row, clip_id, logical_sequence in sorted(valid_rows, key=lambda item: item[2]):
        last_sequence = logical_sequence
        frame_rows_value = row.get("frames")
        frame_rows = [dict(item) for item in frame_rows_value if isinstance(item, dict)] if isinstance(frame_rows_value, list) else []
        frame_ids = [item["frame_id"] for item in frame_rows if isinstance(item.get("frame_id"), str) and item.get("frame_id")]
        local_gaps: list[Gap] = []

        expected_event_ids, expected_movement_ids = _clip_edge_ids(
            store, frame_ids, frame_by_id,
        )
        for frame_id in frame_ids:
            frame = frame_by_id.get(frame_id)
            if frame is not None and not _strict_text(dict(frame.fields or {}).get("evt_id")):
                local_gaps.append(Gap(
                    "video_v2_anchor_event_missing", clip_id,
                    f"{frame_id} has no exact authored evt_id/picture-unit binding",
                ))

        # These are mechanically gathered package edges, not agent-authored
        # decisions. Preserve any older redundant hints separately for
        # observability, but never let a stale copy override or block the exact
        # owned-frame projection.
        event_ids = expected_event_ids
        movement_ids = expected_movement_ids
        authored_edge_hints = {
            "event_ids": deepcopy(row.get("event_ids")),
            "movement_ids": deepcopy(row.get("movement_ids")),
        }

        primary_s = _strict_int(row.get("primary_duration_s"))
        extension_s = _strict_int(row.get("extension_budget_s"))
        if primary_s is None or not PRIMARY_MIN_S <= primary_s <= PRIMARY_MAX_S:
            local_gaps.append(Gap("video_v2_primary_duration", clip_id, f"primary_duration_s must be an authored integer {PRIMARY_MIN_S}..{PRIMARY_MAX_S}"))
        if extension_s is None or (extension_s != 0 and not EXTENSION_MIN_S <= extension_s <= EXTENSION_MAX_S):
            local_gaps.append(Gap("video_v2_extension_duration", clip_id, f"extension_budget_s must be an authored 0 or integer {EXTENSION_MIN_S}..{EXTENSION_MAX_S}"))

        owned_acting: list[dict[str, Any]] = []
        for assignment in acting:
            if assignment.get("clip_id") != clip_id:
                continue
            cid = _strict_text(assignment.get("dialogue_id"))
            segment = _strict_text(assignment.get("segment"))
            planned_speaker = _strict_text(assignment.get("speaker_id"))
            if segment not in {"primary", "extension"}:
                local_gaps.append(Gap("video_v2_dialogue_segment", clip_id, f"{cid or '(dialogue without id)'} has invalid segment {segment!r}"))
                continue
            text, canonical_speaker = _dialogue(store, cid)
            if not text:
                local_gaps.append(Gap("video_v2_dialogue_text_missing", clip_id, f"{cid} has no canonical text"))
            if canonical_speaker and planned_speaker != canonical_speaker:
                local_gaps.append(Gap("video_v2_dialogue_speaker", clip_id, f"{cid} canonical speaker {canonical_speaker} != planned {planned_speaker}"))
            line_row = effective_dialogue_row(
                store,
                cid,
                planned_speaker or canonical_speaker,
            )
            start_s = _strict_number(assignment.get("start_s"))
            end_s = _strict_number(assignment.get("end_s"))
            if start_s is None or end_s is None or start_s < 0 or end_s <= start_s:
                local_gaps.append(Gap("video_v2_dialogue_timing", clip_id, f"{cid} timestamps must be authored JSON numbers with a positive span"))
            overlap = assignment.get("overlap_with")
            if overlap is not None and not isinstance(overlap, list):
                local_gaps.append(Gap("video_v2_overlap_shape", clip_id, f"{cid} overlap_with must be a JSON list when present"))
            owned_acting.append({
                "dialogue_id": cid,
                "speaker_id": planned_speaker,
                "speaker_name": line_row.get("speaker_name"),
                "text": text,
                "tone": line_row.get("tone"),
                "line_delivery": line_row.get("delivery"),
                "voice": line_row.get("voice"),
                "start_s": assignment.get("start_s"),
                "end_s": assignment.get("end_s"),
                "delivery": assignment.get("delivery"),
                "pause_before_s": assignment.get("pause_before_s"),
                "reaction_after_s": assignment.get("reaction_after_s"),
                "overlap_with": assignment.get("overlap_with"),
                "segment": segment,
            })

        motion_row = motion_by_clip.get(clip_id)
        if not isinstance(motion_row, dict):
            local_gaps.append(Gap("video_v2_motion_direction", clip_id, "Motion must author exactly one row for this Planner clip"))
            motion_row = {}
        primary_motion = motion_row.get("primary") if isinstance(motion_row.get("primary"), dict) else None
        if primary_motion is None:
            local_gaps.append(Gap("video_v2_motion_primary_shape", clip_id, "primary Motion must be an authored object"))
            primary_motion = {}
        direction = _strict_text(primary_motion.get("direction"))
        if not direction:
            local_gaps.append(Gap("video_v2_motion_direction", clip_id, "primary motion direction is missing"))
        primary_timeline = primary_motion.get("timeline")
        if primary_timeline is not None and not isinstance(primary_timeline, list):
            local_gaps.append(Gap("video_v2_motion_timeline_shape", clip_id, "primary motion timeline must be a JSON list when present"))

        extension_motion = motion_row.get("extension")
        extension_direction = ""
        extension_timeline: Any = None
        if extension_s and extension_s > 0:
            if not isinstance(extension_motion, dict):
                local_gaps.append(Gap("video_v2_extension_motion", clip_id, "extension budget requires an authored extension Motion object"))
            else:
                extension_direction = _strict_text(extension_motion.get("direction"))
                if not extension_direction:
                    local_gaps.append(Gap("video_v2_extension_motion", clip_id, "logical extension has no authored motion direction"))
                extension_timeline = extension_motion.get("timeline")
                if extension_timeline is not None and not isinstance(extension_timeline, list):
                    local_gaps.append(Gap("video_v2_extension_timeline_shape", clip_id, "extension motion timeline must be a JSON list when present"))

        for dialogue_id in _motion_repeats_dialogue(motion_row, canonical_dialogue_text):
            local_gaps.append(Gap(
                "video_v2_motion_quotes_dialogue", clip_id,
                f"Motion repeats exact canonical text for {dialogue_id}; dialogue enters the provider request only through Acting",
            ))

        entities, entity_gaps = _entities(store, frame_ids, frame_by_id)
        local_gaps.extend(entity_gaps)
        voices, voice_gaps = _voices_for_clip(store, owned_acting, entities, clip_id)
        local_gaps.extend(voice_gaps)
        references, reference_gaps = _authored_references(
            row.get("references"),
            clip_id=clip_id,
            allowed_ids=_reference_ids(frame_ids, entities),
            frame_roles={
                _strict_text(item.get("frame_id")): _strict_text(item.get("role"))
                for item in frame_rows
                if _strict_text(item.get("frame_id"))
            },
        )
        local_gaps.extend(reference_gaps)
        advisories = _clip_reference_advisories(
            store, clip_id, references, entities, frame_ids, frame_by_id,
        )
        primary_dialogue = [item for item in owned_acting if item["segment"] == "primary"]
        extension_dialogue = [item for item in owned_acting if item["segment"] == "extension"]

        tail_state = row.get("tail_state")
        if tail_state is not None and not isinstance(tail_state, dict):
            local_gaps.append(Gap("video_v2_tail_state_shape", clip_id, "tail_state must be an authored JSON object when present"))

        structural_gaps = structural_gaps_by_clip.get(clip_id, [])
        provider_ready = (
            not structural_gaps
            and not local_gaps
            and not container_wide_gap_kinds
            and bool(acting_plan)
            and bool(motion_plan)
        )
        blocking = [*container_gaps, *structural_gaps, *local_gaps]
        anchor_contexts = _anchor_contexts(store, frame_rows, frame_by_id)
        package = {
            "schema": VIDEO_SCHEMA,
            "package_kind": "clip",
            "package_id": clip_id,
            "clip_id": clip_id,
            "container_id": container_id,
            "sequence": last_sequence,
            "logical_sequence": logical_sequence,
            "frames": frame_rows,
            "frames_consumed": frame_ids,
            "opening_anchor_context": anchor_contexts[0] if anchor_contexts else None,
            "anchor_contexts": anchor_contexts,
            "duration_s": row.get("primary_duration_s"),
            "event_ids": event_ids,
            "movement_ids": movement_ids,
            "authored_edge_hints": authored_edge_hints,
            "entities": entities,
            "voices": voices,
            "acting": {"dialogue": primary_dialogue},
            "motion": {
                "direction": primary_motion.get("direction"),
                "timeline": primary_timeline,
            },
            "extension": {
                "budget_s": row.get("extension_budget_s"),
                "dialogue": extension_dialogue,
                "motion_direction": extension_motion.get("direction") if isinstance(extension_motion, dict) else None,
                "timeline": extension_timeline,
            },
            "references": references,
            "advisories": advisories,
            "tail_state": tail_state,
            "provider_ready": provider_ready,
            "blocking_findings": [
                {"kind": gap.kind, "where": gap.where, "detail": gap.detail}
                for gap in blocking
            ],
        }
        out.packages.append(package)
        out.gaps.extend(local_gaps)

    return out, last_sequence
