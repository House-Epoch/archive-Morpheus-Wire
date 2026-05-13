"""Frame-owned dialogue access helpers.

Dialogue is migrating from the legacy top-level registry onto ``FrameNode``.
These helpers give downstream consumers one stable read surface during the
transition while still tolerating old saved graphs.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from graph.schema import FrameNode, NarrativeGraph


def _compact(value: Any) -> str:
    return " ".join(str(value or "").split())


def frame_dialogue_id(frame: FrameNode, turn: Any, index: int) -> str:
    return str(
        getattr(turn, "text_coordinate", "")
        or getattr(turn, "dialogue_id", "")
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
        if not _compact(getattr(turn, "text", "")) and not _compact(getattr(turn, "cast_id", "")):
            continue
        generated.append(frame_dialogue_id(frame, turn, index))
    return list(dict.fromkeys(generated))


def _frame_sequence(graph: NarrativeGraph) -> list[tuple[str, FrameNode]]:
    ordered_ids = [frame_id for frame_id in graph.frame_order if frame_id in graph.frames]
    ordered_ids.extend(
        frame_id for frame_id in graph.frames.keys() if frame_id not in ordered_ids
    )
    return [(frame_id, graph.frames[frame_id]) for frame_id in ordered_ids]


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
        key=lambda item: (int(getattr(item[1], "order", 0) or 0), item[0]),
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
    text = _compact(getattr(turn, "text", "") or getattr(turn, "raw_line", "") or getattr(turn, "line", ""))
    cast_id = _compact(getattr(turn, "cast_id", ""))
    speaker = _compact(getattr(turn, "speaker_tag", "") or getattr(turn, "speaker", "") or cast_id)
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
            getattr(turn, "tone_delivery", "")
            or getattr(turn, "performance_direction", "")
        ),
        "env_tags": "",
        "env_location": None,
        "env_distance": None,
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
            "order": getattr(legacy, "order", record["order"]),
            "reaction_frame_ids": list(getattr(legacy, "reaction_frame_ids", []) or []),
            "frame_segments": [
                segment.model_dump(mode="json") if hasattr(segment, "model_dump") else dict(segment)
                for segment in list(getattr(legacy, "frame_segments", []) or [])
            ],
            "env_tags": getattr(legacy, "env_tags", "") or "",
            "env_location": getattr(legacy, "env_location", None),
            "env_distance": getattr(legacy, "env_distance", None),
        }
        for key, value in legacy_values.items():
            if value not in (None, "", []):
                record[key] = value
    return record


def legacy_dialogue_record(dialogue_id: str, dialogue: Any) -> dict[str, Any]:
    extension_prompts = list(getattr(dialogue, "video_extension_prompts", []) or [])
    extension_prompt = getattr(dialogue, "video_extension_prompt", "") or ""
    if extension_prompt and not extension_prompts:
        extension_prompts = [extension_prompt]
    frame_id = getattr(dialogue, "primary_visual_frame", "") or getattr(dialogue, "start_frame", "")
    return {
        "dialogue_id": dialogue_id,
        "beat_id": getattr(dialogue, "beat_id", "") or getattr(dialogue, "scene_id", ""),
        "scene_id": getattr(dialogue, "beat_id", "") or getattr(dialogue, "scene_id", ""),
        "order": int(getattr(dialogue, "order", 0) or 0),
        "speaker": getattr(dialogue, "speaker", "") or "",
        "cast_id": getattr(dialogue, "cast_id", "") or "",
        "start_frame": getattr(dialogue, "start_frame", "") or frame_id,
        "end_frame": getattr(dialogue, "end_frame", "") or frame_id,
        "primary_visual_frame": frame_id,
        "reaction_frame_ids": list(getattr(dialogue, "reaction_frame_ids", []) or []),
        "frame_segments": [
            segment.model_dump(mode="json") if hasattr(segment, "model_dump") else dict(segment)
            for segment in list(getattr(dialogue, "frame_segments", []) or [])
        ],
        "frame_id": frame_id,
        "line": getattr(dialogue, "line", "") or getattr(dialogue, "raw_line", "") or "",
        "raw_line": getattr(dialogue, "raw_line", "") or getattr(dialogue, "line", "") or "",
        "performance_direction": getattr(dialogue, "performance_direction", "") or "",
        "env_tags": getattr(dialogue, "env_tags", "") or "",
        "env_location": getattr(dialogue, "env_location", None),
        "env_distance": getattr(dialogue, "env_distance", None),
        "env_medium": getattr(dialogue, "env_medium", None),
        "env_intensity": getattr(dialogue, "env_intensity", None),
        "env_atmosphere": list(getattr(dialogue, "env_atmosphere", []) or []),
        "estimated_duration_sec": getattr(dialogue, "estimated_duration_sec", None),
        "primary_clip_duration_sec": getattr(dialogue, "primary_clip_duration_sec", None),
        "video_extension_required": bool(getattr(dialogue, "video_extension_required", False)),
        "video_extension_count": int(getattr(dialogue, "video_extension_count", 0) or 0),
        "video_extension_total_duration_sec": float(getattr(dialogue, "video_extension_total_duration_sec", 0.0) or 0.0),
        "video_extension_segment_duration_sec": int(getattr(dialogue, "video_extension_segment_duration_sec", 0) or 0),
        "video_extension_prompt": extension_prompt,
        "video_extension_prompts": extension_prompts,
        "video_extension_paths": list(getattr(dialogue, "video_extension_paths", []) or []),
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
            if not _compact(getattr(turn, "text", "")) and not _compact(getattr(turn, "cast_id", "")):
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


def frame_dialogue_records(
    graph: NarrativeGraph,
    frame_id: str,
    *,
    include_legacy_fallback: bool = True,
) -> list[dict[str, Any]]:
    frame = graph.frames.get(frame_id)
    linked_dialogue_ids = set(frame_dialogue_ids(frame)) if frame is not None else set()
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
    ]


def dialogue_records_by_id(graph: NarrativeGraph) -> dict[str, dict[str, Any]]:
    return {
        str(record["dialogue_id"]): record
        for record in iter_frame_dialogue_records(graph)
        if record.get("dialogue_id")
    }
