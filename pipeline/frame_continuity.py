"""Frame continuity ladder helpers for Phase 5 frame generation."""

from __future__ import annotations

import os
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


def _frame_scene_id(graph: Any, frame_id: str) -> str:
    frame = getattr(graph, "frames", {}).get(frame_id)
    if frame is None:
        return ""
    return str(getattr(frame, "scene_id", "") or getattr(frame, "beat_id", "") or "").strip()


def prior_frame_ladder_references(
    graph: Any,
    frame_id: str,
    *,
    project_dir: Path,
    lookback: int = FRAME_CONTINUITY_LOOKBACK,
    frame_image_path_fn: Callable[[str], str] | None = None,
    same_scene_only: bool = False,
) -> list[tuple[str, str]]:
    """Return up to ``lookback`` immediately prior composed frame refs.

    Phase 5 uses this as the continuity route. The returned order is most-recent
    first: previous frame, two-back, three-back, four-back. The current frame's
    cast-visible state and state-level entity references remain authoritative;
    these prior frames are visual continuity locks.

    ``same_scene_only`` stops the walk at a scene boundary so a scene's opening
    frame never anchors to the PREVIOUS scene's look — a new scene legitimately
    changes location, time-of-day, and camera, so the continuity lock applies
    only within a continuous run of shots in the same scene.
    """
    order = list(getattr(graph, "frame_order", []) or [])
    try:
        current_idx = order.index(frame_id)
    except ValueError:
        return []
    if frame_image_path_fn is None:
        from media.paths import frame_image_path as _frame_image_path

        frame_image_path_fn = _frame_image_path
    current_scene = _frame_scene_id(graph, frame_id) if same_scene_only else ""
    refs: list[tuple[str, str]] = []
    for candidate_id in reversed(order[max(0, current_idx - max(0, lookback)):current_idx]):
        if same_scene_only and _frame_scene_id(graph, candidate_id) != current_scene:
            break  # crossed a scene boundary — stop the continuity walk
        candidate = getattr(graph, "frames", {}).get(candidate_id)
        candidate_rel = str(getattr(candidate, "composed_image_path", "") or "").strip()
        if not candidate_rel:
            candidate_rel = frame_image_path_fn(candidate_id)
        candidate_rel = Path(candidate_rel).as_posix().lstrip("./")
        candidate_path = project_dir / candidate_rel
        if candidate_path.exists() and candidate_path.stat().st_size > 1000:
            refs.append((candidate_id, candidate_rel))
        if len(refs) >= max(1, lookback):
            break
    return refs


def same_view_prior_reference(
    graph: Any,
    frame_id: str,
    *,
    project_dir: Path,
    frame_image_path_fn: Callable[[str], str] | None = None,
) -> tuple[str, str] | None:
    """The nearest PRIOR composed frame sharing this frame's exact VIEW —
    same scene, same (sub)location, same solved camera_facing.

    Frames of the same directional view are the ones whose BACKGROUNDS must
    be identical; anchoring each to the last composed shot of its own view
    pins the background without constraining any other view's composition.
    Returns ``(frame_id, rel_path)`` or ``None`` (first shot of a view
    establishes it from the location reference alone).
    """
    order = list(getattr(graph, "frame_order", []) or [])
    try:
        current_idx = order.index(frame_id)
    except ValueError:
        return None
    frame = getattr(graph, "frames", {}).get(frame_id)
    if frame is None:
        return None
    scene = _frame_scene_id(graph, frame_id)
    loc = str(getattr(frame, "location_id", "") or "").strip()
    facing = str(getattr(frame, "camera_facing", "") or "").strip().lower()
    if not facing:
        return None
    if frame_image_path_fn is None:
        from media.paths import frame_image_path as _frame_image_path

        frame_image_path_fn = _frame_image_path
    for idx in range(current_idx - 1, -1, -1):
        cand_id = order[idx]
        if _frame_scene_id(graph, cand_id) != scene:
            break  # scene boundary: views do not anchor across scenes
        cand = getattr(graph, "frames", {}).get(cand_id)
        if cand is None:
            continue
        if str(getattr(cand, "location_id", "") or "").strip() != loc:
            continue
        if str(getattr(cand, "camera_facing", "") or "").strip().lower() != facing:
            continue
        rel = str(getattr(cand, "composed_image_path", "") or "").strip() or frame_image_path_fn(cand_id)
        rel = Path(rel).as_posix().lstrip("./")
        path = project_dir / rel
        if path.exists() and path.stat().st_size > 1000:
            return (cand_id, rel)
    return None


def location_reference_path(reference_images: list[str]) -> str:
    """Return the location-bucket reference path from a frame's ref list."""
    from media.paths import reference_category_for_path

    for rel in reference_images or []:
        normalized = str(rel or "").strip()
        if normalized and reference_category_for_path(normalized) == "location":
            return Path(normalized).as_posix().removeprefix("./")
    return ""


def apply_frame_continuity_ladder(
    prompt_data: dict,
    *,
    prior_frames: list[tuple[str, str]],
    append: bool = False,
    location_changed: bool = False,
    camera_text: str = "",
    change_lines: list[str] | None = None,
    keep_lines: list[str] | None = None,
    view_anchor: tuple[str, str] | None = None,
    match_cut: bool = False,
) -> dict:
    """Add prior generated frame(s) to ``reference_images`` as continuity locks.

    ``append=False`` (legacy): prior frames are PREPENDED as the primary image
    inputs. ``append=True``: prior frames are added LAST, after the canonical
    cast/location/directional references — so those stay authoritative and the
    prior frame acts as a soft temporal anchor (the recommended placement: it
    holds background/time-of-day/window continuity from the previous shot
    without dominating identity/location).
    """
    updated = dict(prompt_data)
    refs: list[str] = []
    seen: set[str] = set()

    def add_ref(rel: str) -> None:
        normalized = str(rel or "").strip()
        if normalized and normalized not in seen:
            refs.append(normalized)
            seen.add(normalized)

    # SHOT-VARIETY guard: the prior composed frame is the second-strongest
    # conditioning signal nano-banana-2 sees — the test_37 audit showed stuck
    # consecutive pairs carried it even appended LAST. It now ships LAST again
    # (a soft temporal anchor for background/lighting/time-of-day), mitigated
    # by the anti-copy CONTINUITY LADDER line and the mechanical camera EDIT
    # suffix below. Set MORPHEUSWIRE_PRIOR_FRAME_REF=0 to detach it and re-run
    # the NCC stuck-pair audit for comparison.
    include_prior_image = str(
        os.getenv("MORPHEUSWIRE_PRIOR_FRAME_REF", "1") or "1"
    ).strip().lower() not in {"0", "false", "no", "off"}

    prior = prior_frames[:FRAME_CONTINUITY_LOOKBACK]
    for rel in list(updated.get("reference_images") or []):
        add_ref(str(rel))
    if append and include_prior_image:
        # Appended LAST: media/paths.py buckets frames/* paths as "previous"
        # and build_reference_pack packs that bucket after location/cast/prop,
        # center-stamping the disposable pack copy "(prior frame)" so the
        # model can tell the temporal anchor apart from canonical references.
        for _frame_id, previous_rel in prior:
            add_ref(previous_rel)

    updated["reference_images"] = refs
    updated["continuity_ladder_references"] = [
        {"frame_id": previous_frame_id, "path": previous_rel}
        for previous_frame_id, previous_rel in prior
    ]
    frame_list = ", ".join(previous_frame_id for previous_frame_id, _rel in prior)
    if append:
        # Appended anchor: the prior frame holds world/lighting continuity
        # only. Positioning is owned by the directional blocking guide and
        # the frame packet — telling the model to preserve positions from
        # the prior frame is what locked blocking shot-to-shot.
        if include_prior_image and prior:
            anchor_line = (
                f"The last image input(s) are the prior frame(s) {frame_list}, "
                'each center-stamped "(prior frame)": temporal continuity '
                "locks — match their background architecture, lighting "
                "direction, time of day, and window/exterior views. They are "
                "NOT the shot to reproduce, and the stamp text must never "
                "appear in the output."
            )
        else:
            anchor_line = (
                f"This shot continues directly from frame(s) {frame_list} (no prior "
                "image is attached — the LOCATION reference and the lines below are "
                "the continuity contract)."
            )
        # G-M5: when stamp_geometry_locked, prior frame is texture-only and
        # must never override camera_facing / screen placement from the stamp.
        geometry_locked = bool(
            updated.get("stamp_geometry_locked")
            or str(updated.get("geometry_source") or "").startswith("spatial:")
        )
        try:
            from pipeline.spatial.stamp_policy import continuity_framing_line

            framing_line = continuity_framing_line(
                match_cut=match_cut, geometry_locked=geometry_locked
            )
        except Exception:  # noqa: BLE001 — continuity must not fail import
            framing_line = (
                "This is a deliberate MATCH CUT: reproduce the prior frame's camera "
                "framing and composition; the frame packet's stated action/expression "
                "changes are the only deltas."
                if match_cut
                else
                "Do NOT copy camera framing, subject screen positions, or blocking from the prior frame(s); the directional blocking guide and the current frame packet are authoritative for positioning."
            )
        ladder_lines = [
            "",
            "CONTINUITY LADDER:",
            anchor_line,
            "Preserve established architecture, lighting direction, background geography, time of day, window/exterior views, character identities, and wardrobe continuity unless this current frame explicitly changes them.",
            framing_line,
            "The current frame's cast_visible state, active state ids, location/sub-location, prop state ids, shot description, and state-level reference images remain authoritative.",
            "Change only the action, expression, camera move, or framing required by the current frame packet.",
        ]
        # Mechanical EDIT suffix: trailing imperative edit lines read like
        # edit-mode instructions to the generator and outrank the prior-frame
        # anchor. The camera line always ships (suffix-strength shot
        # difference); the background line ships only when this frame's
        # location reference image differs from the prior frame's, which is
        # exactly the case where the model otherwise keeps the old set.
        camera_line = "- change camera angle and shot size to a clearly different setup than the previous frame"
        # Collapse internal whitespace/newlines so a multi-line shot
        # description cannot fracture the EDIT block into stray lines.
        clean_camera = " ".join(str(camera_text or "").split()).lstrip("- ").strip()
        if match_cut:
            camera_line = (
                "- hold the previous frame's camera setup exactly (deliberate "
                "match cut); apply only the subject/action changes below"
            )
        elif clean_camera:
            camera_line = f"- change camera angle to: {clean_camera}"
        edit_lines = ["", "EDIT (apply to this frame):", camera_line]
        # Adaptive director lines: grounded in the ACTUAL prior composed image
        # (pipeline/frame_director.py). When present they spell out exactly
        # what visible elements to change; the mechanical lines stay as the
        # frame around them.
        for raw_change in change_lines or []:
            change = " ".join(str(raw_change or "").split()).strip()
            if change:
                edit_lines.append(change if change.startswith("-") else f"- {change}")
        if location_changed:
            edit_lines.append(
                "- change background to match the new LOCATION reference image exactly; "
                "the previous frame's background is obsolete for this shot — do not keep it"
            )
        kept = [" ".join(str(k or "").split()).strip() for k in keep_lines or []]
        kept = [k for k in kept if k]
        if kept:
            edit_lines.append("KEEP: " + "; ".join(kept))
        ladder_lines.extend(edit_lines)
    else:
        ladder_lines = [
            "",
            "CONTINUITY LADDER:",
            f"This shot continues directly from frame(s) {frame_list} (no prior image is attached).",
            "Preserve established architecture, lighting direction, background geography, time of day, window/exterior views, character identities, wardrobe continuity, positions, scale, and relative blocking unless this current frame explicitly changes them.",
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
