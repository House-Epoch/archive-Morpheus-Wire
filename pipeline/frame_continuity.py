"""Frame continuity ladder helpers for Phase 5 frame generation."""

from __future__ import annotations

from pathlib import Path
from typing import Any


REUSABLE_FRAME_IMAGE_STATUSES = {
    "image_composed",
    "generated",
    "complete",
    "video_complete",
}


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


def frame_ladder_score(graph: Any, frame_id: str, candidate_id: str, distance: int, *, lookback: int) -> int:
    frame = graph.frames.get(frame_id)
    candidate = graph.frames.get(candidate_id)
    if frame is None or candidate is None:
        return -10_000
    score = 0
    if field_text(frame, "previous_frame_id") == candidate_id:
        score += 120
    if bool(getattr(frame, "continuity_chain", False)) and distance == 1:
        score += 80
    if field_text(frame, "beat_id") and field_text(frame, "beat_id") == field_text(candidate, "beat_id"):
        score += 50
    current_cast = frame_visible_cast_ids(graph, frame_id)
    candidate_cast = frame_visible_cast_ids(graph, candidate_id)
    if current_cast and candidate_cast:
        overlap = current_cast.intersection(candidate_cast)
        score += len(overlap) * 18
        if current_cast == candidate_cast:
            score += 14
    if field_text(frame, "time_of_day") and field_text(frame, "time_of_day") == field_text(candidate, "time_of_day"):
        score += 8

    frame_comp = getattr(frame, "composition", None)
    candidate_comp = getattr(candidate, "composition", None)
    for field, weight in (("shot", 8), ("angle", 5), ("focus", 5), ("movement", 3)):
        if field_text(frame_comp, field) and field_text(frame_comp, field) == field_text(candidate_comp, field):
            score += weight

    frame_bg = getattr(frame, "background", None)
    candidate_bg = getattr(candidate, "background", None)
    if field_text(frame_bg, "camera_facing") and field_text(frame_bg, "camera_facing") == field_text(
        candidate_bg, "camera_facing"
    ):
        score += 10

    score -= min(distance, lookback) * 2
    return score


def select_frame_ladder_reference(
    graph: Any,
    frame_id: str,
    available_refs: dict[str, str],
    *,
    project_dir: Path,
    lookback: int,
) -> tuple[str, str] | None:
    location_id = frame_primary_location_id(graph, frame_id)
    if not location_id or not available_refs:
        return None
    order = list(getattr(graph, "frame_order", []) or [])
    try:
        current_idx = order.index(frame_id)
    except ValueError:
        return None
    candidates: list[tuple[int, int, str, str]] = []
    for distance, candidate_id in enumerate(reversed(order[:current_idx]), start=1):
        if distance > lookback:
            break
        candidate_rel = available_refs.get(candidate_id)
        if not candidate_rel:
            continue
        if frame_primary_location_id(graph, candidate_id) != location_id:
            continue
        candidate_path = project_dir / candidate_rel
        if not candidate_path.exists() or candidate_path.stat().st_size <= 1000:
            continue
        score = frame_ladder_score(graph, frame_id, candidate_id, distance, lookback=lookback)
        candidates.append((score, -distance, candidate_id, candidate_rel))
    if not candidates:
        return None
    _score, _neg_distance, selected_id, selected_rel = max(candidates)
    return selected_id, selected_rel


def apply_frame_continuity_ladder(
    prompt_data: dict,
    *,
    previous_frame_id: str,
    previous_rel: str,
) -> dict:
    updated = dict(prompt_data)
    refs: list[str] = []
    seen: set[str] = set()

    def add_ref(rel: str) -> None:
        normalized = str(rel or "").strip()
        if normalized and normalized not in seen:
            refs.append(normalized)
            seen.add(normalized)

    add_ref(previous_rel)
    for rel in list(updated.get("reference_images") or []):
        add_ref(str(rel))

    updated["reference_images"] = refs
    updated["continuity_ladder_reference"] = {
        "frame_id": previous_frame_id,
        "path": previous_rel,
    }
    ladder_lines = [
        "",
        "CONTINUITY LADDER:",
        f"Use the primary image input from {previous_frame_id} as the closest same-location continuity lock.",
        "Preserve the established architecture, lighting direction, background geography, character identities, wardrobe, seating or standing positions, scale, and relative blocking unless this frame explicitly changes them.",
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
    "apply_frame_continuity_ladder",
    "existing_frame_image_reuse_reason",
    "field_text",
    "frame_ladder_score",
    "frame_primary_location_id",
    "frame_visible_cast_ids",
    "select_frame_ladder_reference",
]
