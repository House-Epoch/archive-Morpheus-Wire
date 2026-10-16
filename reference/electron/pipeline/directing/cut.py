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
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise ValueError("The saved cut is unreadable; review it before planning media.") from exc
    moments = data.get("moments") if isinstance(data, dict) else None
    if not isinstance(moments, list) or not moments or any(not isinstance(m, str) or not m for m in moments):
        raise ValueError("The saved cut must contain an explicit nonempty list of moment IDs.")
    if len(set(moments)) != len(moments):
        raise ValueError("The saved cut repeats a moment; review its intended coverage.")
    return moments


def save_cut(project_dir: Path | str, moments: Iterable[str], events: list[dict[str, Any]]) -> list[str]:
    """Keep the moments that exist, in story order. Raises if none do."""
    wanted = {str(m).strip() for m in moments if str(m).strip()}
    missing = wanted - {str(e.get("cid")) for e in events}
    if missing:
        raise ValueError("Some requested moments do not exist in the story: " + ", ".join(sorted(missing)))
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
    missing = keep - {str(e.get("cid")) for e in events}
    if missing:
        raise ValueError("The saved cut references removed moments; review the cut before rendering.")
    return [e for e in events if str(e.get("cid")) in keep]
