"""Frame continuity ladder helpers for Phase 5 frame generation."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any


REUSABLE_FRAME_IMAGE_STATUSES = {
    "image_composed",
    "generated",
    "complete",
    "video_complete",
}

FRAME_CONTINUITY_LOOKBACK = 4


def frame_primary_location_id(graph: Any, frame_id: str) -> str:
    frame = graph.frames.get(frame_id)
    if frame is None:
        return ""
    location_id = str(getattr(frame, "location_id", "") or "").strip()
    if location_id:
        return location_id
    beat_id = str(getattr(frame, "beat_id", "") or "").strip()
    beat = graph.beats.get(beat_id) if beat_id else None
    return str(getattr(beat, "location_id", "") or "").strip() if beat is not None else ""


def frame_visible_cast_ids(graph: Any, frame_id: str) -> set[str]:
    visible: set[str] = set()
    frame = graph.frames.get(frame_id)
    if frame is not None:
        for state in getattr(frame, "cast_visible", []) or []:
            cast_id = str(getattr(state, "cast_id", "") or "").strip()
            if cast_id:
                visible.add(cast_id)
        for cast_id in getattr(frame, "cast_ids", []) or []:
            cast_id = str(cast_id or "").strip()
            if cast_id:
                visible.add(cast_id)
    if not visible and frame is not None:
        beat_id = str(getattr(frame, "beat_id", "") or "").strip()
        beat = graph.beats.get(beat_id) if beat_id else None
        for cast_id in getattr(beat, "cast_present", []) or []:
            cast_id = str(cast_id or "").strip()
            if cast_id:
                visible.add(cast_id)
    return visible


def field_text(obj: Any, field: str) -> str:
    return str(getattr(obj, field, "") or "").strip()


def prior_frame_ladder_references(
    graph: Any,
    frame_id: str,
    *,
    project_dir: Path,
    lookback: int = FRAME_CONTINUITY_LOOKBACK,
    frame_image_path_fn: Callable[[str], str] | None = None,
) -> list[tuple[str, str]]:
    """Return up to four immediately prior composed frame refs.

    Phase 5 uses this as the single continuity route. The returned order is
    most-recent first: previous frame, two-back, three-back, four-back. The
    current frame's cast-visible state and state-level entity references remain
    authoritative; these prior frames are visual continuity locks.
    """
    order = list(getattr(graph, "frame_order", []) or [])
    try:
        current_idx = order.index(frame_id)
    except ValueError:
        return []
    if frame_image_path_fn is None:
        from media.paths import frame_image_path as _frame_image_path

        frame_image_path_fn = _frame_image_path
    refs: list[tuple[str, str]] = []
    for candidate_id in reversed(order[max(0, current_idx - max(0, lookback)):current_idx]):
        candidate = getattr(graph, "frames", {}).get(candidate_id)
        candidate_rel = str(getattr(candidate, "composed_image_path", "") or "").strip()
        if not candidate_rel:
            candidate_rel = frame_image_path_fn(candidate_id)
        candidate_rel = Path(candidate_rel).as_posix().lstrip("./")
        candidate_path = project_dir / candidate_rel
        if candidate_path.exists() and candidate_path.stat().st_size > 1000:
            refs.append((candidate_id, candidate_rel))
        if len(refs) >= FRAME_CONTINUITY_LOOKBACK:
            break
    return refs


def apply_frame_continuity_ladder(
    prompt_data: dict,
    *,
    prior_frames: list[tuple[str, str]],
) -> dict:
    updated = dict(prompt_data)
    refs: list[str] = []
    seen: set[str] = set()

    def add_ref(rel: str) -> None:
        normalized = str(rel or "").strip()
        if normalized and normalized not in seen:
            refs.append(normalized)
            seen.add(normalized)

    for _frame_id, previous_rel in prior_frames[:FRAME_CONTINUITY_LOOKBACK]:
        add_ref(previous_rel)
    for rel in list(updated.get("reference_images") or []):
        add_ref(str(rel))

    updated["reference_images"] = refs
    updated["continuity_ladder_references"] = [
        {"frame_id": previous_frame_id, "path": previous_rel}
        for previous_frame_id, previous_rel in prior_frames[:FRAME_CONTINUITY_LOOKBACK]
    ]
    frame_list = ", ".join(previous_frame_id for previous_frame_id, _rel in prior_frames[:FRAME_CONTINUITY_LOOKBACK])
    ladder_lines = [
        "",
        "CONTINUITY LADDER:",
        f"Use the first image inputs from prior frames {frame_list} as temporal continuity locks, ordered most recent to older.",
        "Preserve established architecture, lighting direction, background geography, character identities, wardrobe continuity, positions, scale, and relative blocking unless this current frame explicitly changes them.",
        "The current frame's cast_visible state, active state ids, location/sub-location, prop state ids, shot description, and state-level reference images remain authoritative.",
        "Change only the action, expression, camera move, or framing required by the current frame packet.",
    ]
    updated["prompt"] = str(updated.get("prompt") or "").rstrip() + "\n".join(ladder_lines)
    return updated


def existing_frame_image_reuse_reason(
    graph: Any,
    frame_id: str,
    out_rel: str,
    out_path: Path,
) -> str | None:
    """Return the reason an existing frame image should be reused, or None."""
    if not out_path.exists() or out_path.stat().st_size <= 1000:
        return None

    frame = getattr(graph, "frames", {}).get(frame_id)
    if frame is None:
        return "missing frame node"

    if bool(getattr(frame, "remake", False)):
        return None

    composed_image_path = str(getattr(frame, "composed_image_path", "") or "").strip()
    if composed_image_path != out_rel:
        return None

    status = str(getattr(frame, "status", "") or "").strip().lower()
    if status not in REUSABLE_FRAME_IMAGE_STATUSES:
        return None

    return f"status={status}, graph path matches"


__all__ = [
    "REUSABLE_FRAME_IMAGE_STATUSES",
    "FRAME_CONTINUITY_LOOKBACK",
    "apply_frame_continuity_ladder",
    "existing_frame_image_reuse_reason",
    "field_text",
    "frame_primary_location_id",
    "frame_visible_cast_ids",
    "prior_frame_ladder_references",
]
