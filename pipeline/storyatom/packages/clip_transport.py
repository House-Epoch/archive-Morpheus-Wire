"""Morpheus clip plan: provider windows and billed seconds.

Story Atom emits logical clips with duration, owned frames, and prompts. It
does not know Grok's 10s request ceiling, continuation stitching, or the rate
card. Morpheus reads those authored seconds and turns them into the provider
calls it will actually make, then prices those seconds.

Primary overflow and authored extension use the same seam planner. Seams prefer
authored spoken deliveries, then Motion, then other authored clocks, and only
then the provider maximum.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pipeline.storyatom.packages.video_capabilities import default_video_capabilities

# Grok continuation is useless below 2s; shrink the first request instead.
_MIN_CONTINUATION_S = 2.0
_TIMESTAMPED_CLOCK = re.compile(
    r"^(?:"
    r"(?P<start>\d+\.\d{2})\s*[–-]\s*(?P<end>\d+\.\d{2})s"
    r"|"
    r"(?P<start_mm>\d{1,2}):(?P<start_ss>\d{2})\s*[–-]\s*(?P<end_mm>\d{1,2}):(?P<end_ss>\d{2})s"
    r")\s*:?\s*(?P<body>.+)$"
)


def _as_seconds(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return max(0, value)


def authored_clip_seconds(package: Mapping[str, Any]) -> tuple[int, int]:
    """Return (primary_s, extension_s) exactly as Story Atom authored them."""
    primary = _as_seconds(package.get("duration_s"))
    extension = package.get("extension")
    extra = 0
    if isinstance(extension, Mapping):
        if "budget_s" in extension:
            extra = _as_seconds(extension.get("budget_s"))
        else:
            extra = _as_seconds(extension.get("duration_s"))
    return primary, extra


def billed_clip_seconds(package: Mapping[str, Any]) -> float:
    """Seconds Morpheus will request from the video provider for one logical clip.

    A 14s primary is 10s generate + 4s continuation, still 14 billed seconds.
    An authored extension adds its own seconds on top. Unknown duration is 0
    so the spend sealer can fall back to the unknown-clip worst case.
    """
    primary, extra = authored_clip_seconds(package)
    return float(primary + extra)


def provider_request_seconds(logical_s: float, *, maximum: int | None = None) -> int:
    """Integer seconds one xAI request will accept for a logical window.

    Provider clocks are integers. The planner keeps fractional authored
    windows; this only rounds the request up. Callers must trim the physical
    output back to the authored logical duration.
    """
    capabilities = default_video_capabilities()
    cap = int(maximum if maximum is not None else capabilities.max_continuation_duration_s)
    try:
        seconds = float(logical_s)
    except (TypeError, ValueError):
        seconds = 0.0
    if not math.isfinite(seconds) or seconds <= 0:
        raise RuntimeError("provider request needs a positive authored window")
    return max(1, min(cap, int(math.ceil(seconds - 1e-9))))


def _interval(row: Mapping[str, Any], label: str) -> tuple[float, float]:
    start_key = "start_s" if "start_s" in row else "start"
    end_key = "end_s" if "end_s" in row else "end"
    if start_key not in row or end_key not in row:
        raise RuntimeError(f"{label} must carry authored start_s/end_s timing")
    start = row.get(start_key)
    end = row.get(end_key)
    if isinstance(start, bool) or not isinstance(start, (int, float)):
        raise RuntimeError(f"{label}.{start_key} must be an authored JSON number")
    if isinstance(end, bool) or not isinstance(end, (int, float)):
        raise RuntimeError(f"{label}.{end_key} must be an authored JSON number")
    start_s = float(start)
    end_s = float(end)
    if start_s < 0 or end_s <= start_s:
        raise RuntimeError(f"{label} has invalid authored timing {start_s:g}-{end_s:g}s")
    return start_s, end_s


def _clock_windows(direction: str) -> tuple[tuple[float, float], ...]:
    windows: list[tuple[float, float]] = []
    for raw in str(direction or "").splitlines():
        match = _TIMESTAMPED_CLOCK.match(raw.strip())
        if match is None:
            continue
        if match.group("start") is not None:
            start, end = float(match.group("start")), float(match.group("end"))
        else:
            start = int(match.group("start_mm")) * 60 + int(match.group("start_ss"))
            end = int(match.group("end_mm")) * 60 + int(match.group("end_ss"))
        if end > start >= 0:
            windows.append((float(start), float(end)))
    return tuple(windows)


def _collect_intervals(
    rows: Any,
    label: str,
    *,
    require_list: bool = False,
) -> tuple[tuple[float, float], ...]:
    if rows is None:
        return ()
    if not isinstance(rows, list):
        if require_list:
            raise RuntimeError(f"{label} must be the authored JSON list from Story Atom")
        return ()
    out: list[tuple[float, float]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise RuntimeError(f"{label}[{index}] is not an authored object")
        out.append(_interval(row, f"{label}[{index}]"))
    return tuple(out)


def authored_transport_boundaries(
    package: Mapping[str, Any],
    *,
    segment: str,
) -> tuple[tuple[tuple[float, float], ...], tuple[tuple[float, float], ...], tuple[tuple[float, float], ...]]:
    """Return (dialogue, motion, other) authored intervals for one logical segment."""
    if segment == "primary":
        acting = package.get("acting") if isinstance(package.get("acting"), Mapping) else {}
        motion = package.get("motion") if isinstance(package.get("motion"), Mapping) else {}
        dialogue = _collect_intervals(acting.get("dialogue"), "acting.dialogue")
        motion_rows = _collect_intervals(motion.get("timeline"), "motion.timeline")
        other = _clock_windows(str(motion.get("direction") or ""))
        return dialogue, motion_rows, other
    extension = package.get("extension")
    if not isinstance(extension, Mapping):
        raise RuntimeError("v2 extension must be the authored Story Atom object")
    dialogue = _collect_intervals(extension.get("dialogue"), "extension.dialogue", require_list=True)
    motion_rows = _collect_intervals(extension.get("timeline"), "extension.timeline")
    other = _clock_windows(str(extension.get("motion_direction") or ""))
    return dialogue, motion_rows, other


def _crosses(interval: tuple[float, float], seam: float) -> bool:
    start, end = interval
    return start < seam < end


def _pull_to_boundary(
    cursor: float,
    seam: float,
    total: float,
    intervals: Sequence[tuple[float, float]],
    *,
    min_window: float,
) -> float | None:
    crossing = [item for item in intervals if _crosses(item, seam)]
    if not crossing:
        return None
    candidate = min(start for start, _end in crossing)
    current_len = candidate - cursor
    remaining = total - candidate
    if current_len >= min_window and remaining >= min_window:
        return candidate
    return None


def plan_provider_windows(
    duration_s: float,
    *,
    dialogue: Sequence[tuple[float, float]] = (),
    motion: Sequence[tuple[float, float]] = (),
    other: Sequence[tuple[float, float]] = (),
    max_window: float | None = None,
    min_window: float = _MIN_CONTINUATION_S,
    label: str = "logical segment",
    allow_dialogue_overflow: bool = False,
) -> tuple[tuple[float, float], ...]:
    """Partition one Story Atom logical duration into provider-safe windows.

    Seam priority: authored dialogue boundary, authored motion boundary, other
    authored clocks, then the provider maximum. Invariants:

    - never split, duplicate, truncate, or reorder one spoken delivery
    - never reorder Motion
    - each continuation >= 2s
    - each provider window <= provider max
    - sum of logical windows == authored duration
    """
    capabilities = default_video_capabilities()
    cap = float(max_window if max_window is not None else capabilities.max_continuation_duration_s)
    total = float(duration_s)
    if total <= 0:
        return ()
    if total < min_window:
        raise RuntimeError(f"{label} {total:g}s is below the provider-safe {min_window:g}s minimum")
    for index, (start, end) in enumerate(dialogue):
        if end > total + 1e-9 and not allow_dialogue_overflow:
            raise RuntimeError(f"{label} dialogue[{index}] exceeds authored {total:g}s budget")
        if end - start > cap + 1e-9:
            raise RuntimeError(
                f"{label} dialogue[{index}] is longer than one provider continuation window"
            )
    for index, (_start, end) in enumerate(motion):
        if end > total + 1e-9:
            raise RuntimeError(f"{label} motion[{index}] exceeds authored {total:g}s budget")

    windows: list[tuple[float, float]] = []
    cursor = 0.0
    while total - cursor > cap + 1e-9:
        end = cursor + cap
        remainder = total - end
        if 0 < remainder < min_window:
            end -= min_window - remainder

        for intervals in (dialogue, motion, other):
            pulled = _pull_to_boundary(cursor, end, total, intervals, min_window=min_window)
            if pulled is not None:
                end = pulled
                break

        for start, stop in dialogue:
            if start < end < stop:
                raise RuntimeError(
                    f"cannot transport {label} window {cursor:g}-{end:g}s without splitting authored speech"
                )
        if end - cursor < min_window - 1e-9 or end - cursor > cap + 1e-9:
            raise RuntimeError(
                f"cannot transport {label} window {cursor:g}-{end:g}s without changing authored timing"
            )
        windows.append((cursor, end))
        cursor = end

    final = total - cursor
    if final > 1e-9:
        if final < min_window - 1e-9 or final > cap + 1e-9:
            raise RuntimeError(
                f"cannot transport final {label} window {cursor:g}-{total:g}s without changing authored timing"
            )
        windows.append((cursor, total))

    durations = tuple(end - start for start, end in windows)
    if abs(sum(durations) - total) > 1e-6:
        raise RuntimeError(f"provider window partition drifted from Story Atom authored {label} duration")
    return tuple(windows)


def provider_primary_duration_s(duration_s: int) -> tuple[int, int]:
    """Split one authored primary into a Grok generate plus overflow seconds.

    Timing-unaware fallback used by spend/billing. Runtime transport uses
    ``plan_provider_windows`` with Acting/Motion boundaries.
    """
    windows = plan_provider_windows(float(duration_s), label="v2 primary")
    if not windows:
        return 0, 0
    primary = windows[0][1] - windows[0][0]
    overflow = sum(end - start for start, end in windows[1:])
    return int(round(primary)), int(round(overflow))


def clip_seconds_for_spend_items(
    project_dir: Path | str,
    items: Sequence[str],
) -> dict[str, float]:
    """Map spend item tails (package id / clip id) to billed provider seconds."""
    wanted = {str(item).split(":", 1)[-1].strip() for item in items if str(item).strip()}
    if not wanted:
        return {}
    try:
        from pipeline.storyatom.packages.registry import PackageRegistry

        registry = PackageRegistry.load(project_dir)
    except Exception:
        return {}
    seconds: dict[str, float] = {}
    for identity, record in registry.records.items():
        if record.kind != "clip":
            continue
        clip_id = str(record.package.get("clip_id") or identity).strip()
        if identity not in wanted and clip_id not in wanted:
            continue
        billed = billed_clip_seconds(record.package)
        if billed <= 0:
            continue
        seconds[identity] = billed
        if clip_id:
            seconds[clip_id] = billed
    return seconds


__all__ = [
    "authored_clip_seconds",
    "authored_transport_boundaries",
    "billed_clip_seconds",
    "clip_seconds_for_spend_items",
    "plan_provider_windows",
    "provider_primary_duration_s",
    "provider_request_seconds",
]
