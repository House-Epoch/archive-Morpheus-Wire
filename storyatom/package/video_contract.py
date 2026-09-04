"""Structural contract shared by layered Story Atom Video v2 stages.

This module validates whether prior agent emits are usable by the next layer.
It never repairs or coerces agent output. A malformed authored value remains a
problem on emit rather than being rewritten into shape. Intake helpers inspect
prior-layer shape; they do not block packing or the provider call.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from storyatom import canon
from storyatom.package.scoped import scoped
from storyatom.package.speech_tags import speech_tags_for_dialogue
from storyatom.package.video_prompt import frames_for_container

VIDEO_LAYER_FIELDS: dict[str, tuple[str, ...]] = {
    "clip_planner_agent": ("video_clip_plan_v2",),
    # One performance call owns both the spoken ledger and the direction; the
    # two value formats below are unchanged, which is what the consumer reads.
    "video_performance_agent": ("video_acting_plan_v2", "video_motion_plan_v2"),
}
VIDEO_LAYER_FORMATS: dict[str, str] = {
    "video_clip_plan_v2": "storyatom.video_clip_plan.v2",
    "video_acting_plan_v2": "storyatom.video_acting_plan.v2",
    "video_motion_plan_v2": "storyatom.video_motion_plan.v2",
}
VIDEO_LAYER_REQUIRES: dict[str, tuple[str, ...]] = {
    "clip_planner_agent": (),
    "video_performance_agent": ("video_clip_plan_v2",),
}
_ANCHOR_ROLES = frozenset({"opening_anchor", "intermediate_anchor", "terminal_anchor"})
_REFERENCE_ROLES = _ANCHOR_ROLES | frozenset({
    "cast_state",
    "cast_identity",
    "extra_identity",
    "prop_reference",
    "prop_state",
    "location_reference",
})


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _number(value: Any) -> float | int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        # Extremely large JSON integers are valid Python ints but cannot be
        # represented by provider/runtime clocks. Reject them as malformed
        # authored timing rather than letting a later float conversion overflow.
        return value if value.bit_length() <= 1024 else None
    if isinstance(value, float) and math.isfinite(value):
        return value
    return None


def _delivery_order(node: Any) -> tuple[bool, int, str]:
    fields = dict(getattr(node, "fields", None) or {})
    raw = fields.get("delivery_order")
    order = raw if isinstance(raw, int) and not isinstance(raw, bool) else None
    return (order is None, order or 0, str(getattr(node, "cid", "")))


def frame_container_id(frame_or_cid: Any, fields: dict[str, Any] | None = None) -> str:
    """Return a picture's explicitly authored wave-4 owner, or no answer."""
    values = fields
    if values is None and hasattr(frame_or_cid, "fields"):
        raw = getattr(frame_or_cid, "fields")
        values = dict(raw or {}) if isinstance(raw, dict) else {}
    values = values or {}
    explicit = values.get("container_id") or values.get("scene_id") or values.get("page_id")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    return ""


def _pictures_for_container(view: Any, subject: str) -> list[Any]:
    """Return the approved picture sequence for a scene/cut/page container.

    Film/trailer scopes use ``frame_`` nodes. Comic scope composes ``panel_``
    nodes at wave 5 and intentionally skips wave 6, so a page must be able to
    drive the same layered Video contract without inventing nonexistent frames.
    """
    frames = frames_for_container(view, subject)
    if frames:
        return frames
    found: list[Any] = []
    for node in view.nodes(prefix="panel_"):
        if frame_container_id(node) == subject:
            found.append(node)
    found.sort(key=_delivery_order)
    return found


def canonical_video_context(
    store: Any,
    subject: str | None,
    scope: str | None = None,
) -> tuple[Any, list[Any], Any | None]:
    """Return ``(scoped view, ordered pictures, canonical opener video leaf)``.

    Re-scoping always starts from the base store. Nesting two different
    ``ScopedStore`` views intersects their filters and can silently erase the
    requested branch.
    """
    if scope is None or getattr(store, "scope", None) == scope:
        view: Any = store
    else:
        view = scoped(getattr(store, "base", store), scope)
    if not subject:
        return view, [], None
    pictures = _pictures_for_container(view, subject)
    opener = view.node(f"video_{pictures[0].cid}") if pictures else None
    return view, pictures, opener


def ensure_video_plan_mailbox(
    store: Any,
    subject: str | None,
    scope: str | None = None,
    *,
    run: str = "mailbox",
) -> Any | None:
    """Guarantee a ``video_{first picture}`` mailbox for this container's clip plan.

    Clip Planner authors from the scene's approved frames. The ``video_`` leaf is
    only the patch target those later Video layers share. If wave-8 assemble did
    not write it, mint the same mechanical mailbox so planning can proceed.
    """
    view, pictures, opener = canonical_video_context(store, subject, scope)
    if opener is not None or not pictures or not subject:
        return opener
    picture = pictures[0]
    cid = f"video_{picture.cid}"
    writer = getattr(store, "base", store)
    writer.write_node(
        cid=cid,
        type="video",
        wave="8",
        authored_by="assemble",
        run=run,
        scope=getattr(picture, "scope", None),
        fields={
            "of": f"media_{picture.cid}",
            "picture": picture.cid,
            "kind": "video",
            "container_id": subject,
        },
        tags={"wave": "8", "kind": "render", "authored_by": "assemble"},
    )
    return view.node(cid) or writer.node(cid)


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


def _reworded_speech_ids(view: Any, value: Any) -> set[str]:
    """Speech units a ``dlgx_.rewords`` pointer replaces.

    Preferred target is a ``spk_`` tag. A leftover parent ``dlg_`` still expands
    to every mechanical child so old graphs keep a closed production set.
    """
    from storyatom.package.speech_tags import speech_tags_for_dialogue

    out: set[str] = set()
    for cid in _ids(value, "spk_", "dlg_"):
        if cid.startswith("spk_"):
            out.add(cid)
            continue
        out.add(cid)
        out.update(speech_tags_for_dialogue(view, cid))
    return out


def _clip_plan_problems(plan: dict[str, Any], frames: list[Any]) -> list[str]:
    problems: list[str] = []
    rows = plan.get("clips")
    if not isinstance(rows, list) or not rows:
        return ["video_clip_plan_v2.clips must be a non-empty authored JSON list"]

    expected = [frame.cid for frame in frames]
    position = {cid: index for index, cid in enumerate(expected)}
    declared_container = _text(plan.get("container_id"))
    frame_orders: dict[str, int] = {}
    order_counts: Counter[int] = Counter()
    for frame in frames:
        owner = frame_container_id(frame)
        if not owner:
            problems.append(f"{frame.cid} has no agent-authored container_id/scene_id/page_id")
        elif declared_container and owner != declared_container:
            problems.append(
                f"{frame.cid} declares owner {owner}, not Planner container {declared_container}"
            )
        value = dict(frame.fields or {}).get("delivery_order")
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            problems.append(f"{frame.cid} must carry an authored positive integer delivery_order")
            continue
        frame_orders[frame.cid] = value
        order_counts[value] += 1
    for order, count in order_counts.items():
        if count > 1:
            problems.append(f"Frame delivery_order {order} is duplicated {count} times")
    if frame_orders and sorted(frame_orders.values()) != list(range(1, len(frames) + 1)):
        problems.append("Frame delivery_order must be the authored contiguous sequence 1..N")
    declared_count = plan.get("clip_count")
    if not isinstance(declared_count, int) or isinstance(declared_count, bool):
        problems.append("video_clip_plan_v2.clip_count must be an authored integer")
    elif declared_count != len(rows):
        problems.append(f"video_clip_plan_v2.clip_count must equal clips length {len(rows)}")

    ids: list[str] = []
    sequences: list[int] = []
    owned: list[str] = []
    ordered_rows: list[tuple[int, list[str]]] = []
    speech_ids: list[str] = []

    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            problems.append(f"video_clip_plan_v2.clips[{index}] is not an object")
            continue

        clip_id = _text(row.get("clip_id"))
        if not clip_id:
            problems.append(f"video_clip_plan_v2.clips[{index}] has no authored string clip_id")
        else:
            ids.append(clip_id)

        sequence = row.get("sequence")
        valid_sequence = isinstance(sequence, int) and not isinstance(sequence, bool) and sequence > 0
        if not valid_sequence:
            problems.append(f"{clip_id or f'clips[{index}]'} has no authored positive integer sequence")
        else:
            sequences.append(sequence)

        frame_rows = row.get("frames")
        if not isinstance(frame_rows, list) or not frame_rows:
            problems.append(f"{clip_id or f'clips[{index}]'} has no authored frames[]")
            continue
        if len(frame_rows) not in (1, 2):
            problems.append(
                f"{clip_id or f'clips[{index}]'} frames[] has {len(frame_rows)} "
                "frames; a clip owns its opening frame and at most one terminal frame"
            )

        frame_ids: list[str] = []
        roles: list[str] = []
        for frame_index, item in enumerate(frame_rows):
            if not isinstance(item, dict):
                problems.append(f"{clip_id or f'clips[{index}]'} frames[{frame_index}] is not an object")
                continue
            frame_id = _text(item.get("frame_id"))
            role = _text(item.get("role"))
            authored_order = item.get("order")
            if not frame_id:
                problems.append(f"{clip_id or f'clips[{index}]'} frames[{frame_index}] has no authored string frame_id")
                continue
            frame_ids.append(frame_id)
            roles.append(role)
            owned.append(frame_id)
            if frame_id not in position:
                problems.append(f"{clip_id}: {frame_id} is outside the canonical container")
            if not isinstance(authored_order, int) or isinstance(authored_order, bool) or authored_order <= 0:
                problems.append(f"{clip_id}: {frame_id} has no authored positive integer order")
            elif authored_order != len(frame_ids):
                problems.append(
                    f"{clip_id}: {frame_id} order {authored_order} does not match "
                    f"its one-based clip-local order {len(frame_ids)}"
                )
            if role not in _ANCHOR_ROLES:
                problems.append(f"{clip_id}: {role or '(missing role)'} is not a legal anchor role")

        references = row.get("references")
        if not isinstance(references, dict):
            problems.append(f"{clip_id}: references must be an agent-authored object")
        else:
            frame_roles = dict(zip(frame_ids, roles))
            seen_references: set[str] = set()
            for bucket, required in (("required", True), ("optional", False)):
                reference_rows = references.get(bucket)
                if not isinstance(reference_rows, list):
                    problems.append(f"{clip_id}: references.{bucket} must be an authored JSON list")
                    continue
                for reference_index, reference in enumerate(reference_rows):
                    label = f"{clip_id}: references.{bucket}[{reference_index}]"
                    if not isinstance(reference, dict):
                        problems.append(f"{label} must be an object")
                        continue
                    reference_id = _text(reference.get("reference_id"))
                    role = _text(reference.get("role"))
                    if not reference_id:
                        problems.append(f"{label} has no authored string reference_id")
                    elif reference_id in seen_references:
                        problems.append(f"{label} duplicates reference_id {reference_id}")
                    else:
                        seen_references.add(reference_id)
                    if not role:
                        problems.append(f"{label} has no authored string role")
                    elif role not in _REFERENCE_ROLES:
                        problems.append(f"{label} carries unknown reference role {role!r}")
                    if reference_id in frame_roles:
                        if role and role != frame_roles[reference_id]:
                            problems.append(
                                f"{label} role {role!r} does not match authored clip role "
                                f"{frame_roles[reference_id]!r}"
                            )
                    if reference.get("required") is not required:
                        problems.append(
                            f"{label}.required must be the authored boolean {str(required).lower()}"
                        )

        valid_positions = [position[cid] for cid in frame_ids if cid in position]
        if valid_positions and valid_positions != list(range(valid_positions[0], valid_positions[0] + len(valid_positions))):
            problems.append(f"{clip_id}: frames are not one consecutive canonical span")
        if roles and roles[0] != "opening_anchor":
            problems.append(f"{clip_id}: first frame must be opening_anchor")
        if len(roles) > 1 and roles[-1] != "terminal_anchor":
            problems.append(f"{clip_id}: multi-frame clip must end on terminal_anchor")
        if len(roles) > 2 and any(role != "intermediate_anchor" for role in roles[1:-1]):
            problems.append(f"{clip_id}: interior clip frames must be intermediate_anchor")

        # Event/Movement closure is a mechanical projection of the exact
        # frames the Planner selected, not a second creative decision the
        # agent must duplicate. Package compilation gathers those edges from
        # the owned frames. Keep only the source binding check here.
        for frame_id in frame_ids:
            frame = next((item for item in frames if item.cid == frame_id), None)
            if frame is None:
                continue
            fields = dict(frame.fields or {})
            event_id = _text(fields.get("evt_id"))
            if not event_id:
                problems.append(f"{clip_id}: {frame_id} has no exact authored evt_id/picture-unit binding")

        primary = row.get("primary_duration_s")
        extension = row.get("extension_budget_s")
        if not isinstance(primary, int) or isinstance(primary, bool) or not 2 <= primary <= 10:
            problems.append(f"{clip_id}: primary_duration_s must be authored integer 2..10")
        if not isinstance(extension, int) or isinstance(extension, bool) or (extension != 0 and not 2 <= extension <= 15):
            problems.append(f"{clip_id}: extension_budget_s must be authored 0 or integer 2..15")

        speech_rows = row.get("speech")
        if speech_rows is not None:
            if not isinstance(speech_rows, list):
                problems.append(f"{clip_id}: speech[] must be an authored list")
            else:
                for speech_index, item in enumerate(speech_rows):
                    if not isinstance(item, dict):
                        problems.append(f"{clip_id}: speech[{speech_index}] is not an object")
                        continue
                    dialogue_id = _text(item.get("dialogue_id"))
                    segment = _text(item.get("segment"))
                    if not dialogue_id.startswith(("spk_", "dlgx_")):
                        problems.append(
                            f"{clip_id}: speech[{speech_index}] dialogue_id must be a spk_ or dlgx_ id"
                        )
                    elif dialogue_id:
                        speech_ids.append(dialogue_id)
                    if segment not in {"primary", "extension"}:
                        problems.append(
                            f"{clip_id}: speech[{speech_index}] segment must be primary or extension"
                        )
                    elif segment == "extension" and (
                        not isinstance(extension, int)
                        or isinstance(extension, bool)
                        or extension == 0
                    ):
                        problems.append(
                            f"{clip_id}: speech[{speech_index}] uses extension without extension_budget_s"
                        )

        if valid_sequence:
            ordered_rows.append((sequence, frame_ids))

    if len(speech_ids) != len(set(speech_ids)):
        problems.append("video_clip_plan_v2 speech[] dialogue_id values are duplicated")
    if len(ids) != len(set(ids)):
        problems.append("video_clip_plan_v2 clip_id values are duplicated")
    if len(sequences) != len(set(sequences)):
        problems.append("video_clip_plan_v2 sequence values are duplicated")
    if sequences and sorted(sequences) != list(range(1, len(rows) + 1)):
        problems.append("video_clip_plan_v2 sequence must be the authored contiguous sequence 1..N")

    counts = Counter(owned)
    for frame_id in expected:
        if counts[frame_id] != 1:
            problems.append(f"{frame_id} must belong to exactly one Planner clip; got {counts[frame_id]}")

    if ordered_rows:
        flattened = [frame_id for _seq, frame_ids in sorted(ordered_rows) for frame_id in frame_ids]
        if flattened != expected:
            problems.append("Planner clip sequence does not reproduce canonical frame order exactly")
    return problems


def _cited_chrono_ids(fields: dict[str, Any]) -> list[str]:
    """The `chr_` events a container or picture names, however it names them.

    Read from the keys that actually carry the citation rather than by walking
    the whole node: plenty of unrelated fields mention a `chr_` in passing, and
    a blanket walk would pull a neighbouring event's speech into this scene.
    """
    values: list[Any] = [
        fields.get("events"),
        fields.get("showcase_chr_ids"),
        fields.get("chr_ids"),
        fields.get("chr_id"),
        fields.get("evt_id"),
    ]
    edges = fields.get("edges")
    if isinstance(edges, list):
        for edge in edges:
            if isinstance(edge, dict) and _text(edge.get("type")) in {"", "cites"}:
                values.append(edge.get("to"))
    return _ids(values, "chr_")


def _chrono_dialogue_values(view: Any, fields: dict[str, Any]) -> list[Any]:
    """Speech held by the `chr_` events this node cites."""
    out: list[Any] = []
    for cid in _cited_chrono_ids(fields):
        event = view.node(cid)
        if event is None:
            continue
        event_fields = dict(event.fields or {})
        out.extend((event_fields.get("dialogue"), event_fields.get("dialogue_ids")))
    return out


def effective_spoken_dialogue(view: Any, subject: str, frames: list[Any]) -> dict[str, str]:
    # Speech is tagged on the chronology, not on the scene: `chrono_agent` writes
    # `spk_` ids into `chr_.dialogue`, and a wave-4 container cites those events
    # through `events` / `showcase_chr_ids` without ever copying the ids down. A
    # container therefore commonly carries no `dialogue` field at all, and only a
    # minority of pictures carry one. Reading the two of them alone answered
    # "this scene has no speech" for a graph holding seven tagged lines, which is
    # how a five-scene film shipped with one spoken line in it. Follow the
    # citation.
    values: list[Any] = []
    container = view.node(subject)
    if container is not None:
        fields = dict(container.fields or {})
        values.extend((fields.get("dialogue"), fields.get("dialogue_ids")))
        values.extend(_container_chrono_dialogue_values(view, fields))
    for frame in frames:
        fields = dict(frame.fields or {})
        values.extend((fields.get("dialogue"), fields.get("dialogue_ids")))
        values.extend(_chrono_dialogue_values(view, fields))
    candidates = _ids(values, "spk_", "dlg_", "dlgx_")
    fields_by_id: dict[str, dict[str, Any]] = {}
    superseded: set[str] = set()
    for cid in candidates:
        node = view.node(cid)
        if node is None:
            continue
        fields = dict(node.fields or {})
        fields_by_id[cid] = fields
        if cid.startswith("dlgx_"):
            superseded.update(_reworded_speech_ids(view, fields.get("rewords")))

    # This is a mechanical projection of authored dialogue semantics, not a
    # rewrite. Speakerless narration/indirect report remains graph truth but
    # is not a spoken provider line. Likewise a dlgx_ `rewords` edge explicitly
    # makes that authored line the production delivery while retaining the
    # immutable dlg_ / spk_ source beside it for provenance.
    out: dict[str, str] = {}
    for cid in candidates:
        fields = fields_by_id.get(cid)
        if fields is None or cid in superseded:
            continue
        speaker = str(fields.get("speaker") or fields.get("speaker_id") or "").strip()
        mode = str(fields.get("mode") or "").strip().lower()
        if not speaker or mode in {"narration", "indirect", "implied"}:
            continue
        out[cid] = speaker
    return out


def _ordered_dialogue_ids(values: list[Any]) -> list[str]:
    """Flatten dialogue list blobs while preserving first-seen order."""
    out: list[str] = []
    seen: set[str] = set()
    for blob in values:
        if not isinstance(blob, (list, tuple)):
            continue
        for item in blob:
            cid: str | None = None
            if isinstance(item, str) and item.strip():
                cid = item.strip()
            elif isinstance(item, dict):
                raw = item.get("cid") or item.get("dlg_id") or item.get("id")
                if isinstance(raw, str) and raw.strip():
                    cid = raw.strip()
            if cid and cid not in seen:
                seen.add(cid)
                out.append(cid)
    return out


_CONTAINER_PREFIXES = ("scene_", "cut_", "page_")


def _lane_ordered_chronology(view: Any) -> dict[str, list[str]]:
    """Every ``chr_`` id per lane in authored ``lane_seq`` order."""
    lanes: dict[str, list[tuple[int, str]]] = {}
    for node in view.nodes(prefix="chr_"):
        fields = dict(node.fields or {})
        lane = _text(fields.get("lane"))
        seq = fields.get("lane_seq")
        if not lane or not isinstance(seq, int) or isinstance(seq, bool):
            continue
        lanes.setdefault(lane, []).append((seq, node.cid))
    return {lane: [cid for _seq, cid in sorted(rows)] for lane, rows in lanes.items()}


def _wrapped_chrono_ids(view: Any) -> set[str]:
    """The ``chr_`` ids some delivery container cites, across every container."""
    wrapped: set[str] = set()
    for prefix in _CONTAINER_PREFIXES:
        for node in view.nodes(prefix=prefix):
            wrapped.update(_cited_chrono_ids(dict(node.fields or {})))
    return wrapped


def unwrapped_chrono_ids_in_span(view: Any, fields: dict[str, Any]) -> list[str]:
    """Budget-orphaned ``chr_`` ids that fall inside this container's span.

    A numeric frame budget lets ``scene_agent`` wrap only some of the
    chronology; the unselected ``chr_`` stay unwrapped by design, and so does
    every ``spk_`` the chronicle tagged on them. Wave 3's closure obligation
    put each line on exactly one event; the delivery selection then dropped
    the event and nobody carried the line. Live 2026-09-01 (a six-line pier
    scene at a six-frame budget) shipped with two of six lines spoken.

    The pictures are budgeted; the words are not. Carry each orphaned event's
    speech to the container whose chronological span holds it: the run of
    unwrapped events between this container's first and last cited ``chr_``
    in a lane, plus the unwrapped run after its last citation up to the next
    wrapped event, plus, for the first wrapping container in a lane, the run
    before its first citation. Events another container cites are never
    pulled in (that stays a citation walk), and events without a lane order
    cannot be placed, so they stay out.
    """
    cited_here = set(_cited_chrono_ids(fields))
    if not cited_here:
        return []
    wrapped = _wrapped_chrono_ids(view)
    # Scene may have named what it carries. The authored list leads; the lane
    # walk below only adds unwrapped events the scene did not name.
    out: list[str] = [
        cid for cid in _ids([fields.get("carried_chr_ids")], "chr_")
        if cid not in wrapped and cid not in cited_here
    ]
    for ordered in _lane_ordered_chronology(view).values():
        positions = [index for index, cid in enumerate(ordered) if cid in cited_here]
        if not positions:
            continue
        first, last = min(positions), max(positions)
        end = last
        while end + 1 < len(ordered) and ordered[end + 1] not in wrapped:
            end += 1
        start = first
        if not any(ordered[index] in wrapped for index in range(first)):
            start = 0
        out.extend(
            cid for cid in ordered[start : end + 1]
            if cid not in wrapped and cid not in cited_here and cid not in out
        )
    return out


def _container_chrono_dialogue_values(view: Any, fields: dict[str, Any]) -> list[Any]:
    """Speech of the cited events, plus orphaned speech in the span, in lane order."""
    cited = _cited_chrono_ids(fields)
    carried = unwrapped_chrono_ids_in_span(view, fields)
    if not carried:
        return _chrono_dialogue_values(view, fields)
    order: dict[str, tuple[int, int]] = {}
    for lane_index, ordered in enumerate(_lane_ordered_chronology(view).values()):
        for index, cid in enumerate(ordered):
            order.setdefault(cid, (lane_index, index))
    wanted = list(cited) + [cid for cid in carried if cid not in cited]
    wanted.sort(key=lambda cid: (cid not in order, order.get(cid, (0, 0)), cid))
    out: list[Any] = []
    for cid in wanted:
        event = view.node(cid)
        if event is None:
            continue
        event_fields = dict(event.fields or {})
        out.extend((event_fields.get("dialogue"), event_fields.get("dialogue_ids")))
    return out


def _dialogue_value_lists(view: Any, subject: str, frames: list[Any]) -> list[Any]:
    values: list[Any] = []
    container = view.node(subject)
    if container is not None:
        fields = dict(container.fields or {})
        values.extend((fields.get("dialogue"), fields.get("dialogue_ids")))
        values.extend(_container_chrono_dialogue_values(view, fields))
    for frame in frames:
        fields = dict(frame.fields or {})
        values.extend((fields.get("dialogue"), fields.get("dialogue_ids")))
        values.extend(_chrono_dialogue_values(view, fields))
    return values


def _ordered_cited_chrono_ids(view: Any, subject: str, frames: list[Any]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    container = view.node(subject)
    if container is not None:
        for cid in _cited_chrono_ids(dict(container.fields or {})):
            if cid not in seen:
                seen.add(cid)
                ordered.append(cid)
    for frame in frames:
        for cid in _cited_chrono_ids(dict(frame.fields or {})):
            if cid not in seen:
                seen.add(cid)
                ordered.append(cid)
    return ordered


def _speaker_for_speech_tag(view: Any, tag_id: str) -> str:
    node = view.node(tag_id)
    if node is None:
        return ""
    fields = dict(node.fields or {})
    return str(fields.get("speaker") or fields.get("speaker_id") or "").strip()


def _is_performable_parent_fields(fields: dict[str, Any]) -> bool:
    speaker = str(fields.get("speaker") or fields.get("speaker_id") or "").strip()
    mode = str(fields.get("mode") or "").strip().lower()
    return bool(speaker) and mode not in {"narration", "indirect", "implied"}


def _speaker_for_performance_id(view: Any, performance_id: str) -> str:
    """Speaker id for one schedulable speech unit (`spk_` or `dlgx_`)."""
    if performance_id.startswith("spk_"):
        speaker = _speaker_for_speech_tag(view, performance_id)
        if speaker:
            return speaker
        node = view.node(performance_id)
        if node is None:
            return ""
        parent_id = str(dict(node.fields or {}).get("parent") or "").strip()
        if not parent_id:
            return ""
        parent = view.node(parent_id)
        if parent is None:
            return ""
        fields = dict(parent.fields or {})
        return str(fields.get("speaker") or fields.get("speaker_id") or "").strip()
    if performance_id.startswith("dlgx_"):
        node = view.node(performance_id)
        if node is None:
            return ""
        fields = dict(node.fields or {})
        return str(fields.get("speaker") or fields.get("speaker_id") or "").strip()
    return ""


def _cast_display_name(view: Any, cast_id: str) -> str:
    node = view.node(cast_id)
    if node is None:
        return cast_id
    fields = dict(node.fields or {})
    for key in ("name", "label", "display_name"):
        value = str(fields.get(key) or "").strip()
        if value:
            return value
    return cast_id


def _cast_voice_baseline(view: Any, cast_id: str) -> dict[str, str]:
    node = view.node(cast_id)
    if node is None:
        return {}
    fields = dict(node.fields or {})
    out: dict[str, str] = {}
    for key in ("pitch", "timbre", "tone", "delivery"):
        value = fields.get(key)
        if value not in (None, "", [], {}):
            out[key] = str(value)
    return out


def effective_dialogue_row(
    view: Any,
    dialogue_id: str,
    speaker_id: str,
) -> dict[str, Any]:
    """One schedulable speech row with words, line delivery, and cast voice baseline."""
    node = view.node(dialogue_id)
    fields = dict(node.fields or {}) if node is not None else {}
    text = str(fields.get("text") or fields.get("line") or "").strip()
    row: dict[str, Any] = {
        "dialogue_id": dialogue_id,
        "speaker_id": speaker_id,
        "speaker_name": _cast_display_name(view, speaker_id),
        "text": text,
        "word_count": len([part for part in text.split() if part]),
    }
    for key in ("tone", "delivery"):
        value = fields.get(key)
        if value not in (None, "", [], {}):
            row[key] = str(value)
    voice = _cast_voice_baseline(view, speaker_id)
    if voice:
        row["voice"] = voice
    parent = str(fields.get("parent") or fields.get("of") or "").strip()
    if parent:
        row["parent_dialogue_id"] = parent
    if fields.get("chunk_index") is not None:
        row["chunk_index"] = fields.get("chunk_index")
    if fields.get("chunk_count") is not None:
        row["chunk_count"] = fields.get("chunk_count")
    return row


def effective_dialogue_rows(
    view: Any,
    subject: str,
    frames: list[Any],
) -> list[dict[str, Any]]:
    """Closed effective dialogue set for Video v2 agent prompts."""
    return [
        effective_dialogue_row(view, dialogue_id, speaker_id)
        for dialogue_id, speaker_id in effective_speech_tags(view, subject, frames).items()
    ]


def effective_speech_tags(view: Any, subject: str, frames: list[Any]) -> dict[str, str]:
    """Map each schedulable speech id in container order to its speaker.

    Extracted performable ``dlg_`` speech is cited as mechanical ``spk_``
    chunks after wave 2.5. Authored ``dlgx_`` lines (already ≤15 words each)
    are cited and scheduled directly — they do not receive ``spk_`` children.
    """
    dialogue_ids = _ordered_dialogue_ids(_dialogue_value_lists(view, subject, frames))
    superseded: set[str] = set()
    for cid in dialogue_ids:
        if not cid.startswith("dlgx_"):
            continue
        node = view.node(cid)
        if node is None:
            continue
        superseded.update(_reworded_speech_ids(view, dict(node.fields or {}).get("rewords")))

    ordered_tags: list[str] = []
    seen_tags: set[str] = set()

    def _append_spk_for_parent(parent_id: str) -> None:
        node = view.node(parent_id)
        if node is None or not _is_performable_parent_fields(dict(node.fields or {})):
            return
        for tag_id in speech_tags_for_dialogue(view, parent_id):
            if tag_id in seen_tags:
                continue
            seen_tags.add(tag_id)
            ordered_tags.append(tag_id)

    def _append_dlgx(dlgx_id: str) -> None:
        node = view.node(dlgx_id)
        if node is None or not _is_performable_parent_fields(dict(node.fields or {})):
            return
        if dlgx_id in seen_tags:
            return
        seen_tags.add(dlgx_id)
        ordered_tags.append(dlgx_id)

    for cid in dialogue_ids:
        if cid in superseded:
            continue
        if cid.startswith("spk_"):
            if cid not in seen_tags:
                seen_tags.add(cid)
                ordered_tags.append(cid)
        elif cid.startswith("dlgx_"):
            _append_dlgx(cid)
        elif cid.startswith("dlg_"):
            _append_spk_for_parent(cid)

    cited_chr_ids = set(_ordered_cited_chrono_ids(view, subject, frames))
    dlgx_by_chr: dict[str, list[Any]] = {}
    for node in view.nodes(prefix="dlgx_"):
        fields = dict(node.fields or {})
        chr_id = str(fields.get("chr_id") or "").strip()
        if chr_id in cited_chr_ids:
            dlgx_by_chr.setdefault(chr_id, []).append(node)

    for chr_id in _ordered_cited_chrono_ids(view, subject, frames):
        rows = dlgx_by_chr.get(chr_id, [])
        rows.sort(
            key=lambda node: (
                dict(node.fields or {}).get("seq")
                if isinstance(dict(node.fields or {}).get("seq"), int)
                else 0,
                node.cid,
            )
        )
        for node in rows:
            if node.cid in dialogue_ids:
                continue
            _append_dlgx(node.cid)

    out: dict[str, str] = {}
    for performance_id in ordered_tags:
        speaker = _speaker_for_performance_id(view, performance_id)
        if speaker:
            out[performance_id] = speaker
    return out


def _acting_plan_problems(
    acting: dict[str, Any],
    clip_plan: dict[str, Any],
    view: Any,
    subject: str,
    frames: list[Any],
) -> list[str]:
    """Prove Acting is complete enough to become Motion's input without repair."""
    problems: list[str] = []
    clip_rows = [row for row in clip_plan.get("clips") if isinstance(row, dict)] if isinstance(clip_plan.get("clips"), list) else []
    valid_clips = {
        row["clip_id"].strip()
        for row in clip_rows
        if isinstance(row.get("clip_id"), str) and row["clip_id"].strip()
    }

    rows = acting.get("dialogue_ownership")
    if not isinstance(rows, list):
        return ["video_acting_plan_v2.dialogue_ownership must be an authored JSON list"]

    canonical = effective_speech_tags(view, subject, frames)
    counts: Counter[str] = Counter()
    spans: dict[tuple[str, str], list[tuple[float | int, float | int, str, set[str]]]] = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            problems.append(f"video_acting_plan_v2.dialogue_ownership[{index}] is not an object")
            continue

        dialogue_id = _text(row.get("dialogue_id"))
        clip_id = _text(row.get("clip_id"))
        speaker = _text(row.get("speaker_id"))
        segment = _text(row.get("segment"))
        if dialogue_id:
            counts[dialogue_id] += 1
        if dialogue_id not in canonical:
            problems.append(f"acting row {index} targets {dialogue_id or '(no dialogue id)'}, which is not an effective speech tag in {subject}")
        if clip_id not in valid_clips:
            problems.append(f"{dialogue_id or f'acting row {index}'} targets unknown Planner clip {clip_id or '(none)'}")
        canonical_speaker = canonical.get(dialogue_id, "")
        if not speaker:
            problems.append(f"{dialogue_id or f'acting row {index}'} has no speaker_id")
        elif canonical_speaker and speaker != canonical_speaker:
            problems.append(f"{dialogue_id}: speaker {speaker} does not match canonical {canonical_speaker}")
        if segment not in {"primary", "extension"}:
            problems.append(f"{dialogue_id or f'acting row {index}'} has invalid segment {segment!r}")

        start = _number(row.get("start_s"))
        end = _number(row.get("end_s"))
        if start is None or end is None:
            problems.append(f"{dialogue_id or f'acting row {index}'} timestamps must be finite authored JSON numbers")
            continue
        timing_valid = True
        if start < 0 or end <= start:
            problems.append(f"{dialogue_id or f'acting row {index}'} has non-positive timing span")
            timing_valid = False
        # Clip duration is a planner guide, not a refuse. An overlong spoken
        # span is valid authorship; later layers consume the times as written.

        overlap_value = row.get("overlap_with")
        overlap_ids: set[str] = set()
        if overlap_value is not None:
            if not isinstance(overlap_value, list) or not all(isinstance(value, str) for value in overlap_value):
                problems.append(f"{dialogue_id or f'acting row {index}'} overlap_with must be an authored list of dialogue IDs")
            else:
                overlap_ids = {value.strip() for value in overlap_value if value.strip()}
        if timing_valid and clip_id and segment in {"primary", "extension"}:
            spans.setdefault((clip_id, segment), []).append((start, end, dialogue_id, overlap_ids))

    for (clip_id, segment), clip_spans in spans.items():
        ordered = sorted(clip_spans, key=lambda item: (item[0], item[1], item[2]))
        for index, current in enumerate(ordered):
            _start, end, dialogue_id, overlaps = current
            for other_start, _other_end, other_id, other_overlaps in ordered[index + 1:]:
                if other_start >= end:
                    break
                if not dialogue_id or not other_id:
                    continue
                if other_id not in overlaps and dialogue_id not in other_overlaps:
                    problems.append(
                        f"{dialogue_id} and {other_id} overlap in {clip_id} {segment} without authored overlap_with metadata"
                    )

    for dialogue_id in canonical:
        if counts[dialogue_id] == 0:
            problems.append(f"{dialogue_id} is missing from the Acting ownership ledger")
        elif counts[dialogue_id] > 1:
            problems.append(f"{dialogue_id} appears {counts[dialogue_id]} times in the Acting ownership ledger")
    return problems


def video_agent_intake_problems(
    store: Any,
    agent_name: str,
    subject: str | None,
    scope: str | None = None,
) -> list[str]:
    """Inspect prior Video-layer shape for diagnostics. Never a call blocker."""
    if agent_name not in VIDEO_LAYER_FIELDS:
        return []
    if not subject:
        return [f"{agent_name}: layered video call has no container subject"]
    try:
        view, frames, opener = canonical_video_context(store, subject, scope)
    except Exception as exc:
        return [f"{agent_name}: could not resolve canonical video intake for {subject}: {type(exc).__name__}: {exc}"]
    if not frames:
        return []
    if opener is None:
        opener = ensure_video_plan_mailbox(store, subject, scope)
        if opener is None:
            return []

    fields = dict(opener.fields or {})
    problems: list[str] = []
    required_values: dict[str, dict[str, Any]] = {}
    for required in VIDEO_LAYER_REQUIRES[agent_name]:
        value = fields.get(required)
        if not isinstance(value, dict) or not value:
            problems.append(f"{agent_name}: {required} is missing on {opener.cid}; the preceding Video layer must complete before this call")
            continue
        required_values[required] = value
        expected_format = VIDEO_LAYER_FORMATS.get(required)
        actual_format = _text(value.get("format"))
        if expected_format and actual_format != expected_format:
            problems.append(f"{agent_name}: {opener.cid}.{required} has format {actual_format!r}; expected {expected_format!r}")
        authored_container = _text(value.get("container_id"))
        if authored_container != subject:
            problems.append(f"{agent_name}: {opener.cid}.{required} belongs to {authored_container or '(no container)'}, not {subject}")

    clip_plan = required_values.get("video_clip_plan_v2")
    if clip_plan is not None:
        problems.extend(f"{agent_name}: {problem}" for problem in _clip_plan_problems(clip_plan, frames))
    acting = required_values.get("video_acting_plan_v2")
    if acting is not None and clip_plan is not None:
        problems.extend(
            f"{agent_name}: {problem}"
            for problem in _acting_plan_problems(acting, clip_plan, view, subject, frames)
        )
    return problems


_STAMP = re.compile(r"(\d+(?:\.\d+)?)\s*[\u2013\u2014-]\s*(\d+(?:\.\d+)?)\s*s\b")
_CUT_VOCAB = re.compile(
    r"\b(cut to|smash cut|jump cut|hard cut|match cut|dissolve to|wipe to|fade to black|cut:)",
    re.IGNORECASE,
)
_BEARING_TOKEN = re.compile(r"\brad_\d+\b")


def _direction_problems(
    clip_id: str,
    label: str,
    direction: Any,
    clock: float | int | None,
    advisory: list[str] | None = None,
) -> list[str]:
    """One timestamped direction string, read back as provider prose.

    Timing is **blocking**: a direction that starts late, ends off the clock
    the Planner authored, or is missing cannot be timed against the acting
    ledger, so the patch is refused. Graph ids, internal bearing tokens and cut
    vocabulary are **advisory**: every role prompt forbids them and the provider
    cannot resolve them, but the take is still playable, so they are recorded
    in `advisory` (when given) and the patch stands. Morpheus passes this prose
    to the provider verbatim, so an advisory note is a prompt-tuning signal, not
    a repair.
    """
    if not isinstance(direction, str) or not direction.strip():
        return [f"{clip_id}: {label} direction is missing"]
    problems: list[str] = []
    stamps = [(float(a), float(b)) for a, b in _STAMP.findall(direction)]
    if not stamps:
        problems.append(f"{clip_id}: {label} direction carries no `0.00-1.20s` timestamps")
    else:
        if abs(stamps[0][0]) > 0.005:
            problems.append(
                f"{clip_id}: {label} direction starts at {stamps[0][0]:.2f}s, not 0.00s"
            )
        for start, end in stamps:
            if end <= start:
                problems.append(f"{clip_id}: {label} stamp {start:.2f}–{end:.2f}s runs backwards")
        last = max(end for _, end in stamps)
        if clock is not None and abs(last - float(clock)) > 0.05:
            problems.append(
                f"{clip_id}: {label} direction ends at {last:.2f}s; the authored clock is {clock}s"
            )
    cids = sorted({cid for _, _, cid in canon.find_cids(direction)})
    bearings = sorted(set(_BEARING_TOKEN.findall(direction)))
    leaked = cids + bearings
    soft = problems if advisory is None else advisory
    if leaked:
        soft.append(
            f"{clip_id}: {label} direction names graph ids in provider prose: "
            + ", ".join(leaked)
        )
    match = _CUT_VOCAB.search(direction)
    if match:
        soft.append(
            f"{clip_id}: {label} direction uses cut vocabulary ({match.group(0)!r}); "
            "a clip is one continuous take"
        )
    return problems


def _motion_plan_problems(
    motion: dict[str, Any],
    clip_plan: dict[str, Any],
    *,
    advisory: list[str] | None = None,
) -> list[str]:
    """Prove Motion covers every Planner clip once, on the Planner's clocks.

    Returns the blocking problems. Advisory findings (ids in prose, cut
    vocabulary) go to `advisory` when a list is given and are otherwise folded
    into the blocking list, which is what the standalone checker wants.
    """
    problems: list[str] = []
    plan_rows = (
        [row for row in clip_plan.get("clips") if isinstance(row, dict)]
        if isinstance(clip_plan.get("clips"), list)
        else []
    )
    clocks: dict[str, tuple[float | int | None, float | int | None]] = {}
    for row in plan_rows:
        clip_id = _text(row.get("clip_id"))
        if clip_id:
            clocks[clip_id] = (
                _number(row.get("primary_duration_s")),
                _number(row.get("extension_budget_s")),
            )
    rows = motion.get("clips")
    if not isinstance(rows, list):
        return ["video_motion_plan_v2.clips must be an authored JSON list"]
    seen: Counter[str] = Counter()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            problems.append(f"video_motion_plan_v2.clips[{index}] is not an object")
            continue
        clip_id = _text(row.get("clip_id"))
        if not clip_id:
            problems.append(f"video_motion_plan_v2.clips[{index}] has no authored string clip_id")
            continue
        seen[clip_id] += 1
        if clip_id not in clocks:
            problems.append(f"{clip_id} is not a clip the Planner emitted")
            continue
        primary_s, extension_s = clocks[clip_id]
        primary = row.get("primary")
        if not isinstance(primary, dict):
            problems.append(f"{clip_id}: primary must be an authored object")
        else:
            problems.extend(
                _direction_problems(clip_id, "primary", primary.get("direction"), primary_s, advisory)
            )
        extension = row.get("extension")
        if extension_s and extension_s > 0:
            if not isinstance(extension, dict):
                problems.append(
                    f"{clip_id}: Planner budgeted a {extension_s}s extension and Motion authored none"
                )
            else:
                problems.extend(
                    _direction_problems(
                        clip_id, "extension", extension.get("direction"), extension_s, advisory
                    )
                )
        elif isinstance(extension, dict) and _text(extension.get("direction")):
            problems.append(f"{clip_id}: extension authored but the Planner budgeted no extension")
    for clip_id in clocks:
        if seen[clip_id] == 0:
            problems.append(f"{clip_id}: Motion authored no row for this Planner clip")
        elif seen[clip_id] > 1:
            problems.append(f"{clip_id}: Motion authored {seen[clip_id]} rows; exactly one is the contract")
    return problems


def motion_plan_notes(motion: dict[str, Any], clip_plan: dict[str, Any]) -> list[str]:
    """The advisory findings only: ids or cut vocabulary in provider prose."""
    advisory: list[str] = []
    _motion_plan_problems(motion, clip_plan, advisory=advisory)
    return advisory


_ACTING_PACE_FAST_WPS = 4.5
_ACTING_PACE_SLOW_WPS = 0.9
# The hard band a spoken span must sit in (words per second) for a line of
# three words or more: natural on-camera speech is 2.0-3.2, and authored
# pauses live in pause_before_s / reaction_after_s, not inside the span.
# Live 2026-09-02 every line sat at 1.5-1.8 because spans were filled to
# the clip.
_ACTING_PACE_HARD_MIN_WPS = 2.0
_ACTING_PACE_HARD_MAX_WPS = 3.2
_ACTING_PACE_HARD_MIN_WORDS = 3
_SPEECH_WORDS_PER_SECOND = 2.5
_SPEECH_LINE_PAUSE_S = 0.6


def acting_pace_problems(acting: dict[str, Any], texts: dict[str, str]) -> list[str]:
    """Spans outside the hard pace band: refused, so the patch is re-authored."""
    problems: list[str] = []
    rows = acting.get("dialogue_ownership")
    if not isinstance(rows, list):
        return problems
    for row in rows:
        if not isinstance(row, dict):
            continue
        dialogue_id = _text(row.get("dialogue_id"))
        start = _number(row.get("start_s"))
        end = _number(row.get("end_s"))
        if not dialogue_id or start is None or end is None:
            continue
        span = float(end) - float(start)
        words = len([part for part in texts.get(dialogue_id, "").split() if part])
        if span <= 0 or words < _ACTING_PACE_HARD_MIN_WORDS:
            continue
        pace = words / span
        if pace < _ACTING_PACE_HARD_MIN_WPS or pace > _ACTING_PACE_HARD_MAX_WPS:
            natural = words / _SPEECH_WORDS_PER_SECOND
            problems.append(
                f"{dialogue_id}: {words} words over {span:.1f}s is {pace:.1f} w/s; a spoken "
                f"line sits between {_ACTING_PACE_HARD_MIN_WPS} and {_ACTING_PACE_HARD_MAX_WPS} w/s "
                f"(about {natural:.1f}s for these words). Set end_s from the word count and "
                "put the remaining time into reaction_after_s or silence"
            )
    return problems


_PACE_REPAIR_STAMP = "pace_repaired_from_end_s"


def acting_pace_repair(acting: dict[str, Any], texts: dict[str, str]) -> list[str]:
    """Clamp an over-long spoken span to natural pace; the surplus becomes a pause.

    The hard band above refuses a span that is too slow for its words, and the
    problem text tells the author the arithmetic fix: set ``end_s`` from the
    word count and put the remaining time into ``reaction_after_s``. Live
    2026-09-04 ("The Orchid and the Florist") the model answered a five-word
    line at 2.7 s (1.9 w/s) on every attempt; each answer was refused as
    unreadable, the embedding runtime retried the wave twice and the video
    job ended terminal on a 0.7 s pause. That fix is arithmetic, not a
    judgment about content, so it is applied here before the band is checked:
    ``end_s`` moves to ``start_s + words / 2.5``, the surplus is added to the
    row's ``reaction_after_s``, and the original ``end_s`` stays on the row as
    ``pace_repaired_from_end_s`` so nothing is replaced quietly. Too-fast spans
    are left to the refusal: extending a span can collide with the next line.
    """
    notes: list[str] = []
    rows = acting.get("dialogue_ownership")
    if not isinstance(rows, list):
        return notes
    for row in rows:
        if not isinstance(row, dict):
            continue
        dialogue_id = _text(row.get("dialogue_id"))
        start = _number(row.get("start_s"))
        end = _number(row.get("end_s"))
        if not dialogue_id or start is None or end is None:
            continue
        span = float(end) - float(start)
        words = len([part for part in texts.get(dialogue_id, "").split() if part])
        if span <= 0 or words < _ACTING_PACE_HARD_MIN_WORDS:
            continue
        pace = words / span
        if pace >= _ACTING_PACE_HARD_MIN_WPS:
            continue
        natural = words / _SPEECH_WORDS_PER_SECOND
        new_end = round(float(start) + natural, 2)
        surplus = round(float(end) - new_end, 2)
        if surplus <= 0:
            continue
        reaction = _number(row.get("reaction_after_s"))
        row[_PACE_REPAIR_STAMP] = float(end)
        row["end_s"] = new_end
        row["reaction_after_s"] = round((float(reaction) if reaction is not None else 0.0) + surplus, 2)
        notes.append(
            f"{dialogue_id}: {words} words over {span:.1f}s was {pace:.1f} w/s; end_s clamped to "
            f"{new_end:.1f}s ({_SPEECH_WORDS_PER_SECOND} w/s) and {surplus:.1f}s moved to reaction_after_s"
        )
    return notes


def acting_pace_repair_notes(acting: dict[str, Any]) -> list[str]:
    """The repairs :func:`acting_pace_repair` stamped on the rows, as notes."""
    notes: list[str] = []
    rows = acting.get("dialogue_ownership")
    if not isinstance(rows, list):
        return notes
    for row in rows:
        if not isinstance(row, dict) or _PACE_REPAIR_STAMP not in row:
            continue
        original = _number(row.get(_PACE_REPAIR_STAMP))
        end = _number(row.get("end_s"))
        if original is None or end is None:
            continue
        notes.append(
            f"{_text(row.get('dialogue_id'))}: end_s repaired from {float(original):.1f}s to "
            f"{float(end):.1f}s; surplus moved to reaction_after_s"
        )
    return notes


_ACTING_PACE_SLOW_MIN_WORDS = 3


def acting_pace_notes(acting: dict[str, Any], texts: dict[str, str]) -> list[str]:
    """Advisory pace findings: words-per-second implied by each ownership span.

    A ``dialogue_ownership`` row's ``start_s``/``end_s`` is Acting's claim about
    how long a line takes to speak. Read against the line's own word count that
    claim can be checked for plausibility: too many words too fast cannot be
    spoken, and a short line stretched far past a natural pace usually means
    the span is wrong, not the delivery. Never a refusal — pace is a
    prompt-tuning signal for Motion/Whisper, not a structural fault, so this
    only ever returns notes.
    """
    notes: list[str] = []
    rows = acting.get("dialogue_ownership")
    if not isinstance(rows, list):
        return notes
    for row in rows:
        if not isinstance(row, dict):
            continue
        dialogue_id = _text(row.get("dialogue_id"))
        if not dialogue_id:
            continue
        start = _number(row.get("start_s"))
        end = _number(row.get("end_s"))
        if start is None or end is None:
            continue
        span = float(end) - float(start)
        if span <= 0:
            continue
        text = texts.get(dialogue_id, "")
        words = len([part for part in text.split() if part])
        if words == 0:
            continue
        pace = words / span
        if pace > _ACTING_PACE_FAST_WPS:
            notes.append(
                f"{dialogue_id}: {words} words over {span:.1f}s is {pace:.1f} w/s — "
                "too fast to be spoken"
            )
        elif words >= _ACTING_PACE_SLOW_MIN_WORDS and pace < _ACTING_PACE_SLOW_WPS:
            notes.append(
                f"{dialogue_id}: {words} words over {span:.1f}s is {pace:.1f} w/s — "
                "slower than speech; check the span"
            )
    return notes


def video_agent_emit_notes(
    store: Any,
    agent_name: str,
    subject: str | None,
    value: dict[str, Any],
    scope: str | None = None,
    field: str | None = None,
) -> list[str]:
    """Advisory findings on a Video layer emit that has already passed validation.

    Recorded beside the call, never a reason to refuse the patch. `field` names
    which owned field `value` is; it defaults to the agent's first field.
    """
    if field is None:
        owned = VIDEO_LAYER_FIELDS.get(agent_name, ())
        field = owned[0] if owned else None
    if field not in {"video_motion_plan_v2", "video_acting_plan_v2"} or not subject:
        return []
    try:
        view, frames, opener = canonical_video_context(store, subject, scope)
    except Exception:  # noqa: BLE001 - validation already reported this
        return []
    if field == "video_motion_plan_v2":
        opener_fields = dict(opener.fields or {}) if opener is not None else {}
        clip_plan = opener_fields.get("video_clip_plan_v2")
        if not isinstance(clip_plan, dict):
            return []
        return [f"{agent_name}: {note}" for note in motion_plan_notes(value, clip_plan)]
    texts = {
        row["dialogue_id"]: row["text"]
        for row in effective_dialogue_rows(view, subject, frames)
    }
    return [
        f"{agent_name}: {note}"
        for note in acting_pace_repair_notes(value) + acting_pace_notes(value, texts)
    ]


def video_agent_emit_problems(
    store: Any,
    agent_name: str,
    subject: str | None,
    value: dict[str, Any],
    scope: str | None = None,
    field: str | None = None,
) -> list[str]:
    """Validate a candidate Video layer before it becomes predecessor state.

    `field` names which of the agent's owned fields this value is; it defaults
    to the agent's first (only, for the planner) field.
    """
    if field is None:
        owned = VIDEO_LAYER_FIELDS.get(agent_name, ())
        field = owned[0] if owned else None
    if not subject:
        return [f"{agent_name}: layered video emit has no container subject"]
    try:
        view, frames, opener = canonical_video_context(store, subject, scope)
    except Exception as exc:
        return [
            f"{agent_name}: could not resolve canonical video emit context for "
            f"{subject}: {type(exc).__name__}: {exc}"
        ]

    if field == "video_clip_plan_v2":
        return [
            f"{agent_name}: {problem}"
            for problem in _clip_plan_problems(value, frames)
        ]
    if field == "video_acting_plan_v2":
        opener_fields = dict(opener.fields or {}) if opener is not None else {}
        clip_plan = opener_fields.get("video_clip_plan_v2")
        if not isinstance(clip_plan, dict):
            return [
                f"{agent_name}: video_clip_plan_v2 is missing on the canonical opener"
            ]
        texts = {
            row["dialogue_id"]: row["text"]
            for row in effective_dialogue_rows(view, subject, frames)
        }
        # Arithmetic repair first (recorded on the rows and as notes); only a
        # span the repair cannot fix reaches the hard band below.
        acting_pace_repair(value, texts)
        return [
            f"{agent_name}: {problem}"
            for problem in (
                _acting_plan_problems(value, clip_plan, view, subject, frames)
                + acting_pace_problems(value, texts)
            )
        ]
    if field == "video_motion_plan_v2":
        opener_fields = dict(opener.fields or {}) if opener is not None else {}
        clip_plan = opener_fields.get("video_clip_plan_v2")
        if not isinstance(clip_plan, dict):
            return [
                f"{agent_name}: video_clip_plan_v2 is missing on the canonical opener"
            ]
        return [
            f"{agent_name}: {problem}"
            for problem in _motion_plan_problems(value, clip_plan, advisory=[])
        ]
    return []


__all__ = [
    "VIDEO_LAYER_FIELDS",
    "_motion_plan_problems",
    "acting_pace_notes",
    "acting_pace_repair",
    "acting_pace_repair_notes",
    "motion_plan_notes",
    "video_agent_emit_notes",
    "VIDEO_LAYER_FORMATS",
    "VIDEO_LAYER_REQUIRES",
    "canonical_video_context",
    "ensure_video_plan_mailbox",
    "effective_dialogue_row",
    "effective_dialogue_rows",
    "effective_spoken_dialogue",
    "effective_speech_tags",
    "frame_container_id",
    "video_agent_emit_problems",
    "video_agent_intake_problems",
]


# --------------------------------------------------------------------------- #
# Carried speech placement
# --------------------------------------------------------------------------- #

def _chrono_position_index(view: Any) -> dict[str, tuple[int, int]]:
    """``chr_`` id -> (lane index, position in lane), from authored lane order."""
    index: dict[str, tuple[int, int]] = {}
    for lane_index, ordered in enumerate(_lane_ordered_chronology(view).values()):
        for position, cid in enumerate(ordered):
            index.setdefault(cid, (lane_index, position))
    return index


def _line_chrono_ids(view: Any) -> dict[str, str]:
    """Speech id -> the ``chr_`` whose ``dialogue[]`` carries it (wave 3 closure)."""
    out: dict[str, str] = {}
    for node in view.nodes(prefix="chr_"):
        fields = dict(node.fields or {})
        for cid in _ids([fields.get("dialogue"), fields.get("dialogue_ids")], "spk_", "dlg_", "dlgx_"):
            out.setdefault(cid, node.cid)
    for node in view.nodes(prefix="dlgx_"):
        chr_id = _text(dict(node.fields or {}).get("chr_id"))
        if chr_id:
            out.setdefault(node.cid, chr_id)
    return out


def _frame_chrono_ids(view: Any, frame: Any) -> list[str]:
    """The ``chr_`` events a picture depicts: its own citation, or its beat's source events."""
    fields = dict(getattr(frame, "fields", None) or {})
    found = list(_cited_chrono_ids(fields))
    phase = _text(fields.get("motion_phase"))
    if phase.startswith("mov_chr_"):
        found.append("chr_" + phase.split("mov_chr_", 1)[1].split("_", 1)[0])
    evt_id = _text(fields.get("evt_id"))
    event = view.node(evt_id) if evt_id else None
    if event is not None:
        event_fields = dict(event.fields or {})
        found.extend(_cited_chrono_ids(event_fields))
        for edge in event_fields.get("edges") or []:
            if isinstance(edge, dict) and _text(edge.get("type")) == "belongs_to":
                beat = view.node(_text(edge.get("to")))
                if beat is not None:
                    beat_fields = dict(beat.fields or {})
                    found.extend(_ids([beat_fields.get("source_events"), beat_fields.get("chr_ids")], "chr_"))
                    found.extend(_cited_chrono_ids(beat_fields))
    seen: set[str] = set()
    return [cid for cid in found if cid.startswith("chr_") and not (cid in seen or seen.add(cid))]


# Mirrors video_v2.EXTENSION_MIN_S / EXTENSION_MAX_S (video_v2 imports this
# module, so the bounds are restated here rather than imported).
_CARRIED_EXTENSION_MIN_S = 2
_CARRIED_EXTENSION_MAX_S = 15
# A performed line at a natural pace, plus the breath between lines.
_CARRIED_WORDS_PER_SECOND = 2.5
_CARRIED_LINE_PAUSE_S = 0.6


def _carried_speech_seconds(view: Any, cid: str) -> float:
    node = view.node(cid)
    fields = dict(node.fields or {}) if node is not None else {}
    text = _text(fields.get("text")) or _text(fields.get("line"))
    if not text:
        parent = view.node(_text(fields.get("parent")))
        text = _text(dict(parent.fields or {}).get("line")) if parent is not None else ""
    words = len(text.split())
    return words / _CARRIED_WORDS_PER_SECOND + _CARRIED_LINE_PAUSE_S


def apply_speech_floor(view: Any, clip_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Raise each clip's clock to the time its speech takes.

    ``speech_floor_s = ceil(sum(words / 2.5 + 0.6))`` over every row in the
    clip's ``speech[]``. The primary grows first (to 10), then the extension
    (to 15). A plan already at or above the floor is returned as is. Live
    2026-09-02 a four-second clip carried 24 seconds of scheduled speech.
    """
    out: list[dict[str, Any]] = []
    changed = False
    for row in clip_rows:
        if not isinstance(row, dict):
            out.append(row)
            continue
        seconds = 0.0
        for entry in row.get("speech") or []:
            cid = _text(entry.get("dialogue_id")) if isinstance(entry, dict) else _text(entry)
            if cid:
                seconds += _carried_speech_seconds(view, cid)
        floor = int(math.ceil(round(seconds, 3))) if seconds > 0 else 0
        primary = row.get("primary_duration_s")
        primary_s = int(primary) if isinstance(primary, int) and not isinstance(primary, bool) else 0
        extension = row.get("extension_budget_s")
        extension_s = int(extension) if isinstance(extension, int) and not isinstance(extension, bool) else 0
        if floor <= primary_s + extension_s:
            out.append(row)
            continue
        new_row = dict(row)
        need = floor - primary_s - extension_s
        raise_primary = min(need, max(0, 10 - primary_s))
        new_primary = primary_s + raise_primary
        need -= raise_primary
        new_extension = extension_s
        if need > 0:
            new_extension = min(15, max(_CARRIED_EXTENSION_MIN_S, extension_s + need))
        new_row["primary_duration_s"] = new_primary
        new_row["extension_budget_s"] = new_extension
        new_row["speech_floor_s"] = floor
        changed = True
        out.append(new_row)
    return out if changed else clip_rows


def complete_clip_speech(
    view: Any,
    subject: str,
    frames: list[Any],
    clip_rows: list[dict[str, Any]],
    *,
    grow_extension: bool = True,
) -> list[dict[str, Any]]:
    """Return the planner clips with every effective line placed in exactly one.

    Clip Planner reads the pictures, and a picture only names the speech its
    own event delivers, so the lines carried into this container from
    unwrapped events (see :func:`unwrapped_chrono_ids_in_span`) reached
    ``effective_dialogue`` but no ``speech[]``. Acting then honoured the clip
    ledger and left them unowned, and the container failed intake for the
    very lines the carry existed to save (live 2026-09-02, wave 10, 17 lines).

    This is mechanical placement of a pointer the chronicle already wrote:
    each missing line goes to the clip whose depicted moment is the latest one
    at or before the line's own moment in lane order, or the first clip when
    nothing precedes it. Rows are marked ``carried_from`` so the actors know
    the line is spoken during that clip though no picture depicts its moment.
    Existing rows are never moved, reordered or duplicated.

    Clip Planner sized each clip before the carry, so the carried rows go to
    the clip's extension segment and its ``extension_budget_s`` grows by the
    time those words take at a natural pace (bounded to the provider's 2..15s
    continuation window). A four-second clip that suddenly owns four lines
    would otherwise ask the provider for the impossible and Whisper would
    flag it (live 2026-09-02: twelve of eighteen clips).

    The clock may only grow where Motion can still author against it, which
    is the moment Clip Planner's plan is stored (before Acting and Motion
    run). Package compilation passes ``grow_extension=False``: it places any
    line an older plan left out so ownership stays complete, but never adds
    an extension no Motion object describes.
    """
    speech_ids = list(effective_speech_tags(view, subject, frames))
    if not speech_ids or not clip_rows:
        return clip_rows
    placed: set[str] = set()
    for row in clip_rows:
        for entry in row.get("speech") or []:
            if isinstance(entry, dict):
                placed.add(_text(entry.get("dialogue_id")))
            elif isinstance(entry, str):
                placed.add(entry.strip())
    missing = [cid for cid in speech_ids if cid not in placed]
    if not missing:
        return clip_rows

    positions = _chrono_position_index(view)
    line_chr = _line_chrono_ids(view)
    frames_by_id = {getattr(frame, "cid", ""): frame for frame in frames}

    def clip_position(row: dict[str, Any]) -> tuple[int, int] | None:
        best: tuple[int, int] | None = None
        for entry in row.get("frames") or []:
            frame_id = _text(entry.get("frame_id")) if isinstance(entry, dict) else _text(entry)
            frame = frames_by_id.get(frame_id)
            if frame is None:
                continue
            for chr_id in _frame_chrono_ids(view, frame):
                position = positions.get(chr_id)
                if position is not None and (best is None or position > best):
                    best = position
        return best

    clip_positions = [clip_position(row) for row in clip_rows]
    completed = [dict(row, speech=list(row.get("speech") or [])) for row in clip_rows]
    added_seconds = [0.0 for _row in clip_rows]
    for cid in missing:
        line_position = positions.get(line_chr.get(cid, ""))
        target = 0
        if line_position is not None:
            for index, position in enumerate(clip_positions):
                if position is not None and position[0] == line_position[0] and position <= line_position:
                    target = index
        completed[target]["speech"].append(
            {
                "dialogue_id": cid,
                "segment": "extension" if grow_extension else "primary",
                "carried_from": line_chr.get(cid, ""),
            }
        )
        added_seconds[target] += _carried_speech_seconds(view, cid)
    for index, seconds in enumerate(added_seconds):
        if seconds <= 0 or not grow_extension:
            continue
        current = completed[index].get("extension_budget_s")
        current_s = int(current) if isinstance(current, int) and not isinstance(current, bool) else 0
        raised = current_s + math.ceil(seconds)
        completed[index]["extension_budget_s"] = max(
            _CARRIED_EXTENSION_MIN_S, min(_CARRIED_EXTENSION_MAX_S, raised)
        )
        completed[index]["carried_speech_s"] = math.ceil(seconds)
    return completed
