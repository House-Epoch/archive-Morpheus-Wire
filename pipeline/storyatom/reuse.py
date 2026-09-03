"""Story Atom ``position.reuse`` — piggyback the last known matching moment.

Blocking emits this only when ≥75% of the *visible* picture matches an earlier
frame in the same chunk. Morpheus honors the tag by feeding that frame's
already-rendered still in as a sequential input. Below the gate, or with no
difference named, there is no tag — do not invent a previous-frame attach.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

REUSE_MIN_SAME = 50


def parse_reuse(position: Any) -> tuple[str, int, str]:
    """Return ``(of, same, difference)`` or empty when the gate fails."""
    if not isinstance(position, dict):
        return "", 0, ""
    raw = position.get("reuse")
    if not isinstance(raw, dict):
        return "", 0, ""
    of = str(raw.get("of") or raw.get("frame") or "").strip()
    try:
        same = int(raw.get("same") or 0)
    except (TypeError, ValueError):
        same = 0
    difference = str(raw.get("difference") or "").strip()
    if same < REUSE_MIN_SAME or not of or not difference:
        return "", 0, ""
    return of, same, difference


def resolve_reuse_frame(graph: Any, of: str) -> Any | None:
    """Find the MW frame that carries this Story Atom picture id."""
    wanted = str(of or "").strip()
    if not wanted:
        return None
    frames = list(getattr(graph, "frames", None) or [])
    for frame in frames:
        if str(getattr(frame, "frame_id", "") or "") == wanted:
            return frame
        if str(getattr(frame, "source_frame_id", "") or "") == wanted:
            return frame
    # Translate remaps ``frame_scene_0002_0005`` under a beat prefix. Accept a
    # suffix match so the SA cid still finds the row.
    for frame in frames:
        source = str(getattr(frame, "source_frame_id", "") or "")
        frame_id = str(getattr(frame, "frame_id", "") or "")
        if source.endswith(wanted) or frame_id.endswith(wanted):
            return frame
    return None


def reuse_image_rel(frame: Any, project_dir: Path) -> str:
    """Relative path to a composed still, if it is already on disk."""
    rel = str(getattr(frame, "image_artifact_id", "") or "").strip()
    candidates = [rel] if rel else []
    frame_id = str(getattr(frame, "frame_id", "") or "").strip()
    source_id = str(getattr(frame, "source_frame_id", "") or "").strip()
    for cid in (frame_id, source_id):
        if cid:
            candidates.append(f"frames/composed/{cid}_gen.png")
    seen: set[str] = set()
    for candidate in candidates:
        norm = Path(str(candidate).replace("\\", "/")).as_posix().lstrip("./")
        if not norm or norm in seen:
            continue
        seen.add(norm)
        path = project_dir / norm
        if path.is_file() and path.stat().st_size > 32:
            return norm
    return ""
