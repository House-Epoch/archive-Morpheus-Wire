"""Package execution facade for faithful Story Atom Video-v2 transport.

The generic package executor remains in :mod:`execute_core`. This facade adds
only transport mechanics that the v2 contract requires: partition authored
extension Motion/Acting by provider window and preserve the exact logical
extension duration. Story Atom's primary Motion timeline is already serialized
by ``clip_runtime.clip_owned_prompt``. No semantic decision is repaired here.
"""
from __future__ import annotations

import json
import math
from typing import Any

from pipeline.storyatom.packages.clip_runtime import VIDEO_V2_PROVIDER_PRESET, is_video_v2
from pipeline.storyatom.packages.video_capabilities import default_video_capabilities

from . import execute_core as _core
from .execute_core import *  # noqa: F401,F403 - preserve established executor API

_ORIGINAL_CLIP_OWNED_PROMPT = _core.clip_owned_prompt
_MIN_CONTINUATION_S = 2.0
_PRIMARY_TIMELINE_MARKER = "[MOTION TIMELINE — STORY ATOM PRIMARY]"


def __getattr__(name: str) -> Any:
    return getattr(_core, name)


def _number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RuntimeError(f"v2 {label} must be an authored JSON number")
    if isinstance(value, float) and not math.isfinite(value):
        raise RuntimeError(f"v2 {label} must be finite")
    if isinstance(value, int) and value.bit_length() > 1024:
        raise RuntimeError(f"v2 {label} is too large for a provider clock")
    return float(value)


def _timeline_rows(value: Any, label: str) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise RuntimeError(f"v2 {label} must be the authored JSON list from Story Atom")
    rows: list[dict[str, Any]] = []
    for index, row in enumerate(value):
        if not isinstance(row, dict):
            raise RuntimeError(f"v2 {label}[{index}] is not an authored object")
        start_key = "start_s" if "start_s" in row else "start"
        end_key = "end_s" if "end_s" in row else "end"
        if start_key not in row or end_key not in row:
            raise RuntimeError(f"v2 {label}[{index}] must carry authored start_s/end_s timing")
        start = _number(row.get(start_key), f"{label}[{index}].{start_key}")
        end = _number(row.get(end_key), f"{label}[{index}].{end_key}")
        if start < 0 or end <= start:
            raise RuntimeError(f"v2 {label}[{index}] has invalid authored timing {start:g}-{end:g}s")
        rows.append(dict(row))
    return rows


def _timeline_interval(row: dict[str, Any], label: str) -> tuple[float, float]:
    start_key = "start_s" if "start_s" in row else "start"
    end_key = "end_s" if "end_s" in row else "end"
    return (
        _number(row.get(start_key), f"{label}.{start_key}"),
        _number(row.get(end_key), f"{label}.{end_key}"),
    )


def _timeline_block(
    rows: list[dict[str, Any]],
    *,
    title: str,
    window_start: float = 0.0,
    window_end: float | None = None,
) -> str:
    """Serialize authored Motion rows, optionally clipped/rebased to one window."""
    if not rows:
        return ""
    lines = [title]
    for index, row in enumerate(rows):
        start, end = _timeline_interval(row, f"motion timeline row {index}")
        if window_end is not None and (end <= window_start or start >= window_end):
            continue
        local = dict(row)
        start_key = "start_s" if "start_s" in row else "start"
        end_key = "end_s" if "end_s" in row else "end"
        if window_end is not None:
            local[start_key] = max(start, window_start) - window_start
            local[end_key] = min(end, window_end) - window_start
            local["authored_start_s"] = start
            local["authored_end_s"] = end
        lines.append(json.dumps(local, ensure_ascii=False, sort_keys=False, default=str))
    return "\n".join(lines) if len(lines) > 1 else ""


def clip_owned_prompt(package: dict[str, Any]) -> str:
    """Use the runtime prompt and add a timeline only for older v2 runtime code."""
    prompt = _ORIGINAL_CLIP_OWNED_PROMPT(package)
    if not is_video_v2(package) or _PRIMARY_TIMELINE_MARKER in prompt:
        return prompt
    motion = package.get("motion")
    if not isinstance(motion, dict):
        raise RuntimeError("v2 motion must be the authored Story Atom object")
    rows = _timeline_rows(motion.get("timeline"), "motion.timeline")
    block = _timeline_block(rows, title=_PRIMARY_TIMELINE_MARKER)
    return prompt.rstrip() + ("\n\n" + block if block else "") + "\n"


def _dialogue_rows(extension: dict[str, Any]) -> list[dict[str, Any]]:
    value = extension.get("dialogue")
    if not isinstance(value, list):
        raise RuntimeError("v2 extension.dialogue must be the authored Story Atom list")
    rows: list[dict[str, Any]] = []
    for index, row in enumerate(value):
        if not isinstance(row, dict):
            raise RuntimeError(f"v2 extension.dialogue[{index}] is not an authored object")
        start = _number(row.get("start_s"), f"extension.dialogue[{index}].start_s")
        end = _number(row.get("end_s"), f"extension.dialogue[{index}].end_s")
        if start < 0 or end <= start:
            raise RuntimeError(f"v2 extension.dialogue[{index}] has invalid authored timing")
        rows.append(row)
    return rows


def _format_v2_extension_segment(package: dict[str, Any], start_s: float, end_s: float) -> str:
    extension = package.get("extension")
    if not isinstance(extension, dict):
        raise RuntimeError("v2 extension must be the authored Story Atom object")
    direction = extension.get("motion_direction")
    if not isinstance(direction, str) or not direction.strip():
        raise RuntimeError("v2 extension.motion_direction must be the authored Story Atom string")
    motion_rows = _timeline_rows(extension.get("timeline"), "extension.timeline")
    timeline = _timeline_block(
        motion_rows,
        title="[CONTINUATION MOTION TIMELINE — THIS WINDOW ONLY]",
        window_start=start_s,
        window_end=end_s,
    )
    lines = [
        VIDEO_V2_PROVIDER_PRESET,
        f"[CONTINUATION WINDOW] Continue the same logical clip from authored extension t={start_s:.2f}s through t={end_s:.2f}s. Do not replay earlier dialogue or action.",
    ]
    # Overall prose establishes the extension once. Later windows are driven by
    # their authored Motion timeline slice so the beginning is not replayed.
    if start_s == 0.0 or not motion_rows:
        lines.extend(["[CONTINUATION OVERALL MOTION — STORY ATOM]", direction.strip()])
    if timeline:
        lines.append(timeline)
    elif motion_rows:
        lines.append(
            "[CONTINUATION MOTION TIMELINE — THIS WINDOW ONLY]\n"
            "No authored Motion row overlaps this provider window; do not invent a new event."
        )

    dialogue_lines: list[str] = []
    for index, row in enumerate(_dialogue_rows(extension)):
        line_start = _number(row.get("start_s"), f"extension.dialogue[{index}].start_s")
        line_end = _number(row.get("end_s"), f"extension.dialogue[{index}].end_s")
        if line_end <= start_s or line_start >= end_s:
            continue
        if line_start < start_s or line_end > end_s:
            raise RuntimeError(
                f"v2 extension dialogue {row.get('dialogue_id') or index} crosses provider window {start_s:g}-{end_s:g}s; "
                "Morpheus refuses to duplicate or truncate authored speech"
            )
        local_start = line_start - start_s
        local_end = line_end - start_s
        speaker = str(row.get("speaker_id") or "").strip()
        delivery = str(row.get("delivery") or "").strip()
        text = str(row.get("text") or "")
        meta = " | ".join(
            part for part in (f"{local_start:.2f}-{local_end:.2f}", speaker, delivery) if part
        )
        dialogue_lines.append(f"{meta}\n\"{text}\"")
    if dialogue_lines:
        lines.extend(
            [
                "[DIALOGUE / SPOKEN PERFORMANCE — THIS WINDOW ONLY]",
                "\n".join(dialogue_lines),
            ]
        )
    return "\n\n".join(part for part in lines if part).strip()


def _v2_extension_transport(
    package: dict[str, Any], duration_s: int
) -> tuple[tuple[str, ...], tuple[float, ...]]:
    """Partition one logical extension exactly into provider-safe authored windows."""
    if duration_s <= 0:
        return (), ()
    extension = package.get("extension")
    if not isinstance(extension, dict):
        raise RuntimeError("v2 extension must be the authored Story Atom object")
    capabilities = default_video_capabilities()
    max_window = float(capabilities.max_continuation_duration_s)
    total = float(duration_s)
    if total < _MIN_CONTINUATION_S:
        raise RuntimeError(f"v2 logical extension {total:g}s is below the provider-safe 2s minimum")
    dialogue = _dialogue_rows(extension)
    for index, row in enumerate(dialogue):
        start = _number(row.get("start_s"), f"extension.dialogue[{index}].start_s")
        end = _number(row.get("end_s"), f"extension.dialogue[{index}].end_s")
        if end > total:
            raise RuntimeError(
                f"v2 extension dialogue {row.get('dialogue_id') or index} exceeds authored {total:g}s budget"
            )
        if end - start > max_window:
            raise RuntimeError(
                f"v2 extension dialogue {row.get('dialogue_id') or index} is longer than one provider continuation window"
            )

    motion_rows = _timeline_rows(extension.get("timeline"), "extension.timeline")
    for index, row in enumerate(motion_rows):
        _start, end = _timeline_interval(row, f"extension.timeline[{index}]")
        if end > total:
            raise RuntimeError(f"v2 extension.timeline[{index}] exceeds authored {total:g}s budget")
    if total > max_window and not motion_rows:
        raise RuntimeError(
            "v2 logical extension requires multiple provider calls but carries no authored extension.timeline; "
            "Morpheus refuses to duplicate or invent Motion across transport windows"
        )

    windows: list[tuple[float, float]] = []
    cursor = 0.0
    while total - cursor > max_window:
        end = cursor + max_window
        remainder = total - end
        if 0 < remainder < _MIN_CONTINUATION_S:
            end -= _MIN_CONTINUATION_S - remainder

        crossing: list[tuple[float, float]] = []
        for index, row in enumerate(dialogue):
            start = _number(row.get("start_s"), f"extension.dialogue[{index}].start_s")
            stop = _number(row.get("end_s"), f"extension.dialogue[{index}].end_s")
            if start < end < stop:
                crossing.append((start, stop))
        if crossing:
            candidate = min(start for start, _stop in crossing)
            current_len = candidate - cursor
            remaining = total - candidate
            if current_len >= _MIN_CONTINUATION_S and remaining >= _MIN_CONTINUATION_S:
                end = candidate
        if end - cursor < _MIN_CONTINUATION_S or end - cursor > max_window:
            raise RuntimeError(
                f"cannot transport Story Atom extension window {cursor:g}-{end:g}s without changing authored timing"
            )
        windows.append((cursor, end))
        cursor = end

    final = total - cursor
    if final > 0:
        if final < _MIN_CONTINUATION_S or final > max_window:
            raise RuntimeError(
                f"cannot transport final Story Atom extension window {cursor:g}-{total:g}s without changing authored timing"
            )
        windows.append((cursor, total))

    durations = tuple(end - start for start, end in windows)
    if abs(sum(durations) - total) > 1e-6:
        raise RuntimeError(
            "provider continuation partition drifted from Story Atom authored extension budget"
        )
    prompts = tuple(
        _format_v2_extension_segment(package, start, end) for start, end in windows
    )
    return prompts, durations


# The generic executor resolves these names dynamically when it runs a clip.
_core.clip_owned_prompt = clip_owned_prompt
_core._format_v2_extension_segment = _format_v2_extension_segment
_core._v2_extension_transport = _v2_extension_transport

__all__ = [name for name in globals() if not name.startswith("_")] + [
    "_format_v2_extension_segment",
    "_v2_extension_transport",
]
