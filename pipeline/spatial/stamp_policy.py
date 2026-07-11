"""G-M5 — Stamp geometry is source of truth over prior-frame continuity.

When an act_frame / MapCog stamp is present, ``camera_facing`` and cast screen
placement from the stamp must not be overwritten by prior composed-frame
continuity cues. Prior frames remain optional texture only
(``MORPHEUSWIRE_PRIOR_FRAME_REF``).
"""

from __future__ import annotations

import os
from typing import Any, Mapping, MutableMapping, Optional


STAMP_LOCKED_PROMPT_KEYS = (
    "camera_facing",
    "cameraFacing",
    "screen_position",
    "screenPosition",
    "cast_screen",
    "castScreen",
    "world_pos",
    "worldPos",
)


def prior_frame_ref_enabled() -> bool:
    # Default OFF — opt in via MORPHEUSWIRE_PRIOR_FRAME_REF=1 (experimental).
    raw = (os.getenv("MORPHEUSWIRE_PRIOR_FRAME_REF") or "0").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def stamp_geometry_present(
    stamp: Mapping[str, Any] | None = None,
    *,
    act_frame: Mapping[str, Any] | None = None,
) -> bool:
    """True when spatial stamp carries authoritative facing / placement."""
    data = dict(stamp or {})
    if not data and act_frame:
        data = dict(act_frame)
        # nested stamp
        nested = act_frame.get("stamp") if isinstance(act_frame.get("stamp"), Mapping) else None
        if nested:
            data = {**data, **dict(nested)}
    facing = str(
        data.get("camera_facing")
        or data.get("cameraFacing")
        or (data.get("camera") or {}).get("facing")
        or ""
    ).strip()
    cast = data.get("cast") or data.get("cast_placement") or data.get("castPlacement")
    props = data.get("prop_placement") or data.get("propPlacement")
    if facing:
        return True
    if isinstance(cast, (list, dict)) and cast:
        return True
    if isinstance(props, (list, dict)) and props:
        return True
    camera = data.get("camera")
    if isinstance(camera, Mapping) and any(
        camera.get(key)
        for key in (
            "eye",
            "eye_m",
            "resolved_eye",
            "eye_uu",
            "look_at",
            "look_at_m",
            "fov",
            "fov_deg",
        )
    ):
        return True
    artifacts = data.get("artifacts")
    if (
        data.get("location_construct_hash")
        and data.get("intent_hash")
        and data.get("solve_hash")
        and isinstance(artifacts, Mapping)
        and bool(artifacts)
    ):
        return True
    return False


def lock_prompt_geometry_from_stamp(
    prompt_data: MutableMapping[str, Any],
    stamp: Mapping[str, Any] | None = None,
    *,
    act_frame: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Apply stamp fields onto prompt_data and mark geometry as locked.

    Returns a summary for tests / logs.
    """
    updated = prompt_data
    has_stamp = stamp_geometry_present(stamp, act_frame=act_frame)
    summary: dict[str, Any] = {
        "stampPresent": has_stamp,
        "priorFrameAllowedAsTexture": prior_frame_ref_enabled(),
        "geometryLocked": has_stamp,
        "lockedKeys": [],
    }
    if not has_stamp:
        updated["geometry_source"] = str(updated.get("geometry_source") or "prompt_or_llm")
        updated["stamp_geometry_locked"] = False
        return summary

    data = dict(stamp or {})
    if act_frame and isinstance(act_frame, Mapping):
        nested = act_frame.get("stamp") if isinstance(act_frame.get("stamp"), Mapping) else None
        if nested:
            data = {**dict(act_frame), **dict(nested), **data}
        else:
            data = {**dict(act_frame), **data}

    camera_data = data.get("camera") if isinstance(data.get("camera"), Mapping) else {}
    facing = str(
        data.get("camera_facing")
        or data.get("cameraFacing")
        or camera_data.get("facing")
        or ""
    ).strip()
    if facing:
        updated["camera_facing"] = facing
        updated["cameraFacing"] = facing
        summary["lockedKeys"].append("camera_facing")

    camera = data.get("camera")
    if isinstance(camera, Mapping) and camera:
        updated["camera"] = dict(camera)
        summary["lockedKeys"].append("camera")

    cast = data.get("cast") or data.get("cast_placement")
    if cast:
        updated["stamp_cast"] = cast
        summary["lockedKeys"].append("stamp_cast")

    # Explicit locks for continuity layer
    updated["stamp_geometry_locked"] = True
    updated["geometry_source"] = "spatial:native3d_act_frame"
    # Prior frame may still attach as texture but must not claim blocking authority
    updated["prior_frame_blocks_geometry"] = False
    updated["prior_frame_texture_only"] = True
    return summary


def prior_frame_may_override_geometry(prompt_data: Mapping[str, Any] | None) -> bool:
    """False when stamp lock is active (G-M5 confirm)."""
    data = prompt_data or {}
    if data.get("stamp_geometry_locked") is True:
        return False
    if str(data.get("geometry_source") or "").startswith("spatial:"):
        return False
    return True


def continuity_framing_line(*, match_cut: bool, geometry_locked: bool) -> str:
    """Framing instruction for CONTINUITY LADDER under stamp policy."""
    if match_cut and not geometry_locked:
        return (
            "This is a deliberate MATCH CUT: reproduce the prior frame's camera "
            "framing and composition; the frame packet's stated action/expression "
            "changes are the only deltas."
        )
    if geometry_locked:
        return (
            "Spatial stamp is source of truth for camera_facing and cast screen/"
            "world placement. Prior frame image (if attached) is texture-only — "
            "do NOT copy framing, facing, or screen positions from the prior frame."
        )
    return (
        "Do NOT copy camera framing, subject screen positions, or blocking from "
        "the prior frame(s); the directional blocking guide and the current frame "
        "packet are authoritative for positioning."
    )


def apply_stamp_policy_to_continuity_prompt(
    prompt_data: MutableMapping[str, Any],
    *,
    stamp: Mapping[str, Any] | None = None,
    act_frame: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Lock geometry then annotate continuity text if present."""
    summary = lock_prompt_geometry_from_stamp(
        prompt_data, stamp, act_frame=act_frame
    )
    locked = bool(summary.get("geometryLocked"))
    # Append a hard policy line when prompt text exists
    text_key = None
    for key in ("prompt", "prompt_text", "image_prompt"):
        if key in prompt_data and isinstance(prompt_data.get(key), str):
            text_key = key
            break
    if text_key and locked:
        extra = (
            "\n\nSPATIAL STAMP LOCK (G-M5): camera_facing and cast screen/world "
            "placement are fixed by act_frame stamp. Prior-frame references are "
            "optional texture only and must not alter geometry."
        )
        if "SPATIAL STAMP LOCK" not in prompt_data[text_key]:
            prompt_data[text_key] = str(prompt_data[text_key]) + extra
    return summary


__all__ = [
    "STAMP_LOCKED_PROMPT_KEYS",
    "apply_stamp_policy_to_continuity_prompt",
    "continuity_framing_line",
    "lock_prompt_geometry_from_stamp",
    "prior_frame_may_override_geometry",
    "prior_frame_ref_enabled",
    "stamp_geometry_present",
]
