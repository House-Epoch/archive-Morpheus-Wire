"""Owned clip facts from Story Atom video packages.

For ``storyatom.video_generation.v2`` Morpheus is a handler only. It may validate
and format Story Atom data for a provider, but it must never repair, coerce,
rename, synthesize, or semantically reconstruct the package. Legacy packages
retain their compatibility helpers in the legacy-only branch below.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

VIDEO_V2_SCHEMA = "storyatom.video_generation.v2"
_VOICE_FIELDS = ("pitch", "timbre", "tone", "delivery")
_VOICE_MARKERS = ("speaker voice details", "audio fx")
_V2_ANCHOR_ROLES = frozenset({"opening_anchor", "intermediate_anchor", "terminal_anchor"})
# Story Atom video_generation.v2 authors primary_duration_s as 2..15. The
# xAI Grok Imagine 1.5 request is still 1..10s; execute.py partitions the
# overflow into continuation windows. Rejecting 12-14s here left live clips
# waiting_for_story_atom forever while provider_ready stayed true.
STORYATOM_V2_PRIMARY_MIN_S = 2
STORYATOM_V2_PRIMARY_MAX_S = 15
STORYATOM_V2_EXTENSION_MIN_S = 2
STORYATOM_V2_EXTENSION_MAX_S = 15

VIDEO_V2_PROVIDER_PRESET = """[STORY ATOM VIDEO PACKAGE]
Use the exact authored inputs below. Do not invent, rewrite, or reorder."""


@dataclass(frozen=True, slots=True)
class ClipRuntimeSpec:
    clip_id: str
    frame_ids: tuple[str, ...]
    duration_s: int
    owned_dialogue: str
    extension_duration_s: int
    extension_prompt: str
    speakers: tuple[str, ...]
    voices: tuple[dict[str, str], ...]
    dialogue_ids: tuple[str, ...]
    primary_dialogue: str = ""
    extension_dialogue: str = ""
    schema: str = ""

    @property
    def primary_frame_id(self) -> str:
        return self.frame_ids[0] if self.frame_ids else self.clip_id

    @property
    def is_v2(self) -> bool:
        return self.schema == VIDEO_V2_SCHEMA

    @property
    def extension_required(self) -> bool:
        """Compatibility view over the exact authored extension duration.

        Current v2 packages do not carry or require a manufactured
        ``extension.required`` semantic. A non-zero agent-authored budget is
        the complete mechanical scheduling instruction.
        """
        return self.extension_duration_s > 0


def is_video_v2(package: dict[str, Any]) -> bool:
    return package.get("schema") == VIDEO_V2_SCHEMA


def _legacy_text(value: Any) -> str:
    return str(value or "").strip()


def _legacy_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return list(value)
    if isinstance(value, tuple):
        return list(value)
    return [value]


def _v2_list(value: Any, label: str) -> list[Any]:
    if not isinstance(value, list):
        raise RuntimeError(f"v2 {label} must be the authored JSON list from Story Atom")
    return value


def _v2_dict(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise RuntimeError(f"v2 {label} must be the authored JSON object from Story Atom")
    return value


def _v2_text(value: Any, label: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise RuntimeError(f"v2 {label} must be the authored string from Story Atom")
    if not allow_empty and not value.strip():
        raise RuntimeError(f"v2 {label} must not be empty")
    return value


def _v2_number(value: Any, label: str) -> float | int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RuntimeError(f"v2 {label} must be the authored JSON number from Story Atom")
    if isinstance(value, float) and not math.isfinite(value):
        raise RuntimeError(f"v2 {label} must be finite")
    if isinstance(value, int) and value.bit_length() > 1024:
        raise RuntimeError(f"v2 {label} is too large for a provider clock")
    return value


def _int_in_window(value: Any, *, minimum: int, maximum: int, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise RuntimeError(f"{label} must be an authored integer")
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{label} {value} is outside Story Atom window {minimum}..{maximum}")
    return value


def _v2_records(package: dict[str, Any], segment: str) -> list[dict[str, Any]]:
    if segment == "primary":
        acting = _v2_dict(package.get("acting"), "acting")
        source = _v2_list(acting.get("dialogue"), "acting.dialogue")
    else:
        extension = _v2_dict(package.get("extension"), "extension")
        source = _v2_list(extension.get("dialogue"), "extension.dialogue")
    rows: list[dict[str, Any]] = []
    for index, row in enumerate(source):
        if not isinstance(row, dict):
            raise RuntimeError(f"v2 {segment} dialogue[{index}] is not an authored object")
        rows.append(row)
    return rows


def _legacy_timeline_entries(package: dict[str, Any]) -> list[dict[str, Any]]:
    entries = [dict(row) for row in _legacy_list(package.get("timeline")) if isinstance(row, dict)]
    extension = package.get("extension")
    if isinstance(extension, dict):
        entries.extend(dict(row) for row in _legacy_list(extension.get("timeline")) if isinstance(row, dict))
    return entries


def _dialogue_records(package: dict[str, Any]) -> list[dict[str, Any]]:
    if is_video_v2(package):
        return [*_v2_records(package, "primary"), *_v2_records(package, "extension")]

    records: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(speaker: str, spoken: str, dialogue_id: str = "") -> None:
        spoken_text = _legacy_text(spoken)
        if not spoken_text:
            return
        key = f"{_legacy_text(speaker).casefold()}|{spoken_text.casefold()}"
        if key in seen:
            return
        seen.add(key)
        records.append({
            "dialogue_id": _legacy_text(dialogue_id),
            "speaker_id": _legacy_text(speaker),
            "text": spoken_text,
        })

    for entry in _legacy_timeline_entries(package):
        if _legacy_text(entry.get("kind")).lower() == "dialogue":
            add(
                _legacy_text(entry.get("speaker")),
                _legacy_text(entry.get("text")),
                _legacy_text(entry.get("dialogue_id")),
            )
    for entry in _legacy_list(package.get("dialogue")):
        if isinstance(entry, dict):
            add(
                _legacy_text(entry.get("speaker")),
                _legacy_text(entry.get("text") or entry.get("line")),
                _legacy_text(entry.get("id") or entry.get("dialogue_id")),
            )
    return records


def _record_id(row: dict[str, Any], *, v2: bool = False) -> str:
    if v2:
        return _v2_text(row.get("dialogue_id"), "dialogue_id")
    return _legacy_text(row.get("dialogue_id") or row.get("id"))


def _record_speaker(row: dict[str, Any], *, v2: bool = False) -> str:
    if v2:
        return _v2_text(row.get("speaker_id"), "speaker_id")
    return _legacy_text(row.get("speaker_id") or row.get("speaker"))


def _record_text(row: dict[str, Any], *, v2: bool = False) -> str:
    if v2:
        return _v2_text(row.get("text"), "dialogue text")
    return _legacy_text(row.get("text") or row.get("line"))


def _format_records(records: list[dict[str, Any]], *, v2: bool) -> str:
    lines: list[str] = []
    for row in records:
        text = _record_text(row, v2=v2)
        speaker = _record_speaker(row, v2=v2)
        if text:
            lines.append(f"{speaker}: {text}" if speaker else text)
    return "\n".join(lines)


def owned_dialogue_from_package(package: dict[str, Any]) -> str:
    return _format_records(_dialogue_records(package), v2=is_video_v2(package))


def primary_dialogue_from_package(package: dict[str, Any]) -> str:
    records = _v2_records(package, "primary") if is_video_v2(package) else _dialogue_records(package)
    return _format_records(records, v2=is_video_v2(package))


def extension_dialogue_from_package(package: dict[str, Any]) -> str:
    if not is_video_v2(package):
        return ""
    return _format_records(_v2_records(package, "extension"), v2=True)


def acting_timeline_block(package: dict[str, Any], *, segment: str = "primary") -> str:
    """Format Story Atom's exact Acting timing/delivery metadata; do not repair it."""
    if not is_video_v2(package):
        return ""
    rows = _v2_records(package, segment)
    if not rows:
        return ""
    lines = [f"[ACTING TIMELINE — STORY ATOM {segment.upper()}]"]
    for index, row in enumerate(rows):
        cid = _record_id(row, v2=True)
        speaker = _record_speaker(row, v2=True)
        delivery = _v2_text(
            row.get("delivery"),
            f"{segment} dialogue[{index}].delivery",
            allow_empty=True,
        )
        start = _v2_number(row.get("start_s"), f"{segment} dialogue[{index}].start_s")
        end = _v2_number(row.get("end_s"), f"{segment} dialogue[{index}].end_s")
        meta = " | ".join(
            part for part in (f"{start:.2f}-{end:.2f}s", cid, speaker, delivery) if part
        )
        lines.append(meta)
        pause = row.get("pause_before_s")
        reaction = row.get("reaction_after_s")
        if pause is not None:
            _v2_number(pause, f"{segment} dialogue[{index}].pause_before_s")
            lines.append(f"  pause_before={pause}s")
        if reaction is not None:
            _v2_number(reaction, f"{segment} dialogue[{index}].reaction_after_s")
            lines.append(f"  reaction_after={reaction}s")
        overlap = row.get("overlap_with")
        if overlap is not None:
            overlaps = _v2_list(overlap, f"{segment} dialogue[{index}].overlap_with")
            for overlap_index, value in enumerate(overlaps):
                _v2_text(value, f"{segment} dialogue[{index}].overlap_with[{overlap_index}]")
            if overlaps:
                lines.append("  overlap_with=" + ",".join(overlaps))
    return "\n".join(lines)


def _motion_timeline_block(value: Any, label: str, title: str) -> str:
    """Serialize Story Atom-authored Motion rows verbatim for provider timing."""
    rows = _v2_list(value, label)
    if not rows:
        return ""
    lines = [title]
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise RuntimeError(f"v2 {label}[{index}] is not an authored object")
        # Timeline content is authored semantic data. Morpheus validates shape
        # and serializes it; it does not infer missing timing or rewrite keys.
        lines.append(json.dumps(row, ensure_ascii=False, sort_keys=False, default=str))
    return "\n".join(lines)


def _voice_cards(package: dict[str, Any]) -> list[dict[str, str]]:
    if is_video_v2(package):
        source = _v2_list(package.get("voices"), "voices")
        cards: list[dict[str, str]] = []
        seen: set[str] = set()
        for index, row in enumerate(source):
            if not isinstance(row, dict):
                raise RuntimeError(f"v2 voices[{index}] is not an authored object")
            cast_id = _v2_text(row.get("cast_id"), f"voices[{index}].cast_id")
            if cast_id in seen:
                raise RuntimeError(f"v2 voices contains duplicate cast_id {cast_id}")
            seen.add(cast_id)
            card: dict[str, str] = {"cast_id": cast_id}
            age_id = row.get("age_id")
            if age_id is not None:
                card["age_id"] = _v2_text(age_id, f"voices[{index}].age_id")
            for key in _VOICE_FIELDS:
                card[key] = _v2_text(row.get(key), f"voices[{index}].{key}")
            cards.append(card)
        return cards

    cards = []
    seen: set[str] = set()
    for row in _legacy_list(package.get("voices")):
        if not isinstance(row, dict):
            continue
        cast_id = _legacy_text(row.get("cast_id") or row.get("speaker"))
        if not cast_id or cast_id in seen:
            continue
        seen.add(cast_id)
        card = {"cast_id": cast_id}
        for key in _VOICE_FIELDS:
            value = _legacy_text(row.get(key))
            if value:
                card[key] = value
        age_id = _legacy_text(row.get("age_id"))
        if age_id:
            card["age_id"] = age_id
        cards.append(card)
    return cards


def speaker_voice_block(package: dict[str, Any]) -> str:
    is_v2 = is_video_v2(package)
    speakers = {
        _record_speaker(row, v2=is_v2)
        for row in _dialogue_records(package)
        if _record_speaker(row, v2=is_v2)
    }
    lines: list[str] = []
    for card in _voice_cards(package):
        cast_id = card.get("cast_id") or ""
        if speakers and cast_id not in speakers:
            continue
        available = [f"{key} {card[key]}" for key in _VOICE_FIELDS if card.get(key)]
        if available:
            lines.append(f"{cast_id}: " + "; ".join(available))
    return "\n".join(lines)


def v2_reference_order_block(package: dict[str, Any]) -> str:
    """Serialize Story Atom selections in Morpheus provider-slot order."""
    if not is_video_v2(package):
        return ""
    authored_frames: list[tuple[str, str]] = []
    for index, row in enumerate(_v2_list(package.get("frames"), "frames")):
        if not isinstance(row, dict):
            raise RuntimeError(f"v2 frames[{index}] is not an authored object")
        frame_id = _v2_text(row.get("frame_id"), f"frames[{index}].frame_id")
        role = _v2_text(row.get("role"), f"frames[{index}].role")
        if role not in _V2_ANCHOR_ROLES:
            raise RuntimeError(f"v2 frames[{index}].role {role!r} is not valid")
        authored_frames.append((frame_id, role))

    references = _v2_dict(package.get("references"), "references")
    lines = ["[REFERENCE PLAN — STORY ATOM SELECTION / MORPHEUS SLOT ORDER]"]
    position = 0
    for index, (frame_id, role) in enumerate(authored_frames):
        position += 1
        lines.append(
            f"frames[{index}] -> image{position}: role={role}; reference_id={frame_id}."
        )

    frame_roles = dict(authored_frames)
    selected: list[tuple[str, int, str, str]] = []
    for bucket, required in (("required", True), ("optional", False)):
        rows = _v2_list(references.get(bucket), f"references.{bucket}")
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                raise RuntimeError(
                    f"v2 references.{bucket}[{index}] is not an authored object"
                )
            reference_id = _v2_text(
                row.get("reference_id"),
                f"references.{bucket}[{index}].reference_id",
            )
            role = _v2_text(
                row.get("role"), f"references.{bucket}[{index}].role"
            )
            if row.get("required") is not required:
                raise RuntimeError(
                    f"v2 references.{bucket}[{index}].required must be {str(required).lower()}"
                )
            if reference_id in frame_roles:
                if role != frame_roles[reference_id]:
                    raise RuntimeError(
                        f"v2 references.{bucket}[{index}] contradicts frame role for {reference_id}"
                    )
                continue
            selected.append((bucket, index, role, reference_id))

    role_groups = (
        {"cast_state", "cast_identity", "extra_identity"},
        {"prop_reference"},
        {"location_reference"},
    )
    emitted: set[tuple[str, int]] = set()
    for roles in role_groups:
        for bucket, index, role, reference_id in selected:
            if role not in roles:
                continue
            position += 1
            emitted.add((bucket, index))
            lines.append(
                f"{bucket}[{index}] -> image{position}: role={role}; reference_id={reference_id}."
            )
    for bucket, index, role, reference_id in selected:
        if (bucket, index) in emitted:
            continue
        position += 1
        lines.append(
            f"{bucket}[{index}] -> image{position}: role={role}; reference_id={reference_id}."
        )
    return "\n".join(lines)


def _v2_opening_context_block(package: dict[str, Any]) -> str:
    context = _v2_dict(package.get("opening_anchor_context"), "opening_anchor_context")
    frame_id = _v2_text(
        context.get("frame_id"), "opening_anchor_context.frame_id"
    )
    frames = _v2_list(package.get("frames"), "frames")
    first = frames[0] if frames else None
    if not isinstance(first, dict) or frame_id != _v2_text(
        first.get("frame_id"), "frames[0].frame_id"
    ):
        raise RuntimeError(
            "v2 opening_anchor_context.frame_id must match the first owned frame"
        )
    authored_frame = _v2_dict(
        context.get("authored_frame"), "opening_anchor_context.authored_frame"
    )
    # Current Story Atom packages place the renderer-ready image package next
    # to ``authored_frame``.  A short-lived earlier shape nested it inside the
    # frame, so retain that placement as package compatibility only.
    image_package = context.get("image_package")
    if not isinstance(image_package, dict):
        image_package = authored_frame.get("image_package")
    if isinstance(image_package, dict):
        authored_prompt = image_package.get("prompt")
        if isinstance(authored_prompt, str) and authored_prompt.strip():
            # The frame package already contains Story Atom's renderer-ready
            # textual anchor. Transport it exactly once. Serializing the full
            # authored_frame as well duplicated every composition, staging,
            # location, light, and style field (the same values are already in
            # image_package.prompt) and exceeded xAI's 4096-character limit.
            # IDs remain explicit; no semantic selection or rewriting occurs.
            return "\n".join(
                [
                    "[OPENING ANCHOR]",
                    "; ".join(
                        (
                            f"frame_id={frame_id}",
                            f"role={_v2_text(context.get('role'), 'opening_anchor_context.role')}",
                            f"order={context.get('order')}",
                        )
                    ),
                    authored_prompt,
                ]
            )
    # Compatibility for early Video-v2 packages whose opening context predates
    # the nested image package. The package object remains the sole authority.
    return (
        "[OPENING ANCHOR CONTEXT — STORY ATOM]\n"
        + json.dumps(context, ensure_ascii=False, sort_keys=False, default=str)
    )


def _v2_motion_prompt(package: dict[str, Any]) -> str:
    motion = _v2_dict(package.get("motion"), "motion")
    direction = _v2_text(motion.get("direction"), "motion.direction")
    timeline = _motion_timeline_block(
        motion.get("timeline"),
        "motion.timeline",
        "[MOTION TIMELINE — STORY ATOM PRIMARY]",
    )
    parts = [
        VIDEO_V2_PROVIDER_PRESET,
        _v2_opening_context_block(package),
        v2_reference_order_block(package),
        acting_timeline_block(package, segment="primary"),
        "[MOTION / VISIBLE PERFORMANCE]",
        direction,
        timeline,
    ]
    voices = speaker_voice_block(package)
    if voices:
        parts.extend(["[SPEAKER VOICE DETAILS — STORY ATOM]", voices])
    return "\n\n".join(part for part in parts if part).strip() + "\n"


def _v2_extension_prompt(package: dict[str, Any]) -> str:
    extension = _v2_dict(package.get("extension"), "extension")
    budget = extension.get("budget_s")
    if budget == 0:
        return ""
    _int_in_window(
        budget,
        minimum=2,
        maximum=15,
        label="clip extension budget_s",
    )
    direction = _v2_text(extension.get("motion_direction"), "extension.motion_direction")
    timeline = _motion_timeline_block(
        extension.get("timeline"),
        "extension.timeline",
        "[CONTINUATION MOTION TIMELINE — STORY ATOM]",
    )
    dialogue = extension_dialogue_from_package(package)
    parts = [
        VIDEO_V2_PROVIDER_PRESET,
        acting_timeline_block(package, segment="extension"),
        "[CONTINUATION MOTION / VISIBLE PERFORMANCE]",
        direction,
        timeline,
    ]
    voices = speaker_voice_block(package)
    if voices:
        parts.extend(["[SPEAKER VOICE DETAILS — STORY ATOM]", voices])
    if dialogue:
        parts.extend(["[DIALOGUE / SPOKEN PERFORMANCE — EXTENSION ONLY]", dialogue])
    return "\n\n".join(part for part in parts if part).strip()


def _looks_like_dialogue_line(line: str, *, speakers: set[str] | None = None) -> bool:
    if ":" not in line:
        return False
    speaker, spoken = line.split(":", 1)
    name = speaker.strip()
    if not spoken.strip() or not name or len(name.split()) > 4 or name.lower().startswith("t="):
        return False
    compact = name.replace("_", "").replace(" ", "")
    if compact.isupper():
        return False
    if name.startswith("cast_"):
        return True
    known = {item.casefold() for item in (speakers or set()) if item}
    return bool(known and name.casefold() in known)


def _filter_authored_voice(block: str, speakers: set[str]) -> str:
    known = {item.casefold() for item in speakers if item}
    kept: list[str] = []
    filtering = True
    for raw in block.splitlines():
        stripped = raw.strip()
        lowered = stripped.casefold()
        if lowered.startswith("audio fx"):
            filtering = False
            kept.append(raw.rstrip())
            continue
        if lowered.startswith("speaker voice details"):
            kept.append(raw.rstrip())
            continue
        if filtering and ":" in stripped:
            label = stripped.split(":", 1)[0].strip()
            if not known or label.casefold() not in known:
                continue
        elif filtering and stripped and not known:
            continue
        kept.append(raw.rstrip())
    return "\n".join(line for line in kept if line.strip()).strip()


def clip_owned_prompt(
    package: dict[str, Any],
    *,
    allow_legacy_reconstruction: bool = True,
) -> str:
    """Return the provider prompt owned by one clip package.

    Revisioned Story Atom handoffs are closed authoring contracts.  Their
    ``prompt`` is already the agent-authored/package-compiled provider text;
    Morpheus must not parse it, remove lines, rehydrate dialogue, or recover
    voice cards from another graph read.  The reconstruction branch remains
    available only to explicitly unversioned compatibility packages.
    """
    if is_video_v2(package):
        return _v2_motion_prompt(package)

    if not allow_legacy_reconstruction:
        prompt = package.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            raise RuntimeError(
                "revisioned clip package must carry the exact authored prompt"
            )
        return prompt

    body = _legacy_text(package.get("prompt") or package.get("authored_prompt"))
    owned = {
        line.casefold()
        for line in owned_dialogue_from_package(package).splitlines()
        if line.strip()
    }
    owned_spoken = {
        line.split(": ", 1)[1].strip() if ": " in line else line for line in owned
    }
    head = body
    authored_voice = ""
    lower = body.casefold()
    for marker in _VOICE_MARKERS:
        idx = lower.find(marker)
        if idx >= 0:
            head = body[:idx].rstrip()
            authored_voice = body[idx:].strip()
            break
    speakers = {
        _record_speaker(row)
        for row in _dialogue_records(package)
        if _record_speaker(row)
    }
    if owned:
        kept: list[str] = []
        for raw in head.splitlines():
            stripped = raw.strip()
            if _looks_like_dialogue_line(stripped, speakers=speakers):
                speaker, spoken = stripped.split(":", 1)
                formatted = f"{speaker.strip()}: {spoken.strip()}"
                if (
                    formatted.casefold() not in owned
                    and spoken.strip().casefold() not in owned_spoken
                ):
                    continue
            kept.append(raw.rstrip())
        head = "\n".join(kept).rstrip()
    voices = speaker_voice_block(package)
    parts = [head] if head else []
    if voices:
        parts.extend(["Speaker Voice Details", voices])
    elif authored_voice:
        filtered = _filter_authored_voice(authored_voice, speakers)
        if filtered:
            parts.append(filtered)
    return "\n".join(parts).strip() + ("\n" if parts else "")


def _owned_dialogue_ids(package: dict[str, Any]) -> tuple[str, ...]:
    ids: list[str] = []
    is_v2 = is_video_v2(package)
    for row in _dialogue_records(package):
        cid = _record_id(row, v2=is_v2)
        if cid and cid not in ids:
            ids.append(cid)
    if not is_v2:
        for cid in _legacy_list(package.get("dialogue_ids")):
            token = _legacy_text(cid)
            if token and token not in ids:
                ids.append(token)
    return tuple(ids)


def _v2_runtime_spec(package: dict[str, Any]) -> ClipRuntimeSpec:
    clip_id = _v2_text(package.get("clip_id"), "clip_id")
    frames_value = _v2_list(package.get("frames_consumed"), "frames_consumed")
    if not frames_value:
        raise RuntimeError("v2 frames_consumed must not be empty")
    frame_ids: list[str] = []
    for index, value in enumerate(frames_value):
        frame_id = _v2_text(value, f"frames_consumed[{index}]")
        if frame_id in frame_ids:
            raise RuntimeError(f"v2 frames_consumed duplicates {frame_id}")
        frame_ids.append(frame_id)

    authored_frames = _v2_list(package.get("frames"), "frames")
    authored_frame_ids: list[str] = []
    for index, row in enumerate(authored_frames):
        if not isinstance(row, dict):
            raise RuntimeError(f"v2 frames[{index}] is not an authored object")
        authored_frame_ids.append(_v2_text(row.get("frame_id"), f"frames[{index}].frame_id"))
        role = _v2_text(row.get("role"), f"frames[{index}].role")
        if role not in _V2_ANCHOR_ROLES:
            raise RuntimeError(f"v2 frames[{index}].role {role!r} is not valid")
    if tuple(frame_ids) != tuple(authored_frame_ids):
        raise RuntimeError("v2 frames_consumed does not exactly match Story Atom frames[] order")

    duration_s = _int_in_window(
        package.get("duration_s"),
        minimum=STORYATOM_V2_PRIMARY_MIN_S,
        maximum=STORYATOM_V2_PRIMARY_MAX_S,
        label="clip duration_s",
    )
    extension = _v2_dict(package.get("extension"), "extension")
    budget = extension.get("budget_s")
    if budget == 0:
        extension_duration_s = 0
    else:
        extension_duration_s = _int_in_window(
            budget,
            minimum=STORYATOM_V2_EXTENSION_MIN_S,
            maximum=STORYATOM_V2_EXTENSION_MAX_S,
            label="clip extension budget_s",
        )

    records = _dialogue_records(package)
    speakers = tuple(dict.fromkeys(_record_speaker(row, v2=True) for row in records))
    voices = tuple(_voice_cards(package))
    voice_speakers = {card.get("cast_id") for card in voices if card.get("cast_id")}
    missing = [
        speaker
        for speaker in speakers
        if speaker.startswith("cast_") and speaker not in voice_speakers
    ]
    if missing:
        raise RuntimeError(
            "v2 package is missing Story Atom voice card(s) for: " + ", ".join(missing)
        )

    primary_dialogue = primary_dialogue_from_package(package)
    extension_dialogue = extension_dialogue_from_package(package)
    extension_prompt = _v2_extension_prompt(package) if extension_duration_s else ""
    return ClipRuntimeSpec(
        clip_id=clip_id,
        frame_ids=tuple(frame_ids),
        duration_s=duration_s,
        owned_dialogue=owned_dialogue_from_package(package),
        extension_duration_s=extension_duration_s,
        extension_prompt=extension_prompt,
        speakers=speakers,
        voices=voices,
        dialogue_ids=_owned_dialogue_ids(package),
        primary_dialogue=primary_dialogue,
        extension_dialogue=extension_dialogue,
        schema=VIDEO_V2_SCHEMA,
    )


def clip_runtime_spec(
    package: dict[str, Any],
    *,
    allow_legacy_aliases: bool = True,
) -> ClipRuntimeSpec:
    if (
        not allow_legacy_aliases
        and "schema" in package
        and package.get("schema") != VIDEO_V2_SCHEMA
    ):
        raise RuntimeError(
            f"revisioned clip package has unsupported schema {package.get('schema')!r}"
        )
    if is_video_v2(package):
        return _v2_runtime_spec(package)

    if allow_legacy_aliases:
        clip_id = _legacy_text(package.get("clip_id") or package.get("package_id"))
        frame_source = package.get("frames_consumed") or package.get("frame_ids") or []
    else:
        raw_clip_id = package.get("clip_id")
        if not isinstance(raw_clip_id, str) or not raw_clip_id.strip():
            raise RuntimeError(
                "revisioned clip package must carry its authored clip_id"
            )
        raw_frames = package.get("frames_consumed")
        if not isinstance(raw_frames, list) or not raw_frames:
            raise RuntimeError(
                "revisioned clip package must carry authored frames_consumed[]"
            )
        if any(not isinstance(value, str) or not value.strip() for value in raw_frames):
            raise RuntimeError(
                "revisioned clip package frames_consumed[] must contain authored ids"
            )
        clip_id = raw_clip_id.strip()
        frame_source = raw_frames
        # Validate the exact provider prompt before a spend plan can be sealed.
        clip_owned_prompt(package, allow_legacy_reconstruction=False)
    if not clip_id:
        raise RuntimeError("clip package is missing clip_id")
    frames = tuple(
        dict.fromkeys(
            _legacy_text(item)
            for item in frame_source
            if _legacy_text(item)
        )
    )
    duration_s = _int_in_window(
        package.get("duration_s"), minimum=2, maximum=10, label="clip duration_s"
    )
    extension = package.get("extension") if isinstance(package.get("extension"), dict) else {}
    extension_required = bool(extension.get("required"))
    extension_duration_s = 0
    if extension_required:
        extension_duration_s = _int_in_window(
            extension.get("duration_s"),
            minimum=2,
            maximum=15,
            label="clip extension duration_s",
        )
    extension_prompt = _legacy_text(
        package.get("extension_prompt") or package.get("authored_extension_prompt")
    )
    records = _dialogue_records(package)
    speakers = tuple(
        dict.fromkeys(_record_speaker(row) for row in records if _record_speaker(row))
    )
    primary_dialogue = primary_dialogue_from_package(package)
    return ClipRuntimeSpec(
        clip_id=clip_id,
        frame_ids=frames,
        duration_s=duration_s,
        owned_dialogue=owned_dialogue_from_package(package),
        extension_duration_s=extension_duration_s,
        extension_prompt=extension_prompt,
        speakers=speakers,
        voices=tuple(_voice_cards(package)),
        dialogue_ids=_owned_dialogue_ids(package),
        primary_dialogue=primary_dialogue,
        extension_dialogue="",
        schema=_legacy_text(package.get("schema")),
    )


def overlay_clip_plan_row(package: dict[str, Any], row: dict[str, Any] | None) -> dict[str, Any]:
    if is_video_v2(package):
        return package
    if not isinstance(row, dict):
        return package
    merged = dict(package)
    if not _legacy_timeline_entries(merged) and row.get("timeline"):
        merged["timeline"] = list(_legacy_list(row.get("timeline")))
    if not isinstance(merged.get("extension"), dict) and isinstance(row.get("extension"), dict):
        merged["extension"] = dict(row.get("extension") or {})
    elif isinstance(merged.get("extension"), dict) and isinstance(row.get("extension"), dict):
        ext = dict(merged["extension"])
        plan_ext = row["extension"]
        if not ext.get("timeline") and plan_ext.get("timeline"):
            ext["timeline"] = list(_legacy_list(plan_ext.get("timeline")))
        merged["extension"] = ext
    if not _legacy_list(merged.get("voices")) and row.get("voices"):
        merged["voices"] = list(_legacy_list(row.get("voices")))
    if not _legacy_list(merged.get("dialogue")) and row.get("dialogue"):
        merged["dialogue"] = list(_legacy_list(row.get("dialogue")))
    if not _legacy_list(merged.get("speakers")) and row.get("speakers"):
        merged["speakers"] = list(_legacy_list(row.get("speakers")))
    if not _legacy_list(merged.get("frames_consumed")) and row.get("frame_ids"):
        merged["frames_consumed"] = list(_legacy_list(row.get("frame_ids")))
    return merged


__all__ = [
    "ClipRuntimeSpec",
    "VIDEO_V2_PROVIDER_PRESET",
    "VIDEO_V2_SCHEMA",
    "acting_timeline_block",
    "clip_owned_prompt",
    "clip_runtime_spec",
    "extension_dialogue_from_package",
    "is_video_v2",
    "overlay_clip_plan_row",
    "owned_dialogue_from_package",
    "primary_dialogue_from_package",
    "speaker_voice_block",
    "v2_reference_order_block",
]
