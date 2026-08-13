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


def _interaction_text(value: Any) -> str:
    if not isinstance(value, dict):
        return str(value or "").strip()
    parts: list[str] = []
    cast = value.get("cast") or []
    if isinstance(cast, list) and cast:
        parts.append("with " + ", ".join(str(item) for item in cast if item))
    props = value.get("prop") or []
    if isinstance(props, list) and props:
        parts.append("using " + ", ".join(str(item) for item in props if item))
    env = str(value.get("environment") or "").strip()
    if env:
        parts.append(env)
    return "; ".join(parts)


def assemble_storyatom_frame_slice(
    frame: Any,
    *,
    location_name: str = "",
    location_description: str = "",
    cast_names: dict[str, str] | None = None,
    prop_names: dict[str, str] | None = None,
) -> str:
    """Authored frame-slice body (shot + camera + blocking) without the lead."""
    cast_names = cast_names or {}
    prop_names = prop_names or {}
    shot = str(getattr(frame, "image_prompt", "") or "").strip()
    lines: list[str] = []

    if shot:
        lines.append(f"Shot: {shot}")

    reuse_of = str(getattr(frame, "reuse_of_frame_id", "") or "").strip()
    reuse_difference = str(getattr(frame, "reuse_difference", "") or "").strip()
    reuse_same = int(getattr(frame, "reuse_same", 0) or 0)
    if reuse_of and reuse_same >= 75 and reuse_difference:
        lines.append(
            f"Sequential from {reuse_of} (last known moment, {reuse_same}% the same picture). "
            f"Keep that image. Change only: {reuse_difference}."
        )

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

    # Name only. The location plate (and loc_ description that built it)
    # already hold materials and look. A second prose pass fights the plate.
    if location_name:
        lines.append(f"Location: {location_name}")

    cast_blocking = list(getattr(frame, "cast_blocking", None) or [])
    if cast_blocking:
        lines.append("Cast blocking (cast_age_state):")
        for item in cast_blocking:
            cast_id = str(getattr(item, "cast_id", "") or "")
            name = cast_names.get(cast_id, cast_id)
            age = str(getattr(item, "age_id", "") or "").strip()
            state = str(getattr(item, "state_id", "") or "").strip()
            action = str(getattr(item, "action", "") or "").strip()
            depth = str(getattr(item, "ground_depth", "") or "").strip()
            facing = str(getattr(item, "facing", "") or "").strip()
            pose = str(getattr(item, "pose", "") or "").strip()
            interaction = _interaction_text(getattr(item, "interaction_with", None))
            pin = "/".join(part for part in (age, state) if part)
            detail = f"- {name}"
            if pin:
                detail += f" [{pin}]"
            # Action / blocking only. Appearance stays on the plate.
            bits = [bit for bit in (action, depth, facing, pose, interaction) if bit]
            if bits:
                detail += ": " + "; ".join(bits)
            lines.append(detail)

    prop_blocking = list(getattr(frame, "prop_blocking", None) or [])
    if prop_blocking:
        lines.append("Props:")
        for item in prop_blocking:
            prop_id = str(getattr(item, "prop_id", "") or "")
            name = prop_names.get(prop_id, prop_id)
            state = str(getattr(item, "state_id", "") or "").strip()
            note = str(getattr(item, "note", "") or "").strip()
            detail = f"- {name}"
            if state:
                detail += f" [{state}]"
            if note:
                detail += f": {note}"
            lines.append(detail)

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
        # The authored shot is narrative and can describe a character's physical
        # appearance in passing — "her loose waves catching the pool light".
        # That text is authored once and never revisited, so after an agent
        # identity edit the frame is handed a correct cast reference image and
        # a caption contradicting it, and the renderer picks.
        #
        # Only frames whose shot prose happens to mention appearance are
        # affected (1 of 50 on Phycho Cheer), but the failure is silent and
        # looks like the edit not working. The cast plates already subordinate
        # their state prose the same way; this is the same rule one layer down,
        # where the references — not the caption — carry identity.
        lines.append(
            "Attached reference images are the only identity for people, "
            "places, and props. Name them; do not describe faces, bodies, "
            "wardrobe, or materials. Where shot text restates appearance, "
            "ignore it and draw from the plates."
        )
    return "\n".join(lines).strip()


def assemble_frame_packet_sheet(
    frame: Any,
    *,
    cast_names: dict[str, str] | None = None,
    prop_names: dict[str, str] | None = None,
) -> str:
    """Compact structured packet for prompt_sheet.png / prompt_sheet_nodes."""
    cast_names = cast_names or {}
    prop_names = prop_names or {}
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
        name = cast_names.get(cast_id, cast_id)
        lines.append(
            "CAST {name} age={age} state={state} depth={depth} facing={facing} "
            "pose={pose} action={action}".format(
                name=name,
                age=getattr(item, "age_id", "") or "",
                state=getattr(item, "state_id", "") or "",
                depth=getattr(item, "ground_depth", "") or "",
                facing=getattr(item, "facing", "") or "",
                pose=getattr(item, "pose", "") or "",
                action=getattr(item, "action", "") or "",
            )
        )
    for item in list(getattr(frame, "prop_blocking", None) or []):
        prop_id = str(getattr(item, "prop_id", "") or "")
        name = prop_names.get(prop_id, prop_id)
        lines.append(
            f"PROP {name} state={getattr(item, 'state_id', '') or ''} "
            f"note={getattr(item, 'note', '') or ''}"
        )
    return "\n".join(lines).strip()


__all__ = [
    "assemble_frame_packet_sheet",
    "assemble_storyatom_frame_slice",
    "assemble_storyatom_shot_prompt",
]
