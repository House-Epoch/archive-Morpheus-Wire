"""Frame-owned dialogue access helpers.

Dialogue is migrating from the legacy top-level registry onto ``FrameNode``.
These helpers give downstream consumers one stable read surface during the
transition while still tolerating old saved graphs.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from pipeline.graph.schema import FrameNode, NarrativeGraph


def _compact(value: Any) -> str:
    return " ".join(str(value or "").split())


def _value(item: Any, key: str, default: Any = None) -> Any:
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def _record_dict(item: Any) -> dict[str, Any]:
    if hasattr(item, "model_dump"):
        return item.model_dump(mode="json")
    if isinstance(item, dict):
        return dict(item)
    return {}


def frame_dialogue_id(frame: FrameNode, turn: Any, index: int) -> str:
    return str(
        _value(turn, "text_coordinate", "")
        or _value(turn, "dialogue_id", "")
        or f"{frame.frame_id}_dialogue_{index:02d}"
    ).strip()


def frame_dialogue_ids(frame: FrameNode) -> list[str]:
    ids = [
        str(value).strip()
        for value in (getattr(frame, "dialogue_ids", []) or [])
        if str(value).strip()
    ]
    if ids:
        return list(dict.fromkeys(ids))

    generated: list[str] = []
    for index, turn in enumerate(getattr(frame, "dialogue", []) or [], start=1):
        if not _compact(_value(turn, "text", "")) and not _compact(_value(turn, "cast_id", "")):
            continue
        generated.append(frame_dialogue_id(frame, turn, index))
    return list(dict.fromkeys(generated))


def _frame_sequence(graph: NarrativeGraph) -> list[tuple[str, FrameNode]]:
    ordered_ids = [frame_id for frame_id in graph.frame_order if frame_id in graph.frames]
    ordered_ids.extend(
        frame_id for frame_id in graph.frames.keys() if frame_id not in ordered_ids
    )
    return [(frame_id, graph.frames[frame_id]) for frame_id in ordered_ids]


def _frame_span_index(graph: NarrativeGraph) -> dict[str, int]:
    """Map every frame to its global position for span checks.

    Ordered by ``FrameNode.sequence_index`` (the canonical global ordering,
    enforced monotonic with ``frame_order``) so span coverage stays correct
    even when ``graph.frame_order`` is incomplete. Built once per
    ``frame_dialogue_records`` call and reused for O(1) membership tests on the
    per-frame prompt-assembly hot path.
    """
    ordered = sorted(
        graph.frames,
        key=lambda fid: getattr(graph.frames[fid], "sequence_index", 0) or 0,
    )
    return {fid: idx for idx, fid in enumerate(ordered)}


def _legacy_dialogue_sequence(graph: NarrativeGraph) -> Iterable[tuple[str, Any]]:
    seen: set[str] = set()
    for dialogue_id in graph.dialogue_order:
        dialogue = graph.dialogue.get(dialogue_id)
        if dialogue is None:
            continue
        seen.add(dialogue_id)
        yield dialogue_id, dialogue
    for dialogue_id, dialogue in sorted(
        graph.dialogue.items(),
        key=lambda item: (int(_value(item[1], "order", 0) or 0), item[0]),
    ):
        if dialogue_id in seen:
            continue
        yield dialogue_id, dialogue


def frame_dialogue_record(
    graph: NarrativeGraph,
    frame: FrameNode,
    turn: Any,
    index: int,
) -> dict[str, Any]:
    environment = getattr(frame, "dialogue_environment", None)
    dialogue_id = frame_dialogue_id(frame, turn, index)
    text = _compact(_value(turn, "text", "") or _value(turn, "raw_line", "") or _value(turn, "line", ""))
    cast_id = _compact(_value(turn, "cast_id", ""))
    speaker = _compact(_value(turn, "speaker_tag", "") or _value(turn, "speaker", "") or cast_id)
    record = {
        "dialogue_id": dialogue_id,
        "beat_id": frame.beat_id,
        "scene_id": frame.beat_id,
        "order": index - 1,
        "speaker": speaker,
        "cast_id": cast_id,
        "start_frame": frame.frame_id,
        "end_frame": frame.frame_id,
        "primary_visual_frame": frame.frame_id,
        "reaction_frame_ids": [],
        "frame_segments": [],
        "frame_id": frame.frame_id,
        "line": text,
        "raw_line": text,
        "performance_direction": _compact(
            _value(turn, "tone_delivery", "")
            or _value(turn, "performance_direction", "")
        ),
        "env_tags": (getattr(environment, "tags", "") or "") if environment is not None else "",
        "env_location": getattr(environment, "location", None) if environment is not None else None,
        "env_distance": getattr(environment, "distance", None) if environment is not None else None,
        "env_medium": getattr(environment, "medium", None) if environment is not None else None,
        "env_intensity": getattr(environment, "intensity", None) if environment is not None else None,
        "env_atmosphere": list(getattr(environment, "atmosphere", []) or []) if environment is not None else [],
        "estimated_duration_sec": getattr(frame, "estimated_dialogue_duration_sec", None),
        "primary_clip_duration_sec": getattr(frame, "primary_clip_duration_sec", None),
        "video_extension_required": bool(getattr(frame, "video_extension_required", False)),
        "video_extension_count": int(getattr(frame, "video_extension_count", 0) or 0),
        "video_extension_total_duration_sec": float(getattr(frame, "video_extension_total_duration_sec", 0.0) or 0.0),
        "video_extension_paths": list(getattr(frame, "video_extension_paths", []) or []),
        "video_extension_prompts": list(getattr(frame, "video_extension_prompts", []) or []),
    }

    legacy = graph.dialogue.get(dialogue_id)
    if legacy is not None:
        legacy_values = {
            "order": _value(legacy, "order", record["order"]),
            "reaction_frame_ids": list(_value(legacy, "reaction_frame_ids", []) or []),
            "frame_segments": [
                _record_dict(segment)
                for segment in list(_value(legacy, "frame_segments", []) or [])
            ],
            "env_tags": _value(legacy, "env_tags", "") or "",
            "env_location": _value(legacy, "env_location", None),
            "env_distance": _value(legacy, "env_distance", None),
        }
        for key, value in legacy_values.items():
            if value not in (None, "", []):
                record[key] = value
    return record


def legacy_dialogue_record(dialogue_id: str, dialogue: Any) -> dict[str, Any]:
    extension_prompts = list(_value(dialogue, "video_extension_prompts", []) or [])
    extension_prompt = _value(dialogue, "video_extension_prompt", "") or ""
    if extension_prompt and not extension_prompts:
        extension_prompts = [extension_prompt]
    frame_id = _value(dialogue, "primary_visual_frame", "") or _value(dialogue, "start_frame", "")
    return {
        "dialogue_id": dialogue_id,
        "beat_id": _value(dialogue, "beat_id", "") or _value(dialogue, "scene_id", ""),
        "scene_id": _value(dialogue, "beat_id", "") or _value(dialogue, "scene_id", ""),
        "order": int(_value(dialogue, "order", 0) or 0),
        "speaker": _value(dialogue, "speaker", "") or "",
        "cast_id": _value(dialogue, "cast_id", "") or "",
        "start_frame": _value(dialogue, "start_frame", "") or frame_id,
        "end_frame": _value(dialogue, "end_frame", "") or frame_id,
        "primary_visual_frame": frame_id,
        "reaction_frame_ids": list(_value(dialogue, "reaction_frame_ids", []) or []),
        "frame_segments": [
            _record_dict(segment)
            for segment in list(_value(dialogue, "frame_segments", []) or [])
        ],
        "frame_id": frame_id,
        "line": _value(dialogue, "line", "") or _value(dialogue, "raw_line", "") or "",
        "raw_line": _value(dialogue, "raw_line", "") or _value(dialogue, "line", "") or "",
        "performance_direction": _value(dialogue, "performance_direction", "") or "",
        "env_tags": _value(dialogue, "env_tags", "") or "",
        "env_location": _value(dialogue, "env_location", None),
        "env_distance": _value(dialogue, "env_distance", None),
        "env_medium": _value(dialogue, "env_medium", None),
        "env_intensity": _value(dialogue, "env_intensity", None),
        "env_atmosphere": list(_value(dialogue, "env_atmosphere", []) or []),
        "estimated_duration_sec": _value(dialogue, "estimated_duration_sec", None),
        "primary_clip_duration_sec": _value(dialogue, "primary_clip_duration_sec", None),
        "video_extension_required": bool(_value(dialogue, "video_extension_required", False)),
        "video_extension_count": int(_value(dialogue, "video_extension_count", 0) or 0),
        "video_extension_total_duration_sec": float(_value(dialogue, "video_extension_total_duration_sec", 0.0) or 0.0),
        "video_extension_segment_duration_sec": int(_value(dialogue, "video_extension_segment_duration_sec", 0) or 0),
        "video_extension_prompt": extension_prompt,
        "video_extension_prompts": extension_prompts,
        "video_extension_paths": list(_value(dialogue, "video_extension_paths", []) or []),
    }


def iter_frame_dialogue_records(
    graph: NarrativeGraph,
    *,
    include_legacy_fallback: bool = True,
) -> Iterable[dict[str, Any]]:
    seen: set[str] = set()
    emitted_order = 0
    for _frame_id, frame in _frame_sequence(graph):
        for index, turn in enumerate(getattr(frame, "dialogue", []) or [], start=1):
            if not _compact(_value(turn, "text", "")) and not _compact(_value(turn, "cast_id", "")):
                continue
            record = frame_dialogue_record(graph, frame, turn, index)
            dialogue_id = record["dialogue_id"]
            if graph.dialogue.get(dialogue_id) is None:
                record["order"] = emitted_order
            seen.add(dialogue_id)
            emitted_order += 1
            yield record

    if not include_legacy_fallback:
        return

    for dialogue_id, dialogue in _legacy_dialogue_sequence(graph):
        if dialogue_id in seen:
            continue
        yield legacy_dialogue_record(dialogue_id, dialogue)


def _frame_in_span(
    frame_index: dict[str, int],
    frame_id: str,
    start_frame: str,
    end_frame: str,
) -> bool:
    """True if ``frame_id`` falls within the inclusive [start, end] frame span.

    ``frame_index`` is a precomputed ``frame_id -> position`` map built from the
    complete frame ordering (see ``_ordered_frame_ids``). Using a shared map
    keeps the check O(1) on the per-frame prompt-assembly hot path and avoids
    silently dropping coverage when ``graph.frame_order`` is incomplete.
    """
    if not start_frame or not end_frame:
        return False
    if frame_id in (start_frame, end_frame):
        return True
    fi = frame_index.get(frame_id)
    si = frame_index.get(start_frame)
    ei = frame_index.get(end_frame)
    if fi is None or si is None or ei is None:
        return False
    return si <= fi <= ei


def frame_dialogue_records(
    graph: NarrativeGraph,
    frame_id: str,
    *,
    include_legacy_fallback: bool = True,
) -> list[dict[str, Any]]:
    frame = graph.frames.get(frame_id)
    linked_dialogue_ids = set(frame_dialogue_ids(frame)) if frame is not None else set()
    frame_index = _frame_span_index(graph)
    return [
        record
        for record in iter_frame_dialogue_records(
            graph,
            include_legacy_fallback=include_legacy_fallback,
        )
        if record.get("dialogue_id") in linked_dialogue_ids
        or record.get("frame_id") == frame_id
        or record.get("primary_visual_frame") == frame_id
        or frame_id in set(record.get("reaction_frame_ids") or [])
        or _frame_in_span(
            frame_index,
            frame_id,
            str(record.get("start_frame") or ""),
            str(record.get("end_frame") or ""),
        )
    ]


def dialogue_records_by_id(graph: NarrativeGraph) -> dict[str, dict[str, Any]]:
    return {
        str(record["dialogue_id"]): record
        for record in iter_frame_dialogue_records(graph)
        if record.get("dialogue_id")
    }


def _norm_name(value: Any) -> str:
    return _compact(str(value or "")).casefold()


def backfill_frame_dialogue_cast_ids(graph: NarrativeGraph) -> int:
    """Resolve a dialogue turn's `cast_id` from its `speaker_tag`.

    `speaker_tag` (a display name) and `cast_id` (an id) both default to "", and
    writers often author only the name. Downstream consumers disagree on the
    result: coverage keys the speaker on `cast_id` (so an empty id makes the
    speaker count as not-visible and every cast a listener), while the prompt
    prose prints the name. Filling `cast_id` from an unambiguous case-insensitive
    name match (or a `speaker_tag` that is already a cast id) keeps both readers
    in agreement. Ambiguous or unmatched names are left untouched.
    """
    cast = getattr(graph, "cast", {}) or {}
    by_name: dict[str, str] = {}
    ambiguous: set[str] = set()
    for cast_id, node in cast.items():
        name = _norm_name(getattr(node, "name", "") or "")
        if not name:
            continue
        if name in by_name and by_name[name] != cast_id:
            ambiguous.add(name)
        else:
            by_name[name] = cast_id
    for name in ambiguous:
        by_name.pop(name, None)

    changed = 0
    for frame in (getattr(graph, "frames", {}) or {}).values():
        for turn in getattr(frame, "dialogue", []) or []:
            if _compact(_value(turn, "cast_id", "")):
                continue
            tag = _compact(_value(turn, "speaker_tag", ""))
            if not tag:
                continue
            resolved = tag if tag in cast else by_name.get(_norm_name(tag), "")
            if resolved and hasattr(turn, "cast_id"):
                turn.cast_id = resolved
                changed += 1
    return changed


def propagate_dialogue_environment_continuity(graph: NarrativeGraph) -> int:
    """Forward-fill dialogue-environment medium/intensity across a scene.

    `FrameDialogueEnvironment.medium`/`intensity` default to None and are only
    authored on the frame where the medium (phone, radio, intercom) begins.
    Later same-scene frames that carry dialogue but omit the medium otherwise
    revert to a neutral delivery — the same omission->default reversion the cast
    and prop state passes correct. Scope is per-scene, matching those passes.
    """
    changed = 0
    last_medium = ""
    last_intensity = ""
    current_scene: object = object()  # sentinel: differs from any real scene_id
    for _frame_id, frame in _frame_sequence(graph):
        scene_id = str(getattr(frame, "scene_id", "") or "")
        if scene_id != current_scene:
            current_scene = scene_id
            last_medium = ""
            last_intensity = ""
        env = getattr(frame, "dialogue_environment", None)
        if env is None or not (getattr(frame, "dialogue", []) or []):
            continue
        medium = _compact(getattr(env, "medium", "") or "")
        if medium:
            last_medium = medium
        elif last_medium:
            env.medium = last_medium
            changed += 1
        intensity = _compact(getattr(env, "intensity", "") or "")
        if intensity:
            last_intensity = intensity
        elif last_intensity:
            env.intensity = last_intensity
            changed += 1
    return changed
