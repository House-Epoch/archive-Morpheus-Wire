"""Morpheus clip plan: provider windows and billed seconds.

Story Atom emits logical clips with duration, owned frames, and prompts. It
does not know Grok's 10s request ceiling, continuation stitching, or the rate
card. Morpheus reads those authored seconds and turns them into the provider
calls it will actually make, then prices those seconds.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pipeline.storyatom.packages.video_capabilities import default_video_capabilities

# Grok continuation is useless below 2s; shrink the first request instead.
_MIN_CONTINUATION_S = 2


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


def provider_primary_duration_s(duration_s: int) -> tuple[int, int]:
    """Split one authored primary into a Grok generate plus overflow seconds.

    Story Atom may author 2..15s primaries. The live xAI route accepts 1..10s
    per request. The extra seconds stay on the same logical clip as a
    continuation; Morpheus does not re-author or reject the duration.
    """
    capabilities = default_video_capabilities()
    max_primary = int(capabilities.max_primary_duration_s)
    if duration_s <= max_primary:
        return duration_s, 0
    overflow = duration_s - max_primary
    if overflow < _MIN_CONTINUATION_S:
        primary = duration_s - _MIN_CONTINUATION_S
        if primary < _MIN_CONTINUATION_S:
            raise RuntimeError(
                f"v2 primary {duration_s}s cannot be partitioned into provider-safe windows"
            )
        return primary, _MIN_CONTINUATION_S
    if overflow > int(capabilities.max_continuation_duration_s):
        raise RuntimeError(
            f"v2 primary overflow {overflow}s exceeds one provider continuation window"
        )
    return max_primary, overflow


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
    "billed_clip_seconds",
    "clip_seconds_for_spend_items",
    "provider_primary_duration_s",
]
