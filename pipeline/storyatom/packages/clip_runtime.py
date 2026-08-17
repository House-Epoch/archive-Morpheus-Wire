"""Owned clip facts from a Story Atom video package.

Duration, extension, spoken lines, input frames, and cast-state bindings are
authored on the clip package. Morpheus may validate and execute them; it must
not invent a different cut or copy another clip's dialogue onto this one.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


_VOICE_FIELDS = ("pitch", "timbre", "tone", "delivery")
_VOICE_MARKERS = ("speaker voice details", "audio fx")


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

    @property
    def primary_frame_id(self) -> str:
        return self.frame_ids[0] if self.frame_ids else self.clip_id


def _text(value: Any) -> str:
    return str(value or "").strip()


def _int_in_window(value: Any, *, minimum: int, maximum: int, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise RuntimeError(f"{label} must be an authored integer")
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{label} {value} is outside Story Atom window {minimum}..{maximum}")
    return value


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return list(value)
    if isinstance(value, tuple):
        return list(value)
    return [value]


def _timeline_entries(package: dict[str, Any]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for source in (package.get("timeline"),):
        for entry in _as_list(source):
            if isinstance(entry, dict):
                entries.append(entry)
    extension = package.get("extension")
    if isinstance(extension, dict):
        for entry in _as_list(extension.get("timeline")):
            if isinstance(entry, dict):
                entries.append(entry)
    return entries


def _dialogue_records(package: dict[str, Any]) -> list[dict[str, str]]:
    """Exact spoken lines this clip owns, in authored order.

    Prefer the structured timeline / ``dialogue`` list. Never harvest every
    speaker line out of a scene-wide ``video_prompt`` — that is how one line
    was spoken on every clip in the container.
    """
    records: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(speaker: str, spoken: str, dialogue_id: str = "") -> None:
        spoken_text = _text(spoken)
        if not spoken_text:
            return
        key = f"{_text(speaker).casefold()}|{spoken_text.casefold()}"
        if key in seen:
            return
        seen.add(key)
        records.append(
            {
                "id": _text(dialogue_id),
                "speaker": _text(speaker),
                "text": spoken_text,
            }
        )

    for entry in _timeline_entries(package):
        if _text(entry.get("kind")).lower() != "dialogue":
            continue
        add(
            _text(entry.get("speaker")),
            _text(entry.get("text")),
            _text(entry.get("dialogue_id")),
        )

    for entry in _as_list(package.get("dialogue")):
        if not isinstance(entry, dict):
            continue
        add(
            _text(entry.get("speaker")),
            _text(entry.get("text") or entry.get("line")),
            _text(entry.get("id") or entry.get("dialogue_id")),
        )

    return records


def _owned_dialogue_ids(package: dict[str, Any]) -> tuple[str, ...]:
    ids: list[str] = []
    for record in _dialogue_records(package):
        cid = record.get("id") or ""
        if cid and cid not in ids:
            ids.append(cid)
    for cid in _as_list(package.get("dialogue_ids")):
        token = _text(cid)
        if token and token not in ids:
            ids.append(token)
    return tuple(ids)


def owned_dialogue_from_package(package: dict[str, Any]) -> str:
    """Exact spoken performance this clip owns, in authored order."""
    lines: list[str] = []
    for record in _dialogue_records(package):
        speaker = record["speaker"]
        spoken = record["text"]
        lines.append(f"{speaker}: {spoken}" if speaker else spoken)
    return "\n".join(lines)


def _voice_cards(package: dict[str, Any]) -> list[dict[str, str]]:
    cards: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in _as_list(package.get("voices")):
        if not isinstance(row, dict):
            continue
        cast_id = _text(row.get("cast_id") or row.get("speaker"))
        if not cast_id or cast_id in seen:
            continue
        seen.add(cast_id)
        card = {"cast_id": cast_id}
        for key in _VOICE_FIELDS:
            value = _text(row.get(key))
            if value:
                card[key] = value
        age_id = _text(row.get("age_id"))
        if age_id:
            card["age_id"] = age_id
        cards.append(card)
    return cards


def speaker_voice_block(package: dict[str, Any]) -> str:
    """Canonical voice identity for speakers this clip actually uses."""
    speakers = {
        _text(item)
        for item in (
            *_as_list(package.get("speakers")),
            *(record["speaker"] for record in _dialogue_records(package)),
        )
        if _text(item)
    }
    lines: list[str] = []
    for card in _voice_cards(package):
        cast_id = card.get("cast_id") or ""
        if speakers and cast_id not in speakers:
            continue
        missing = [key for key in _VOICE_FIELDS if not card.get(key)]
        if missing:
            continue
        lines.append(
            f"{cast_id}: " + "; ".join(f"{key} {card[key]}" for key in _VOICE_FIELDS)
        )
    return "\n".join(lines)


def _looks_like_dialogue_line(line: str, *, speakers: set[str] | None = None) -> bool:
    """True only for speaker-labelled spoken lines, not prompt headers."""
    if ":" not in line:
        return False
    speaker, spoken = line.split(":", 1)
    if not spoken.strip():
        return False
    name = speaker.strip()
    if not name or len(name.split()) > 4:
        return False
    if name.lower().startswith("t="):
        return False
    compact = name.replace("_", "").replace(" ", "")
    if compact.isupper():
        return False
    if name.startswith("cast_"):
        return True
    known = {item.casefold() for item in (speakers or set()) if item}
    if known and name.casefold() in known:
        return True
    return False


def _filter_authored_voice(block: str, speakers: set[str]) -> str:
    """Keep only this clip's legacy voice cards; preserve non-voice audio FX.

    Old opener prompts could carry a scene-wide ``Speaker Voice Details`` tail.
    If structured voice cards are unavailable, that tail is compatibility data,
    not authority. Filter its speaker-labelled rows against the clip-owned
    speaker set instead of restoring sibling voice identities wholesale.
    """
    known = {item.casefold() for item in speakers if item}
    kept: list[str] = []
    filtering_voice_cards = True
    for raw in block.splitlines():
        stripped = raw.strip()
        lowered = stripped.casefold()
        if lowered.startswith("audio fx"):
            filtering_voice_cards = False
            kept.append(raw.rstrip())
            continue
        if lowered.startswith("speaker voice details"):
            kept.append(raw.rstrip())
            continue
        if filtering_voice_cards and ":" in stripped:
            label = stripped.split(":", 1)[0].strip()
            if not known or label.casefold() not in known:
                continue
        elif filtering_voice_cards and stripped and not known:
            # A silent clip owns no voice identity. Preserve only a later Audio
            # FX section, not free-form scene-wide voice prose.
            continue
        kept.append(raw.rstrip())
    return "\n".join(line for line in kept if line.strip()).strip()


def clip_owned_prompt(package: dict[str, Any]) -> str:
    """Provider prompt for this clip only: motion, owned lines, then voice."""
    body = _text(package.get("prompt") or package.get("authored_prompt"))
    owned = {
        line.casefold()
        for line in owned_dialogue_from_package(package).splitlines()
        if line.strip()
    }
    owned_spoken = set()
    for line in owned:
        if ": " in line:
            owned_spoken.add(line.split(": ", 1)[1].strip())
        else:
            owned_spoken.add(line)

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
        _text(item)
        for item in (
            *_as_list(package.get("speakers")),
            *(record["speaker"] for record in _dialogue_records(package)),
        )
        if _text(item)
    }
    if owned:
        kept: list[str] = []
        for raw in head.splitlines():
            line = raw.rstrip()
            stripped = line.strip()
            if _looks_like_dialogue_line(stripped, speakers=speakers):
                speaker, spoken = stripped.split(":", 1)
                formatted = f"{speaker.strip()}: {spoken.strip()}"
                if formatted.casefold() not in owned and spoken.strip().casefold() not in owned_spoken:
                    continue
            kept.append(line)
        head = "\n".join(kept).rstrip()

    voices = speaker_voice_block(package)
    parts = [part for part in (head,) if part]
    if voices:
        parts.append("Speaker Voice Details")
        parts.append(voices)
    elif authored_voice:
        filtered_voice = _filter_authored_voice(authored_voice, speakers)
        if filtered_voice:
            parts.append(filtered_voice)
    return "\n".join(parts).strip() + ("\n" if parts else "")


def clip_runtime_spec(package: dict[str, Any]) -> ClipRuntimeSpec:
    clip_id = _text(package.get("clip_id") or package.get("package_id"))
    if not clip_id:
        raise RuntimeError("clip package is missing clip_id")
    frames = tuple(
        dict.fromkeys(
            _text(item)
            for item in (package.get("frames_consumed") or package.get("frame_ids") or [])
            if _text(item)
        )
    )
    duration_s = _int_in_window(
        package.get("duration_s"),
        minimum=2,
        maximum=10,
        label="clip duration_s",
    )
    extension = package.get("extension")
    extension_required = isinstance(extension, dict) and bool(extension.get("required"))
    extension_duration_s = 0
    if extension_required:
        extension_duration_s = _int_in_window(
            extension.get("duration_s"),
            minimum=2,
            maximum=15,
            label="clip extension duration_s",
        )
    extension_prompt = _text(
        package.get("extension_prompt") or package.get("authored_extension_prompt"))
    records = _dialogue_records(package)
    speakers = tuple(
        dict.fromkeys(
            _text(item)
            for item in (
                *_as_list(package.get("speakers")),
                *(record["speaker"] for record in records),
            )
            if _text(item)
        )
    )
    return ClipRuntimeSpec(
        clip_id=clip_id,
        frame_ids=frames,
        duration_s=duration_s,
        owned_dialogue=owned_dialogue_from_package(package),
        extension_required=extension_required,
        extension_duration_s=extension_duration_s,
        extension_prompt=extension_prompt,
        speakers=speakers,
        voices=tuple(_voice_cards(package)),
        dialogue_ids=_owned_dialogue_ids(package),
    )


def overlay_clip_plan_row(package: dict[str, Any], row: dict[str, Any] | None) -> dict[str, Any]:
    """Merge missing clip-owned structure from the authored plan row.

    Older handoffs could drop ``timeline``, ``voices``, ``dialogue`` or
    ``speakers`` while the container plan retained them. Existing compiled
    values always win; the plan row only fills missing compatibility fields.
    """
    if not isinstance(row, dict):
        return package
    merged = dict(package)
    if not _timeline_entries(merged) and row.get("timeline"):
        merged["timeline"] = list(_as_list(row.get("timeline")))
    if not isinstance(merged.get("extension"), dict) and isinstance(row.get("extension"), dict):
        merged["extension"] = dict(row.get("extension") or {})
    elif isinstance(merged.get("extension"), dict) and isinstance(row.get("extension"), dict):
        ext = dict(merged["extension"])
        plan_ext = row["extension"]
        if not ext.get("timeline") and plan_ext.get("timeline"):
            ext["timeline"] = list(_as_list(plan_ext.get("timeline")))
        merged["extension"] = ext
    if not _as_list(merged.get("voices")) and row.get("voices"):
        merged["voices"] = list(_as_list(row.get("voices")))
    if not _as_list(merged.get("dialogue")) and row.get("dialogue"):
        merged["dialogue"] = list(_as_list(row.get("dialogue")))
    if not _as_list(merged.get("speakers")) and row.get("speakers"):
        merged["speakers"] = list(_as_list(row.get("speakers")))
    if not _as_list(merged.get("frames_consumed")) and row.get("frame_ids"):
        merged["frames_consumed"] = list(_as_list(row.get("frame_ids")))
    return merged


__all__ = [
    "ClipRuntimeSpec",
    "clip_owned_prompt",
    "clip_runtime_spec",
    "overlay_clip_plan_row",
    "owned_dialogue_from_package",
    "speaker_voice_block",
]
