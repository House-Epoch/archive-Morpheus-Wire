"""Owned clip facts from Story Atom video packages.

V2 is intentionally simple: Story Atom already serialized clip structure, exact
Acting dialogue, canonical voice cards, frame-anchor roles and Motion. Morpheus
only formats those facts for the media handler; it does not reopen the graph or
mine prose for semantic decisions.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

VIDEO_V2_SCHEMA = "storyatom.video_generation.v2"
_VOICE_FIELDS = ("pitch", "timbre", "tone", "delivery")
_VOICE_MARKERS = ("speaker voice details", "audio fx")

VIDEO_V2_PROVIDER_PRESET = """[VIDEO CONDITIONING INSTRUCTION]
Generate one continuous video clip.
Treat the first authored reference image as the exact visual condition at the first moment of the clip.
Treat later authored anchor images as ordered chronological visual destinations. Progress naturally toward their composition, subject state, blocking, framing, and visual relationships through continuous motion. Do not interpret later anchors as simultaneous reference images and do not restart the scene merely because another anchor is present.
Identity and state reference images establish canonical appearance only. They are not additional chronological moments in the clip.
Preserve character identity, wardrobe/state, props, location continuity, and authored spatial relationships.
Follow the supplied Story Atom Motion direction and Acting timeline as one coherent performance. Do not add, duplicate, paraphrase, or reassign dialogue."""


@dataclass(frozen=True, slots=True)
class ClipRuntimeSpec:
    clip_id: str
    frame_ids: tuple[str, ...]
    duration_s: int
    owned_dialogue: str
    extension_required: bool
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


def is_video_v2(package: dict[str, Any]) -> bool:
    return str(package.get("schema") or "").strip() == VIDEO_V2_SCHEMA


def _text(value: Any) -> str: return str(value or "").strip()

def _as_list(value: Any) -> list[Any]:
    if value is None: return []
    if isinstance(value, list): return list(value)
    if isinstance(value, tuple): return list(value)
    return [value]


def _int_in_window(value: Any, *, minimum: int, maximum: int, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int): raise RuntimeError(f"{label} must be an authored integer")
    if not minimum <= value <= maximum: raise RuntimeError(f"{label} {value} is outside Story Atom window {minimum}..{maximum}")
    return value


def _v2_records(package: dict[str, Any], segment: str) -> list[dict[str, Any]]:
    if segment == "primary":
        acting = package.get("acting") if isinstance(package.get("acting"), dict) else {}
        source = acting.get("dialogue")
    else:
        extension = package.get("extension") if isinstance(package.get("extension"), dict) else {}
        source = extension.get("dialogue")
    return [dict(row) for row in _as_list(source) if isinstance(row, dict)]


def _timeline_entries(package: dict[str, Any]) -> list[dict[str, Any]]:
    entries = [dict(row) for row in _as_list(package.get("timeline")) if isinstance(row, dict)]
    extension = package.get("extension")
    if isinstance(extension, dict): entries.extend(dict(row) for row in _as_list(extension.get("timeline")) if isinstance(row, dict))
    return entries


def _dialogue_records(package: dict[str, Any]) -> list[dict[str, Any]]:
    if is_video_v2(package): return [*_v2_records(package, "primary"), *_v2_records(package, "extension")]
    records: list[dict[str, Any]] = []; seen: set[str] = set()
    def add(speaker: str, spoken: str, dialogue_id: str = "") -> None:
        spoken_text = _text(spoken)
        if not spoken_text: return
        key = f"{_text(speaker).casefold()}|{spoken_text.casefold()}"
        if key in seen: return
        seen.add(key); records.append({"dialogue_id": _text(dialogue_id), "speaker_id": _text(speaker), "text": spoken_text})
    for entry in _timeline_entries(package):
        if _text(entry.get("kind")).lower() == "dialogue": add(_text(entry.get("speaker")), _text(entry.get("text")), _text(entry.get("dialogue_id")))
    for entry in _as_list(package.get("dialogue")):
        if isinstance(entry, dict): add(_text(entry.get("speaker")), _text(entry.get("text") or entry.get("line")), _text(entry.get("id") or entry.get("dialogue_id")))
    return records


def _record_id(row: dict[str, Any]) -> str: return _text(row.get("dialogue_id") or row.get("id"))
def _record_speaker(row: dict[str, Any]) -> str: return _text(row.get("speaker_id") or row.get("speaker"))


def _format_records(records: list[dict[str, Any]]) -> str:
    """Exact spoken lines only; timing/delivery travel in a separate v2 block."""
    lines: list[str] = []
    for row in records:
        text = _text(row.get("text") or row.get("line")); speaker = _record_speaker(row)
        if not text: continue
        lines.append(f"{speaker}: {text}" if speaker else text)
    return "\n".join(lines)


def owned_dialogue_from_package(package: dict[str, Any]) -> str:
    return _format_records(_dialogue_records(package))


def primary_dialogue_from_package(package: dict[str, Any]) -> str:
    records = _v2_records(package, "primary") if is_video_v2(package) else _dialogue_records(package)
    return _format_records(records)


def extension_dialogue_from_package(package: dict[str, Any]) -> str:
    return _format_records(_v2_records(package, "extension")) if is_video_v2(package) else ""


def acting_timeline_block(package: dict[str, Any], *, segment: str = "primary") -> str:
    """Provider timing/delivery metadata keyed to Story Atom dialogue IDs, no words."""
    if not is_video_v2(package): return ""
    rows = _v2_records(package, segment)
    if not rows: return ""
    lines = [f"[ACTING TIMELINE — STORY ATOM {segment.upper()}]"]
    for row in rows:
        cid = _record_id(row); speaker = _record_speaker(row); delivery = _text(row.get("delivery"))
        start = row.get("start_s"); end = row.get("end_s")
        try: timing = f"{float(start):.2f}-{float(end):.2f}s"
        except (TypeError, ValueError): timing = "authored-time"
        meta = " | ".join(part for part in (timing, cid, speaker, delivery) if part)
        lines.append(meta)
        pause = row.get("pause_before_s"); reaction = row.get("reaction_after_s")
        if pause not in (None, ""): lines.append(f"  pause_before={pause}s")
        if reaction not in (None, ""): lines.append(f"  reaction_after={reaction}s")
        overlaps = [str(value) for value in _as_list(row.get("overlap_with")) if str(value or "")]
        if overlaps: lines.append("  overlap_with=" + ",".join(overlaps))
    return "\n".join(lines)


def _voice_cards(package: dict[str, Any]) -> list[dict[str, str]]:
    cards: list[dict[str, str]] = []; seen: set[str] = set()
    for row in _as_list(package.get("voices")):
        if not isinstance(row, dict): continue
        cast_id = _text(row.get("cast_id") or row.get("speaker"))
        if not cast_id or cast_id in seen: continue
        seen.add(cast_id); card = {"cast_id": cast_id}
        for key in _VOICE_FIELDS:
            value = _text(row.get(key))
            if value: card[key] = value
        age_id = _text(row.get("age_id"))
        if age_id: card["age_id"] = age_id
        cards.append(card)
    return cards


def speaker_voice_block(package: dict[str, Any]) -> str:
    speakers = {_record_speaker(row) for row in _dialogue_records(package) if _record_speaker(row)}
    lines: list[str] = []
    for card in _voice_cards(package):
        cast_id = card.get("cast_id") or ""
        if speakers and cast_id not in speakers: continue
        available = [f"{key} {card[key]}" for key in _VOICE_FIELDS if card.get(key)]
        if available: lines.append(f"{cast_id}: " + "; ".join(available))
    return "\n".join(lines)


def v2_reference_order_block(package: dict[str, Any]) -> str:
    if not is_video_v2(package): return ""
    frames = [row for row in _as_list(package.get("frames")) if isinstance(row, dict)]
    if not frames: return ""
    lines = ["[REFERENCE IMAGE ORDER — STORY ATOM AUTHORITY]"]
    for index, row in enumerate(frames, start=1):
        frame_id = _text(row.get("frame_id")); role = _text(row.get("role")) or "anchor"
        lines.append(f"Reference image {index} = {role.upper()} `{frame_id}`.")
    lines.append("Any provider reference images after these authored anchors are identity/state/prop/location conditioning only; they are not additional chronological moments.")
    return "\n".join(lines)


def _v2_motion_prompt(package: dict[str, Any]) -> str:
    motion = package.get("motion") if isinstance(package.get("motion"), dict) else {}
    direction = _text(motion.get("direction"))
    parts = [VIDEO_V2_PROVIDER_PRESET, v2_reference_order_block(package), acting_timeline_block(package, segment="primary"), "[MOTION / VISIBLE PERFORMANCE]", direction]
    voices = speaker_voice_block(package)
    if voices: parts.extend(["[SPEAKER VOICE DETAILS — STORY ATOM]", voices])
    return "\n\n".join(part for part in parts if part).strip() + "\n"


def _v2_extension_prompt(package: dict[str, Any]) -> str:
    extension = package.get("extension") if isinstance(package.get("extension"), dict) else {}
    direction = _text(extension.get("motion_direction")); dialogue = extension_dialogue_from_package(package)
    parts = [VIDEO_V2_PROVIDER_PRESET, acting_timeline_block(package, segment="extension"), "[CONTINUATION MOTION / VISIBLE PERFORMANCE]", direction]
    voices = speaker_voice_block(package)
    if voices: parts.extend(["[SPEAKER VOICE DETAILS — STORY ATOM]", voices])
    if dialogue: parts.extend(["[DIALOGUE / SPOKEN PERFORMANCE — EXTENSION ONLY]", dialogue])
    return "\n\n".join(part for part in parts if part).strip()


def _looks_like_dialogue_line(line: str, *, speakers: set[str] | None = None) -> bool:
    if ":" not in line: return False
    speaker, spoken = line.split(":", 1); name = speaker.strip()
    if not spoken.strip() or not name or len(name.split()) > 4 or name.lower().startswith("t="): return False
    compact = name.replace("_", "").replace(" ", "")
    if compact.isupper(): return False
    if name.startswith("cast_"): return True
    known = {item.casefold() for item in (speakers or set()) if item}; return bool(known and name.casefold() in known)


def _filter_authored_voice(block: str, speakers: set[str]) -> str:
    known = {item.casefold() for item in speakers if item}; kept: list[str] = []; filtering = True
    for raw in block.splitlines():
        stripped = raw.strip(); lowered = stripped.casefold()
        if lowered.startswith("audio fx"): filtering = False; kept.append(raw.rstrip()); continue
        if lowered.startswith("speaker voice details"): kept.append(raw.rstrip()); continue
        if filtering and ":" in stripped:
            label = stripped.split(":",1)[0].strip()
            if not known or label.casefold() not in known: continue
        elif filtering and stripped and not known: continue
        kept.append(raw.rstrip())
    return "\n".join(line for line in kept if line.strip()).strip()


def clip_owned_prompt(package: dict[str, Any]) -> str:
    if is_video_v2(package): return _v2_motion_prompt(package)
    body = _text(package.get("prompt") or package.get("authored_prompt")); owned = {line.casefold() for line in owned_dialogue_from_package(package).splitlines() if line.strip()}
    owned_spoken = {line.split(": ",1)[1].strip() if ": " in line else line for line in owned}
    head = body; authored_voice = ""; lower = body.casefold()
    for marker in _VOICE_MARKERS:
        idx = lower.find(marker)
        if idx >= 0: head = body[:idx].rstrip(); authored_voice = body[idx:].strip(); break
    speakers = {_record_speaker(row) for row in _dialogue_records(package) if _record_speaker(row)}
    if owned:
        kept: list[str] = []
        for raw in head.splitlines():
            stripped = raw.strip()
            if _looks_like_dialogue_line(stripped, speakers=speakers):
                speaker, spoken = stripped.split(":",1); formatted = f"{speaker.strip()}: {spoken.strip()}"
                if formatted.casefold() not in owned and spoken.strip().casefold() not in owned_spoken: continue
            kept.append(raw.rstrip())
        head = "\n".join(kept).rstrip()
    voices = speaker_voice_block(package); parts = [head] if head else []
    if voices: parts.extend(["Speaker Voice Details", voices])
    elif authored_voice:
        filtered = _filter_authored_voice(authored_voice, speakers)
        if filtered: parts.append(filtered)
    return "\n".join(parts).strip() + ("\n" if parts else "")


def _owned_dialogue_ids(package: dict[str, Any]) -> tuple[str, ...]:
    ids: list[str] = []
    for row in _dialogue_records(package):
        cid = _record_id(row)
        if cid and cid not in ids: ids.append(cid)
    for cid in _as_list(package.get("dialogue_ids")):
        token = _text(cid)
        if token and token not in ids: ids.append(token)
    return tuple(ids)


def clip_runtime_spec(package: dict[str, Any]) -> ClipRuntimeSpec:
    clip_id = _text(package.get("clip_id") or package.get("package_id"))
    if not clip_id: raise RuntimeError("clip package is missing clip_id")
    frames = tuple(dict.fromkeys(_text(item) for item in (package.get("frames_consumed") or package.get("frame_ids") or []) if _text(item)))
    if is_video_v2(package):
        authored_frames = tuple(_text(row.get("frame_id")) for row in _as_list(package.get("frames")) if isinstance(row, dict) and _text(row.get("frame_id")))
        if authored_frames and frames != authored_frames: raise RuntimeError("v2 frames_consumed does not exactly match Story Atom frames[] order")
    duration_s = _int_in_window(package.get("duration_s"), minimum=2, maximum=10, label="clip duration_s")
    extension = package.get("extension") if isinstance(package.get("extension"), dict) else {}
    extension_required = bool(extension.get("required")); extension_duration_s = 0
    if extension_required:
        extension_duration_s = _int_in_window(extension.get("budget_s") if is_video_v2(package) else extension.get("duration_s"), minimum=2, maximum=15, label="clip extension duration_s")
    extension_prompt = _v2_extension_prompt(package) if is_video_v2(package) and extension_required else _text(package.get("extension_prompt") or package.get("authored_extension_prompt"))
    records = _dialogue_records(package); speakers = tuple(dict.fromkeys(_record_speaker(row) for row in records if _record_speaker(row)))
    voices = tuple(_voice_cards(package))
    if is_video_v2(package) and speakers:
        voice_speakers = {card.get("cast_id") for card in voices if card.get("cast_id")}
        missing = [speaker for speaker in speakers if speaker.startswith("cast_") and speaker not in voice_speakers]
        if missing: raise RuntimeError("v2 package is missing Story Atom voice card(s) for: " + ", ".join(missing))
    primary_dialogue = primary_dialogue_from_package(package); extension_dialogue = extension_dialogue_from_package(package)
    return ClipRuntimeSpec(
        clip_id=clip_id, frame_ids=frames, duration_s=duration_s,
        owned_dialogue=owned_dialogue_from_package(package), extension_required=extension_required,
        extension_duration_s=extension_duration_s, extension_prompt=extension_prompt,
        speakers=speakers, voices=voices, dialogue_ids=_owned_dialogue_ids(package),
        primary_dialogue=primary_dialogue, extension_dialogue=extension_dialogue,
        schema=_text(package.get("schema")),
    )


def overlay_clip_plan_row(package: dict[str, Any], row: dict[str, Any] | None) -> dict[str, Any]:
    if is_video_v2(package): return package
    if not isinstance(row, dict): return package
    merged = dict(package)
    if not _timeline_entries(merged) and row.get("timeline"): merged["timeline"] = list(_as_list(row.get("timeline")))
    if not isinstance(merged.get("extension"), dict) and isinstance(row.get("extension"), dict): merged["extension"] = dict(row.get("extension") or {})
    elif isinstance(merged.get("extension"), dict) and isinstance(row.get("extension"), dict):
        ext = dict(merged["extension"]); plan_ext = row["extension"]
        if not ext.get("timeline") and plan_ext.get("timeline"): ext["timeline"] = list(_as_list(plan_ext.get("timeline")))
        merged["extension"] = ext
    if not _as_list(merged.get("voices")) and row.get("voices"): merged["voices"] = list(_as_list(row.get("voices")))
    if not _as_list(merged.get("dialogue")) and row.get("dialogue"): merged["dialogue"] = list(_as_list(row.get("dialogue")))
    if not _as_list(merged.get("speakers")) and row.get("speakers"): merged["speakers"] = list(_as_list(row.get("speakers")))
    if not _as_list(merged.get("frames_consumed")) and row.get("frame_ids"): merged["frames_consumed"] = list(_as_list(row.get("frame_ids")))
    return merged


__all__ = [
    "ClipRuntimeSpec", "VIDEO_V2_PROVIDER_PRESET", "VIDEO_V2_SCHEMA", "acting_timeline_block",
    "clip_owned_prompt", "clip_runtime_spec", "extension_dialogue_from_package", "is_video_v2",
    "overlay_clip_plan_row", "owned_dialogue_from_package", "primary_dialogue_from_package",
    "speaker_voice_block", "v2_reference_order_block",
]
