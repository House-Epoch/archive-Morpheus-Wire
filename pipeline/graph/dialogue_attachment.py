"""G-M1 — Beat owns dialogue text; Frame holds audible dialogue_ids only.

Phase 5 image gen must not require dialogue strings on FrameNode.
Phase 6 video may resolve ``frame.dialogue_ids`` against beat ``dialogue_lines``.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence


def normalize_dialogue_line(raw: Mapping[str, Any] | str, *, index: int = 0) -> dict[str, Any]:
    """Normalize a beat dialogue_lines entry to a stable dict."""
    if isinstance(raw, str):
        text = raw.strip()
        return {
            "dialogue_id": f"dlg_{index + 1:03d}",
            "cast_id": "",
            "speaker": "",
            "text": text,
            "tone": "",
        }
    data = dict(raw or {})
    text = str(
        data.get("text")
        or data.get("line")
        or data.get("gist")
        or data.get("raw_line")
        or ""
    ).strip()
    dialogue_id = str(
        data.get("dialogue_id")
        or data.get("id")
        or data.get("text_coordinate")
        or f"dlg_{index + 1:03d}"
    ).strip()
    return {
        "dialogue_id": dialogue_id,
        "cast_id": str(data.get("cast_id") or data.get("speaker_id") or "").strip(),
        "speaker": str(
            data.get("speaker") or data.get("speaker_tag") or data.get("name") or ""
        ).strip(),
        "text": text,
        "tone": str(data.get("tone") or data.get("tone_delivery") or "").strip(),
    }


def set_beat_dialogue_lines(beat: Any, lines: Sequence[Any]) -> list[dict[str, Any]]:
    """Write normalized dialogue_lines onto a beat node/dict. Returns lines."""
    normalized = [
        normalize_dialogue_line(line if isinstance(line, Mapping) else {"text": line}, index=i)
        for i, line in enumerate(lines or [])
    ]
    # ensure unique dialogue_ids
    seen: set[str] = set()
    for i, line in enumerate(normalized):
        did = line["dialogue_id"]
        if not did or did in seen:
            base = did or f"dlg_{i + 1:03d}"
            n = 2
            candidate = base
            while candidate in seen:
                candidate = f"{base}_{n}"
                n += 1
            line["dialogue_id"] = candidate
        seen.add(line["dialogue_id"])
    if hasattr(beat, "dialogue_lines"):
        beat.dialogue_lines = normalized
        if hasattr(beat, "has_dialogue"):
            beat.has_dialogue = bool(normalized) or bool(getattr(beat, "has_dialogue", False))
        if hasattr(beat, "dialogue_gist") and not getattr(beat, "dialogue_gist", ""):
            # One-line gist from first two lines if empty
            bits = [ln["text"] for ln in normalized if ln.get("text")][:2]
            if bits:
                beat.dialogue_gist = " / ".join(bits)
    elif isinstance(beat, dict):
        beat["dialogue_lines"] = normalized
        beat["has_dialogue"] = bool(normalized) or bool(beat.get("has_dialogue"))
    return normalized


def attach_dialogue_ids_to_frame(
    frame: Any,
    dialogue_ids: Sequence[str],
    *,
    clear_embedded_text: bool = False,
) -> list[str]:
    """Set frame.dialogue_ids (audible span). Optionally clear embedded dialogue text.

    G-M1: frames list ids only for J/L cuts; text remains on the beat.
    """
    ids = [str(d).strip() for d in (dialogue_ids or []) if str(d).strip()]
    # dedupe preserve order
    seen: set[str] = set()
    ordered: list[str] = []
    for did in ids:
        if did not in seen:
            seen.add(did)
            ordered.append(did)
    if hasattr(frame, "dialogue_ids"):
        frame.dialogue_ids = ordered
        if hasattr(frame, "is_dialogue"):
            frame.is_dialogue = bool(ordered)
        if clear_embedded_text and hasattr(frame, "dialogue"):
            frame.dialogue = []
    elif isinstance(frame, dict):
        frame["dialogue_ids"] = ordered
        frame["is_dialogue"] = bool(ordered)
        if clear_embedded_text:
            frame["dialogue"] = []
    return ordered


def phase5_image_requires_frame_dialogue_text() -> bool:
    """Always False — Phase 5 stills ignore dialogue strings (G-M1 confirm)."""
    return False


def resolve_dialogue_lines_for_frame(
    *,
    dialogue_ids: Sequence[str],
    beat_lines: Sequence[Mapping[str, Any]] | None = None,
    beats: Sequence[Any] | None = None,
) -> list[dict[str, Any]]:
    """Resolve frame dialogue_ids to full lines from beat inventory.

    Used by Phase 6 video / audio path. Missing ids are skipped (not invented).
    """
    catalog: dict[str, dict[str, Any]] = {}
    if beat_lines:
        for i, raw in enumerate(beat_lines):
            line = normalize_dialogue_line(raw, index=i)
            catalog[line["dialogue_id"]] = line
    for beat in beats or []:
        lines = getattr(beat, "dialogue_lines", None)
        if lines is None and isinstance(beat, Mapping):
            lines = beat.get("dialogue_lines")
        for i, raw in enumerate(lines or []):
            line = normalize_dialogue_line(raw, index=i)
            catalog.setdefault(line["dialogue_id"], line)

    out: list[dict[str, Any]] = []
    for did in dialogue_ids or []:
        key = str(did).strip()
        if key in catalog:
            out.append(dict(catalog[key]))
    return out


def hero_frames_for_video(frames: Sequence[Any]) -> list[Any]:
    """G-M2 helper: default video uses hero cameras only (rank 1 / is_hero)."""
    selected: list[Any] = []
    for frame in frames or []:
        include = getattr(frame, "include_in_video", None)
        if include is None and isinstance(frame, Mapping):
            include = frame.get("include_in_video", True)
        if include is False:
            continue
        is_hero = getattr(frame, "is_hero_camera", None)
        if is_hero is None and isinstance(frame, Mapping):
            is_hero = frame.get("is_hero_camera")
        rank = getattr(frame, "rank", None)
        if rank is None and isinstance(frame, Mapping):
            rank = frame.get("rank", frame.get("camera_rank", 1))
        try:
            rank_i = int(rank if rank is not None else 1)
        except (TypeError, ValueError):
            rank_i = 1
        if is_hero is False and rank_i != 1:
            continue
        if is_hero is False:
            continue
        # Default: include rank 1 / hero
        if is_hero is True or rank_i == 1 or is_hero is None:
            selected.append(frame)
    return selected


def configure_camera_rank(
    frame: Any,
    *,
    rank: int = 1,
    is_hero: Optional[bool] = None,
    include_in_video: Optional[bool] = None,
) -> None:
    """Set G-M2 multi-cam fields on a FrameNode/dict."""
    hero = True if is_hero is None else bool(is_hero)
    if is_hero is None:
        hero = int(rank) == 1
    inc = True if include_in_video is None else bool(include_in_video)
    if include_in_video is None and not hero:
        inc = False
    if hasattr(frame, "rank"):
        frame.rank = int(rank)
        frame.is_hero_camera = hero
        frame.include_in_video = inc
    elif isinstance(frame, dict):
        frame["rank"] = int(rank)
        frame["is_hero_camera"] = hero
        frame["include_in_video"] = inc
    # Prefer write_frame when graph is attached later; this helper mutates the
    # registry FrameNode in place (callers pass graph.frames[id]).


__all__ = [
    "attach_dialogue_ids_to_frame",
    "configure_camera_rank",
    "hero_frames_for_video",
    "normalize_dialogue_line",
    "phase5_image_requires_frame_dialogue_text",
    "resolve_dialogue_lines_for_frame",
    "set_beat_dialogue_lines",
]
