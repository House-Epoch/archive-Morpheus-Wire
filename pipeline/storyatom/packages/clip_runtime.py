"""Owned clip facts from a Story Atom video package.

Duration, extension, and spoken lines are authored on the clip package.
Morpheus may validate and execute them; it must not invent a different cut.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ClipRuntimeSpec:
    clip_id: str
    frame_ids: tuple[str, ...]
    duration_s: int
    owned_dialogue: str
    extension_required: bool
    extension_duration_s: int
    extension_prompt: str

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


def _timeline_dialogue(package: dict[str, Any]) -> list[str]:
    timeline = package.get("timeline")
    if not isinstance(timeline, list):
        return []
    lines: list[str] = []
    seen: set[str] = set()
    for entry in timeline:
        if not isinstance(entry, dict):
            continue
        if _text(entry.get("kind")).lower() != "dialogue":
            continue
        spoken = _text(entry.get("text"))
        if not spoken:
            continue
        speaker = _text(entry.get("speaker"))
        line = f"{speaker}: {spoken}" if speaker else spoken
        key = line.casefold()
        if key in seen:
            continue
        seen.add(key)
        lines.append(line)
    return lines


def _prompt_dialogue(package: dict[str, Any]) -> list[str]:
    """Recover speaker-labelled lines from the authored prompt when timeline is empty."""
    body = _text(package.get("authored_prompt") or package.get("prompt"))
    if not body:
        return []
    stop_markers = ("speaker voice details", "audio fx")
    lines: list[str] = []
    seen: set[str] = set()
    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.casefold() in stop_markers:
            break
        if ":" not in line:
            continue
        speaker, spoken = line.split(":", 1)
        if not spoken.strip() or " " in speaker.strip() and not speaker.strip().startswith("cast_"):
            # Keep only explicit speaker labels, including canonical cast_ ids
            # and short display names such as "Ren".
            name = speaker.strip()
            if not name or len(name.split()) > 4:
                continue
        speaker_name = speaker.strip()
        spoken_text = spoken.strip()
        formatted = f"{speaker_name}: {spoken_text}"
        key = formatted.casefold()
        if key in seen:
            continue
        seen.add(key)
        lines.append(formatted)
    return lines


def owned_dialogue_from_package(package: dict[str, Any]) -> str:
    """Exact spoken performance this clip owns, in authored order."""
    lines = _timeline_dialogue(package)
    if lines:
        return "\n".join(lines)
    return "\n".join(_prompt_dialogue(package))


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
        package.get("extension_prompt") or package.get("authored_extension_prompt")
    )
    return ClipRuntimeSpec(
        clip_id=clip_id,
        frame_ids=frames,
        duration_s=duration_s,
        owned_dialogue=owned_dialogue_from_package(package),
        extension_required=extension_required,
        extension_duration_s=extension_duration_s,
        extension_prompt=extension_prompt,
    )


__all__ = [
    "ClipRuntimeSpec",
    "clip_runtime_spec",
    "owned_dialogue_from_package",
]
