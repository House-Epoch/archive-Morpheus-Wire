"""Owned clip facts from Story Atom video packages.

For ``storyatom.video_generation.v2`` Morpheus is a handler only. It may validate
and format Story Atom data for a provider, but it must never repair, coerce,
rename, synthesize, or semantically reconstruct the package. Legacy packages
retain their compatibility helpers in the legacy-only branch below.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

_TIMESTAMPED_CLOCK = re.compile(
    r"^(?:"
    r"(?P<start>\d+\.\d{2})\s*[–-]\s*(?P<end>\d+\.\d{2})s"
    r"|"
    r"(?P<start_mm>\d{1,2}):(?P<start_ss>\d{2})\s*[–-]\s*(?P<end_mm>\d{1,2}):(?P<end_ss>\d{2})s"
    r")\s*:?\s*(?P<body>.+)$"
)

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


def _format_records(
    records: list[dict[str, Any]],
    *,
    v2: bool,
    voices_by_cast: dict[str, dict[str, str]] | None = None,
    include_performance: bool = False,
) -> str:
    lines: list[str] = []
    voices = voices_by_cast or {}
    for index, row in enumerate(records):
        text = _record_text(row, v2=v2)
        if not text:
            continue
        if v2:
            label = _dialogue_prompt_label(
                row,
                index=index,
                voices_by_cast=voices,
                include_performance=include_performance,
            )
            quote = text if text.startswith('"') else f'"{text}"'
            lines.append(f"{label}: {quote}" if label else quote)
            continue
        speaker = _record_speaker(row, v2=v2)
        lines.append(f"{speaker}: {text}" if speaker else text)
    return "\n".join(lines)


def owned_dialogue_from_package(package: dict[str, Any]) -> str:
    is_v2 = is_video_v2(package)
    return _format_records(
        _dialogue_records(package),
        v2=is_v2,
        voices_by_cast=_voices_by_cast(package) if is_v2 else None,
        include_performance=True,
    )


def primary_dialogue_from_package(package: dict[str, Any]) -> str:
    is_v2 = is_video_v2(package)
    records = _v2_records(package, "primary") if is_v2 else _dialogue_records(package)
    return _format_records(
        records,
        v2=is_v2,
        voices_by_cast=_voices_by_cast(package) if is_v2 else None,
        include_performance=True,
    )


def extension_dialogue_from_package(package: dict[str, Any]) -> str:
    if not is_video_v2(package):
        return ""
    return _format_records(
        _v2_records(package, "extension"),
        v2=True,
        voices_by_cast=_voices_by_cast(package),
        include_performance=True,
    )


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
        group = [
            (bucket, index, role, reference_id)
            for bucket, index, role, reference_id in selected
            if role in roles
        ]
        if not group:
            continue
        if roles == {"cast_state", "cast_identity", "extra_identity"} and len(group) > 1:
            position += 1
            sources = "; ".join(
                f"{bucket}[{index}] role={role}; reference_id={reference_id}"
                for bucket, index, role, reference_id in group
            )
            for bucket, index, _role, _reference_id in group:
                emitted.add((bucket, index))
            lines.append(
                f"cast identity sheet -> image{position}: {sources}."
            )
            continue
        for bucket, index, role, reference_id in group:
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


_STILL_SECTION_HEADINGS = frozenset(
    {
        "composition",
        "focus",
        "position / staging",
        "register",
        "register (aes)",
        "camera",
        "place",
        "light",
        "weather",
        "palette_roles",
    }
)
_STILL_PROMPT_LEAK_HEADINGS = frozenset(
    {
        "palette_roles",
        "place",
        "register",
        "register (aes)",
        "position / staging",
        "staging",
        "composition",
        "focus",
        "camera",
        "weather",
    }
)


def _v2_clock(start: float, end: float) -> str:
    return f"{start:.2f}–{end:.2f}s"


def _is_video_owned_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    lowered = stripped.casefold()
    if lowered.startswith(("light:", "overall:", "overall style:")):
        return True
    return bool(stripped[:4].replace(".", "").isdigit()) and "–" in stripped


def _is_still_image_leak_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    heading = stripped.casefold()
    if heading.startswith("[cast]"):
        return True
    if heading in _STILL_PROMPT_LEAK_HEADINGS or heading.startswith("register"):
        return True
    return heading.startswith(("register=", "staging=", "palette_roles"))


def _drop_still_image_fields(text: str) -> str:
    """Remove still-packet headings that must never enter a video prompt."""
    kept: list[str] = []
    skipping = False
    for raw in text.splitlines():
        if _is_still_image_leak_line(raw):
            skipping = True
            continue
        if skipping and not _is_video_owned_line(raw):
            continue
        skipping = False
        kept.append(raw)
    return "\n".join(kept)


def _v2_opening_parts(
    package: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any] | None]:
    context = _v2_dict(package.get("opening_anchor_context"), "opening_anchor_context")
    frame_id = _v2_text(context.get("frame_id"), "opening_anchor_context.frame_id")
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
    image_package = context.get("image_package")
    if not isinstance(image_package, dict):
        nested = authored_frame.get("image_package")
        image_package = nested if isinstance(nested, dict) else None
    return context, authored_frame, image_package


def _still_section(prompt: str, name: str) -> str:
    wanted = name.casefold()
    taking = False
    body: list[str] = []
    for raw in prompt.splitlines():
        stripped = raw.strip()
        if not stripped:
            continue
        heading = stripped.casefold()
        if heading.startswith("[cast]"):
            if taking:
                break
            continue
        if heading in _STILL_SECTION_HEADINGS or heading.startswith("register"):
            if taking:
                break
            taking = heading == wanted
            continue
        if taking:
            body.append(stripped)
    return " ".join(body)


def _small_frame_light(raw: str) -> str:
    """Keep one short frame-authored light source. Video never authors light."""
    text = raw.strip()
    if not text:
        return ""
    lowered = text.casefold()
    if "light=" in lowered or lowered.startswith("hour="):
        chosen = ""
        for part in text.split(";"):
            piece = part.strip()
            if piece.casefold().startswith("light="):
                chosen = piece.split("=", 1)[1].strip()
                break
        text = chosen
    if not text:
        return ""
    if ";" in text:
        text = text.split(";", 1)[0].strip()
    elif ". " in text:
        text = text.split(". ", 1)[0].strip()
    if "," in text:
        head, tail = text.split(",", 1)
        if len(head) >= 24:
            text = head.strip()
        elif len(text) > 72:
            text = f"{head.strip()}, {tail.split(',', 1)[0].strip()}"
    if len(text) > 72:
        text = text[:72].rsplit(" ", 1)[0].rstrip(",;")
    return text


def _v2_light_from_opening(package: dict[str, Any]) -> str:
    _context, authored_frame, image_package = _v2_opening_parts(package)
    for source in (authored_frame, image_package or {}):
        light = source.get("light")
        if isinstance(light, str) and light.strip():
            return _small_frame_light(light)
    prompt = ""
    if image_package is not None:
        raw = image_package.get("prompt")
        if isinstance(raw, str):
            prompt = raw
    return _small_frame_light(_still_section(prompt, "light"))


def _timeline_bounds(row: dict[str, Any], label: str) -> tuple[float, float]:
    start_key = "start_s" if "start_s" in row else "start"
    end_key = "end_s" if "end_s" in row else "end"
    if start_key not in row or end_key not in row:
        raise RuntimeError(f"{label} must carry authored start_s/end_s timing")
    start = _v2_number(row.get(start_key), f"{label}.{start_key}")
    end = _v2_number(row.get(end_key), f"{label}.{end_key}")
    if start < 0 or end <= start:
        raise RuntimeError(f"{label} has invalid authored timing {start:g}-{end:g}s")
    return start, end


def _direction_is_timestamped_prose(direction: str) -> bool:
    return any(
        _TIMESTAMPED_CLOCK.match(line.strip()) for line in direction.splitlines()
    )


def _clock_match_bounds(match: re.Match[str]) -> tuple[float, float]:
    if match.group("start") is not None:
        return float(match.group("start")), float(match.group("end"))
    start = int(match.group("start_mm")) * 60 + int(match.group("start_ss"))
    end = int(match.group("end_mm")) * 60 + int(match.group("end_ss"))
    return float(start), float(end)


def _slice_timestamped_direction(
    direction: str,
    *,
    window_start: float | None,
    window_end: float | None,
) -> tuple[list[str], list[tuple[float, float, str]], list[str]]:
    """Split authored prompt clocks from preface/suffix; shift sliced windows."""
    origin = 0.0 if window_start is None else window_start
    later_window = window_end is not None and origin > 0
    preface: list[str] = []
    suffix: list[str] = []
    chunks: list[tuple[float, float, str]] = []
    for raw in direction.splitlines():
        stripped = raw.strip()
        if not stripped:
            continue
        match = _TIMESTAMPED_CLOCK.match(stripped)
        if match is None:
            if stripped.casefold().startswith("overall"):
                suffix.append(stripped)
                continue
            if later_window:
                continue
            preface.append(stripped)
            continue
        start, end = _clock_match_bounds(match)
        body = match.group("body").strip()
        if window_end is not None:
            if end <= origin or start >= window_end:
                continue
            start = max(start, origin) - origin
            end = min(end, window_end) - origin
        chunks.append((start, end, body))
    return preface, chunks, suffix


def _prompt_speaker_name(speaker_id: str) -> str:
    name = speaker_id.strip()
    if name.startswith("cast_"):
        name = name[5:].replace("_", " ").strip()
    return name[:1].upper() + name[1:] if name else ""


def _voices_by_cast(package: dict[str, Any]) -> dict[str, dict[str, str]]:
    cards: dict[str, dict[str, str]] = {}
    for card in _voice_cards(package):
        cast_id = card.get("cast_id") or ""
        if cast_id:
            cards[cast_id] = dict(card)
    return cards


def _dialogue_row_voice(
    row: dict[str, Any],
    voices_by_cast: dict[str, dict[str, str]],
) -> dict[str, str]:
    embedded = row.get("voice")
    if isinstance(embedded, dict) and embedded:
        return {
            key: str(value)
            for key, value in embedded.items()
            if key in _VOICE_FIELDS and value not in (None, "", [], {})
        }
    speaker_id = str(row.get("speaker_id") or "").strip()
    card = voices_by_cast.get(speaker_id, {})
    return {
        key: str(card[key])
        for key in _VOICE_FIELDS
        if card.get(key) not in (None, "", [], {})
    }


def _dialogue_prompt_label(
    row: dict[str, Any],
    *,
    index: int,
    voices_by_cast: dict[str, dict[str, str]],
    include_performance: bool,
) -> str:
    speaker_id = _v2_text(
        row.get("speaker_id"),
        f"dialogue[{index}].speaker_id",
        allow_empty=True,
    )
    speaker_name = str(row.get("speaker_name") or "").strip() or _prompt_speaker_name(speaker_id)
    meta: list[str] = []
    if speaker_id:
        meta.append(speaker_id)
    voice = _dialogue_row_voice(row, voices_by_cast)
    meta.extend(f"{key}={voice[key]}" for key in _VOICE_FIELDS if voice.get(key))
    tone = row.get("tone")
    if tone not in (None, "", [], {}):
        meta.append(f"line_tone={tone}")
    line_delivery = row.get("line_delivery")
    if line_delivery not in (None, "", [], {}):
        meta.append(f"line_delivery={line_delivery}")
    if include_performance:
        performance = row.get("delivery")
        if performance not in (None, "", [], {}):
            meta.append(f"performance={performance}")
    if not speaker_name and not meta:
        return ""
    if meta:
        return f"{speaker_name} ({'; '.join(meta)})" if speaker_name else f"({'; '.join(meta)})"
    return speaker_name


def _acting_prompt_chunk(
    row: dict[str, Any],
    *,
    index: int,
    include_spoken: bool,
    voices_by_cast: dict[str, dict[str, str]] | None = None,
) -> str:
    head = _dialogue_prompt_label(
        row,
        index=index,
        voices_by_cast=voices_by_cast or {},
        include_performance=True,
    )
    spoken = (
        _v2_text(row.get("text"), f"dialogue[{index}].text", allow_empty=True)
        if include_spoken
        else ""
    )
    performance_notes: list[str] = []
    pause = row.get("pause_before_s")
    if pause is not None:
        performance_notes.append(f"pause {float(_v2_number(pause, f'dialogue[{index}].pause_before_s')):g}s before")
    reaction = row.get("reaction_after_s")
    if reaction is not None:
        performance_notes.append(
            f"leave {float(_v2_number(reaction, f'dialogue[{index}].reaction_after_s')):g}s silent reaction after"
        )
    overlap = row.get("overlap_with")
    if overlap is not None:
        overlaps = _v2_list(overlap, f"dialogue[{index}].overlap_with")
        overlap_ids = [
            _v2_text(value, f"dialogue[{index}].overlap_with[{overlap_index}]")
            for overlap_index, value in enumerate(overlaps)
        ]
        if overlap_ids:
            performance_notes.append("overlap the concurrently scheduled line")
    performance_suffix = (
        " [" + "; ".join(performance_notes) + "]"
        if performance_notes
        else ""
    )
    if spoken:
        quote = spoken if spoken.startswith('"') else f'"{spoken}"'
        return (f"{head}: {quote}" if head else quote) + performance_suffix
    return head + performance_suffix


def format_v2_provider_prose(
    *,
    direction: str,
    motion_timeline: Any,
    motion_label: str,
    acting_rows: list[dict[str, Any]],
    light: str = "",
    clip_duration_s: float | None = None,
    window_start: float | None = None,
    window_end: float | None = None,
    window_note: str = "",
    include_direction: bool = True,
    include_spoken: bool = False,
    voices_by_cast: dict[str, dict[str, str]] | None = None,
) -> str:
    """Serialize one clip window from authored Motion direction.

    ``direction`` is the prompt. ``timeline[]`` is package clock data and is
    never written into the provider text — not as JSON, not as kind labels.
    When direction already carries ``0.00–1.20s:`` windows, those lines are
    the body (sliced to the provider window). Does not transport the
    still-image packet, register, cast tags, reference-order dump, or JSON.
    """
    lines: list[str] = []
    note = window_note.strip()
    if note:
        lines.append(note)

    if motion_timeline is not None:
        rows = _v2_list(motion_timeline, motion_label)
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                raise RuntimeError(f"{motion_label}[{index}] is not an authored object")
            _timeline_bounds(row, f"{motion_label}[{index}]")

    acting_chunks: list[tuple[float, float, str]] = []
    for index, row in enumerate(acting_rows):
        start = _v2_number(row.get("start_s"), f"dialogue[{index}].start_s")
        end = _v2_number(row.get("end_s"), f"dialogue[{index}].end_s")
        if start < 0 or end <= start:
            raise RuntimeError(f"dialogue[{index}] has invalid authored timing")
        if window_end is not None:
            origin = 0.0 if window_start is None else window_start
            if end <= origin or start >= window_end:
                continue
            if include_spoken and start < origin:
                # Already begun in the previous provider window; the Whisper
                # completion path continues it from the rendered tail.
                continue
            if include_spoken and end > window_end:
                # Acting may carry a delivery past the planner's cut
                # (allow_dialogue_overflow). Dropping the whole line here left
                # it unspoken in every window; the provider must at least start
                # it inside this one, and the completion path finishes it.
                end = window_end
            start = start - origin
            end = end - origin
        text = _acting_prompt_chunk(
            row,
            index=index,
            include_spoken=include_spoken,
            voices_by_cast=voices_by_cast,
        )
        if text:
            acting_chunks.append((start, end, text))

    body = direction.strip()
    timestamped = _direction_is_timestamped_prose(body)
    motion_chunks: list[tuple[float, float, str]] = []
    if timestamped and body:
        preface, motion_chunks, suffix = _slice_timestamped_direction(
            body,
            window_start=window_start,
            window_end=window_end,
        )
        lines.extend(preface)
    elif include_direction and body:
        lines.append(body)
        suffix = []
    else:
        suffix = []

    merged = sorted(
        motion_chunks + acting_chunks,
        key=lambda item: (item[0], item[1], item[2]),
    )
    for start, end, text in merged:
        lines.append(f"{_v2_clock(start, end)}: {text}")
    lines.extend(suffix)
    has_light_line = any(line.casefold().startswith("light:") for line in lines)
    if light.strip() and not has_light_line:
        lines.append(f"Light: {light.strip()}")
    assembled = "\n".join(line for line in lines if line).strip()
    assembled = _drop_still_image_fields(assembled).strip()
    return assembled + ("\n" if assembled else "")


def _v2_motion_prompt(package: dict[str, Any]) -> str:
    motion = _v2_dict(package.get("motion"), "motion")
    direction = _v2_text(motion.get("direction"), "motion.direction")
    duration = package.get("duration_s")
    clip_duration = (
        float(_v2_number(duration, "duration_s"))
        if duration is not None
        else None
    )
    voices = _voices_by_cast(package)
    return format_v2_provider_prose(
        direction=direction,
        motion_timeline=motion.get("timeline"),
        motion_label="motion.timeline",
        acting_rows=_v2_records(package, "primary"),
        light=_v2_light_from_opening(package),
        clip_duration_s=clip_duration,
        include_spoken=True,
        voices_by_cast=voices,
    )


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
    return format_v2_provider_prose(
        direction=direction,
        motion_timeline=extension.get("timeline"),
        motion_label="extension.timeline",
        acting_rows=_v2_records(package, "extension"),
        light=_v2_light_from_opening(package),
        clip_duration_s=float(budget),
        include_spoken=True,
        voices_by_cast=_voices_by_cast(package),
    )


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

    # The planner calls ``clip_runtime_spec`` before authorizing or executing
    # media.  Validate the exact primary provider prose here as well as the
    # timing/voice structure so an absent motion direction is a Story Atom
    # authoring wait, never a reserved item that fails inside execution.
    _v2_motion_prompt(package)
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
    "format_v2_provider_prose",
    "is_video_v2",
    "overlay_clip_plan_row",
    "owned_dialogue_from_package",
    "primary_dialogue_from_package",
    "speaker_voice_block",
    "v2_reference_order_block",
]
