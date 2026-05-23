"""Single source of truth for per-frame readiness.

Both the pipeline (Phase 3 fast-path cache validator) and the web UI
(workspace gate / progress reporter) ask the same question: "is this
frame populated enough that downstream phases can succeed?" Historically
these two asked it differently and disagreed, which produced an infinite
loop — the cache would say "Phase 3 done" while the UI gate said "0/N
frames ready" and rolled the workspace back, then the next click
re-hit the cache, ad infinitum.

The canonical answer lives here. The fields below are what the manifest
parser writes onto `FrameNode` AND that serialize to disk (no
`exclude=True` fields like `action_summary` /
`video_optimized_prompt_block` / `visual_flow_element` — those are
prompt-time computed scratch that does NOT survive a save/load cycle,
so gating on them guarantees the cache can never be accepted).

If you need to add a new "frame is ready" check, add it here and call
it from both sides. Do not introduce a parallel predicate.
"""

from __future__ import annotations

from typing import Any, Iterable


CANONICAL_FRAME_FIELDS: tuple[tuple[str, ...], ...] = (
    ("shot_description", "shotDescription"),
    ("background_visual_description", "backgroundVisualDescription"),
    ("lighting",),
    ("emotion",),
)


def _coerce_str(value: Any) -> str:
    return str(value or "").strip()


def _field_value(frame: Any, names: tuple[str, ...]) -> str:
    if isinstance(frame, dict):
        for name in names:
            if name in frame:
                value = _coerce_str(frame[name])
                if value:
                    return value
        return ""
    for name in names:
        if hasattr(frame, name):
            value = _coerce_str(getattr(frame, name))
            if value:
                return value
    return ""


def frame_is_ready(frame: Any) -> bool:
    """True when every canonical field is set on `frame`.

    Accepts both `FrameNode` instances and plain dicts (loaded JSON).
    """
    for names in CANONICAL_FRAME_FIELDS:
        if not _field_value(frame, names):
            return False
    return True


def frame_missing_fields(frame: Any) -> list[str]:
    """Snake-case names of canonical fields that are unset on `frame`."""
    return [names[0] for names in CANONICAL_FRAME_FIELDS if not _field_value(frame, names)]


def graph_frame_readiness(frames: Iterable[Any]) -> tuple[int, int]:
    """Return (ready_count, total_count) across an iterable of frames."""
    total = 0
    ready = 0
    for frame in frames:
        total += 1
        if frame_is_ready(frame):
            ready += 1
    return ready, total


__all__ = [
    "CANONICAL_FRAME_FIELDS",
    "frame_is_ready",
    "frame_missing_fields",
    "graph_frame_readiness",
]
