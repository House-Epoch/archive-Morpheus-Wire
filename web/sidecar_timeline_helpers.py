from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class TimelineHelperContext:
    project_dir: Path
    load_json: Callable[[Path, Any], Any]
    workspace_snapshot: Callable[[str], dict[str, Any]]


def timeline_prompt_path(project_dir: Path, frame_id: str, kind: str) -> Path:
    root = project_dir / ("video" if kind == "video" else "frames") / "prompts"
    return root / f"{frame_id}_{kind}.json"


def normalize_timeline_duration(value: float | int | None) -> float:
    try:
        numeric = float(value if value is not None else 5)
    except Exception:
        numeric = 5.0
    return round(max(2.0, min(10.0, numeric)), 1)


def normalize_video_request_duration(value: float | int | None) -> int:
    try:
        numeric = float(value if value is not None else 5)
    except Exception:
        numeric = 5.0
    return max(2, min(10, math.ceil(numeric)))


def normalize_timeline_trim(value: float | int | None) -> float:
    try:
        numeric = float(value if value is not None else 0)
    except Exception:
        numeric = 0.0
    return round(max(0.0, min(10.0, numeric)), 1)


def timeline_image_rel_from_url(image_url: str | None) -> str | None:
    if not image_url:
        return None
    image_url = str(image_url).split("?", 1)[0]
    project_prefix = "/api/projects/"
    legacy_prefix = "/api/project/file/"
    if str(image_url).startswith(project_prefix):
        parts = str(image_url).split("/", 5)
        if len(parts) >= 6 and parts[4] == "file":
            return parts[5]
    return image_url[len(legacy_prefix):] if str(image_url).startswith(legacy_prefix) else str(image_url)


def set_timeline_frame_duration(
    frame_id: str,
    duration: float,
    overrides: dict[str, Any],
    *,
    context: TimelineHelperContext,
) -> None:
    expanded_frames = overrides.get("expandedFrames") or []
    expanded = next((item for item in expanded_frames if item.get("id") == frame_id), None)
    if expanded is not None:
        expanded["duration"] = normalize_timeline_duration(duration)
        overrides["expandedFrames"] = expanded_frames
        return

    video_prompt_path = timeline_prompt_path(context.project_dir, frame_id, "video")
    video_prompt = context.load_json(video_prompt_path, {})
    video_prompt["duration"] = normalize_timeline_duration(duration)
    video_prompt_path.parent.mkdir(parents=True, exist_ok=True)
    video_prompt_path.write_text(json.dumps(video_prompt, indent=2) + "\n", encoding="utf-8")


def set_timeline_frame_dialogue(frame_id: str, dialogue_id: str | None, overrides: dict[str, Any]) -> None:
    expanded_frames = overrides.get("expandedFrames") or []
    expanded = next((item for item in expanded_frames if item.get("id") == frame_id), None)
    if expanded is not None:
        expanded["dialogueId"] = dialogue_id
        overrides["expandedFrames"] = expanded_frames
        return

    frame_overrides = overrides.get("frameOverrides") or {}
    current = dict(frame_overrides.get(frame_id) or {})
    current["dialogueId"] = dialogue_id
    frame_overrides[frame_id] = current
    overrides["frameOverrides"] = frame_overrides


def set_timeline_frame_trim(
    frame_id: str,
    overrides: dict[str, Any],
    *,
    trim_start: float | None = None,
    trim_end: float | None = None,
) -> None:
    expanded_frames = overrides.get("expandedFrames") or []
    expanded = next((item for item in expanded_frames if item.get("id") == frame_id), None)
    if expanded is not None:
        if trim_start is not None:
            expanded["trimStart"] = normalize_timeline_trim(trim_start)
        if trim_end is not None:
            expanded["trimEnd"] = normalize_timeline_trim(trim_end)
        overrides["expandedFrames"] = expanded_frames
        return

    frame_overrides = overrides.get("frameOverrides") or {}
    current = dict(frame_overrides.get(frame_id) or {})
    if trim_start is not None:
        current["trimStart"] = normalize_timeline_trim(trim_start)
    if trim_end is not None:
        current["trimEnd"] = normalize_timeline_trim(trim_end)
    frame_overrides[frame_id] = current
    overrides["frameOverrides"] = frame_overrides


def set_timeline_frame_image(frame_id: str, image_rel: str, overrides: dict[str, Any]) -> None:
    expanded_frames = overrides.get("expandedFrames") or []
    expanded = next((item for item in expanded_frames if item.get("id") == frame_id), None)
    if expanded is not None:
        expanded["imageRel"] = image_rel
        overrides["expandedFrames"] = expanded_frames


def set_timeline_frame_prompt(
    frame_id: str,
    prompt: str,
    overrides: dict[str, Any],
    *,
    context: TimelineHelperContext,
) -> None:
    expanded_frames = overrides.get("expandedFrames") or []
    expanded = next((item for item in expanded_frames if item.get("id") == frame_id), None)
    if expanded is not None:
        expanded["prompt"] = prompt
        overrides["expandedFrames"] = expanded_frames
        return

    image_prompt_path = timeline_prompt_path(context.project_dir, frame_id, "image")
    image_prompt = context.load_json(image_prompt_path, {})
    image_prompt["prompt"] = prompt
    image_prompt_path.parent.mkdir(parents=True, exist_ok=True)
    image_prompt_path.write_text(json.dumps(image_prompt, indent=2) + "\n", encoding="utf-8")


def set_timeline_dialogue_override(
    dialogue_id: str,
    field: str,
    value: Any,
    overrides: dict[str, Any],
) -> None:
    dialogue_overrides = overrides.get("dialogueOverrides") or {}
    current = dict(dialogue_overrides.get(dialogue_id) or {})
    current[field] = value
    dialogue_overrides[dialogue_id] = current
    overrides["dialogueOverrides"] = dialogue_overrides


def redistribute_dialogue_frames(
    project_id: str,
    dialogue_id: str,
    overrides: dict[str, Any],
    *,
    context: TimelineHelperContext,
    pinned_frame_id: str | None = None,
    pinned_duration: float | None = None,
) -> None:
    snapshot = context.workspace_snapshot(project_id)
    dialogue = next((item for item in snapshot["dialogueBlocks"] if item["id"] == dialogue_id), None)
    if not dialogue:
        return

    linked_frame_ids = list(dialogue.get("linkedFrameIds") or [])
    if not linked_frame_ids:
        return

    effective_total = max(float(dialogue.get("duration") or 0), float(len(linked_frame_ids) * 2))
    effective_total = round(effective_total, 1)
    if effective_total != float(dialogue.get("duration") or 0):
        set_timeline_dialogue_override(dialogue_id, "duration", effective_total, overrides)

    if len(linked_frame_ids) == 1:
        only_frame = linked_frame_ids[0]
        duration = normalize_timeline_duration(pinned_duration if pinned_frame_id == only_frame else effective_total)
        set_timeline_frame_duration(only_frame, duration, overrides, context=context)
        set_timeline_dialogue_override(dialogue_id, "duration", duration, overrides)
        return

    assignments: dict[str, float] = {}
    if pinned_frame_id and pinned_frame_id in linked_frame_ids and pinned_duration is not None:
        max_pinned = max(2.0, effective_total - float((len(linked_frame_ids) - 1) * 2))
        assignments[pinned_frame_id] = min(normalize_timeline_duration(pinned_duration), round(max_pinned, 1))

    remaining_ids = [frame_id for frame_id in linked_frame_ids if frame_id not in assignments]
    remaining_total = effective_total - sum(assignments.values())
    if remaining_ids:
        min_required = float(len(remaining_ids) * 2)
        if remaining_total < min_required:
            remaining_total = min_required
            effective_total = round(sum(assignments.values()) + remaining_total, 1)
            set_timeline_dialogue_override(dialogue_id, "duration", effective_total, overrides)
        base_value = round(remaining_total / len(remaining_ids), 1)
        running_total = sum(assignments.values())
        for index, frame_id in enumerate(remaining_ids):
            if index == len(remaining_ids) - 1:
                duration = round(effective_total - running_total, 1)
            else:
                duration = base_value
                running_total += duration
            assignments[frame_id] = normalize_timeline_duration(duration)

    for frame_id, duration in assignments.items():
        set_timeline_frame_duration(frame_id, duration, overrides, context=context)
