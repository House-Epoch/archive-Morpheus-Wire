"""Assemble single-frame generation prompts from Story Atom frame detail.

Product contract (Morpheuswire.io.md stage 4 / frame_handler, spatial-off):
one cinematic still per SA event frame — never a multi-panel location grid
and never the spatial six-camera ensemble.

Lead shape:
  [hidden instruction] {media_style prefix} {frame slice}
"""

from __future__ import annotations

from typing import Any

from pipeline.frame_prompt_preset import frame_still_hidden_instruction


def assemble_storyatom_frame_slice(
    frame: Any,
    *,
    location_name: str = "",
    location_description: str = "",
    cast_names: dict[str, str] | None = None,
    prop_names: dict[str, str] | None = None,
) -> str:
    """Authored frame-slice body for the provider prompt.

    The provider text is deliberately limited to authored shot direction. Cast,
    prop, and location-node data are reference-image or packet-sheet inputs;
    serializing them here causes canonical appearance/location prose to leak
    into the Replicate prompt.
    """
    shot = str(getattr(frame, "image_prompt", "") or "").strip()
    lines: list[str] = []

    if shot:
        lines.append(f"Shot: {shot}")

    cam = getattr(frame, "authored_camera", None)
    if cam is not None:
        angle = str(getattr(cam, "angle", "") or "").strip()
        focus = str(getattr(cam, "focus", "") or "").strip()
        focal = str(getattr(cam, "focal_length", "") or "").strip()
        cam_bits = [bit for bit in (angle, focus, focal) if bit]
        if cam_bits:
            lines.append("Camera: " + "; ".join(cam_bits))

    tod = str(getattr(frame, "time_of_day_note", "") or "").strip()
    if tod:
        lines.append(f"Time of day: {tod}")

    # Living-environment prose inherited from the parent beat (NPCs, traffic,
    # birds, ambient world life). Same slot as Story Atom frame.atmosphere.
    atmosphere = str(getattr(frame, "atmosphere", "") or "").strip()
    if atmosphere:
        lines.append(f"Atmosphere: {atmosphere}")

    return "\n".join(lines).strip()


def assemble_storyatom_shot_prompt(
    frame: Any,
    *,
    media_style_prefix: str = "",
    location_name: str = "",
    location_description: str = "",
    cast_names: dict[str, str] | None = None,
    prop_names: dict[str, str] | None = None,
) -> str:
    """Full text prompt for one SA-authored frame image.

    Product shape: ``[hidden instruction]{media_style} {frame slice}``.
    """
    lines: list[str] = [frame_still_hidden_instruction()]
    style = str(media_style_prefix or "").strip()
    if style:
        lines.append(style)
    frame_slice = assemble_storyatom_frame_slice(
        frame,
        location_name=location_name,
        location_description=location_description,
        cast_names=cast_names,
        prop_names=prop_names,
    )
    if frame_slice:
        lines.append(frame_slice)
    return "\n".join(lines).strip()


def assemble_frame_packet_sheet(
    frame: Any,
    *,
    cast_names: dict[str, str] | None = None,
    prop_names: dict[str, str] | None = None,
) -> str:
    """Compact structured packet for prompt_sheet.png / prompt_sheet_nodes."""
    lines = [
        f"FRAME {getattr(frame, 'frame_id', '')}",
        f"event={getattr(frame, 'source_event_id', '') or getattr(frame, 'source_frame_id', '')}",
        f"beat={getattr(frame, 'beat_id', '')}",
        f"scene={getattr(frame, 'scene_id', '')}",
    ]
    shot = str(getattr(frame, "image_prompt", "") or "").strip()
    if shot:
        lines.append(f"SHOT: {shot}")
    cam = getattr(frame, "authored_camera", None)
    if cam is not None:
        for label, attr in (("ANGLE", "angle"), ("FOCUS", "focus"), ("FOCAL", "focal_length")):
            value = str(getattr(cam, attr, "") or "").strip()
            if value:
                lines.append(f"{label}: {value}")
    tod = str(getattr(frame, "time_of_day_note", "") or "").strip()
    if tod:
        lines.append(f"TOD: {tod}")
    atmosphere = str(getattr(frame, "atmosphere", "") or "").strip()
    if atmosphere:
        lines.append(f"ATMOSPHERE: {atmosphere}")
    for item in list(getattr(frame, "cast_blocking", None) or []):
        cast_id = str(getattr(item, "cast_id", "") or "")
        name = str((cast_names or {}).get(cast_id) or cast_id).strip()
        lines.append(
            "CAST {name} depth={depth} facing={facing} pose={pose} action={action}".format(
                name=name,
                depth=getattr(item, "ground_depth", "") or "",
                facing=getattr(item, "facing", "") or "",
                pose=getattr(item, "pose", "") or "",
                action=getattr(item, "action", "") or "",
            )
        )
    for item in list(getattr(frame, "prop_blocking", None) or []):
        prop_id = str(getattr(item, "prop_id", "") or "")
        name = str((prop_names or {}).get(prop_id) or prop_id).strip()
        lines.append(
            f"PROP {name} "
            f"note={getattr(item, 'note', '') or ''}"
        )
    return "\n".join(lines).strip()


__all__ = [
    "assemble_frame_packet_sheet",
    "assemble_storyatom_frame_slice",
    "assemble_storyatom_shot_prompt",
]
