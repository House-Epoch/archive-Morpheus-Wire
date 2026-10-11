"""The cut: which story moments get frames and video.

The world stage authors every chronology event; a trailer or a short piece
only needs a handful of them. The director chooses those moments, and the
frame and video directors render just that selection. With no cut saved,
every moment is rendered.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

CUT_FILE = Path("story") / "cut.json"


def read_cut(project_dir: Path | str) -> list[str] | None:
    path = Path(project_dir) / CUT_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    moments = data.get("moments") if isinstance(data, dict) else None
    return [str(m) for m in moments] if isinstance(moments, list) and moments else None


def save_cut(project_dir: Path | str, moments: Iterable[str], events: list[dict[str, Any]]) -> list[str]:
    """Keep the moments that exist, in story order. Raises if none do."""
    wanted = {str(m).strip() for m in moments if str(m).strip()}
    chosen = [str(e.get("cid")) for e in events if str(e.get("cid")) in wanted]
    if not chosen:
        raise ValueError("None of those moments exist in the story.")
    path = Path(project_dir) / CUT_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"moments": chosen}, indent=2) + "\n", encoding="utf-8")
    return chosen


def select_events(project_dir: Path | str, events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cut = read_cut(project_dir)
    if not cut:
        return list(events)
    keep = set(cut)
    return [e for e in events if str(e.get("cid")) in keep] or list(events)
