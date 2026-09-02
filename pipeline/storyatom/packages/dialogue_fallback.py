"""Lines the chronicle attaches to a clip's pictures that its package does not own.

Story Atom tags every spoken line on one chronicle event, the picture that
depicts that event carries the line, and the video package's acting rows are
supposed to own every line its pictures carry. When a package arrives with
fewer lines than its pictures deliver (an acting plan that dropped a row, an
older package authored before the carry existed), the film goes quiet on a
line the script has. This module reads the packaged graph, mechanically, and
returns those lines so the clip request can still speak them. It never
invents words, never re-times anything, and never removes what the package
owns; it appends authored text with its authored speaker, and the caller logs
that it did so.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from core.logging import log_event

LOGGER = logging.getLogger("morpheuswire.dialogue_fallback")

_SPOKEN_PREFIXES = ("spk_", "dlg_", "dlgx_")
_UNPERFORMABLE_MODES = frozenset({"narration", "indirect", "implied"})


@dataclass(frozen=True)
class GraphLine:
    line_id: str
    speaker_id: str
    speaker: str
    text: str

    def as_prompt_line(self) -> str:
        quote = self.text if self.text.startswith('"') else f'"{self.text}"'
        label = self.speaker or self.speaker_id
        return f"{label}: {quote}" if label else quote


def _text(value: Any) -> str:
    return str(value or "").strip()


def _owned_family(owned_ids: Iterable[str]) -> set[str]:
    """Owned ids plus their parents, so a chunk owned by id covers its dialogue."""
    family: set[str] = set()
    for raw in owned_ids:
        cid = _text(raw)
        if not cid:
            continue
        family.add(cid)
        if cid.startswith("spk_dlg_"):
            # spk_dlg_0001_0001 -> dlg_0001
            parts = cid.split("_")
            if len(parts) >= 3:
                family.add("_".join(parts[1:3]))
    return family


def graph_dialogue_gap(
    graph: Any,
    frame_ids: Iterable[str],
    owned_ids: Iterable[str],
) -> list[GraphLine]:
    """Authored lines on ``frame_ids`` that ``owned_ids`` does not cover, in picture order."""
    wanted = [_text(cid) for cid in frame_ids if _text(cid)]
    if not wanted:
        return []
    owned = _owned_family(owned_ids)
    by_id = {picture.cid: picture for picture in graph.pictures()}
    out: list[GraphLine] = []
    seen: set[str] = set()
    for frame_id in wanted:
        picture = by_id.get(frame_id)
        if picture is None:
            continue
        for line_id in picture.dialogue_ids:
            cid = _text(line_id)
            if not cid or cid in seen or not cid.startswith(_SPOKEN_PREFIXES):
                continue
            seen.add(cid)
            if cid in owned:
                continue
            parent = cid.split("_")
            if cid.startswith("spk_dlg_") and len(parent) >= 3 and "_".join(parent[1:3]) in owned:
                continue
            line = _graph_line(graph, cid)
            if line is not None:
                out.append(line)
    return out


def _fields(node: dict[str, Any] | None) -> dict[str, Any]:
    """The handle returns projected rows with fields at the top level; raw nodes nest them."""
    if not isinstance(node, dict):
        return {}
    nested = node.get("fields")
    if isinstance(nested, dict) and nested:
        return {**node, **nested}
    return dict(node)


def _graph_line(graph: Any, cid: str) -> GraphLine | None:
    fields = _fields(graph.node(cid))
    if not fields:
        return None
    text = _text(fields.get("text") or fields.get("line"))
    speaker_id = _text(fields.get("speaker") or fields.get("speaker_id"))
    mode = _text(fields.get("mode")).lower()
    parent_id = _text(fields.get("parent"))
    if parent_id:
        parent_fields = _fields(graph.node(parent_id))
        text = text or _text(parent_fields.get("line"))
        speaker_id = speaker_id or _text(parent_fields.get("speaker"))
        mode = mode or _text(parent_fields.get("mode")).lower()
    if not text or not speaker_id or mode in _UNPERFORMABLE_MODES:
        return None
    speaker = _text(_fields(graph.node(speaker_id)).get("name"))
    return GraphLine(line_id=cid, speaker_id=speaker_id, speaker=speaker, text=text)


def append_graph_lines(
    dialogue_text: str,
    lines: list[GraphLine],
    *,
    project_dir: Path | str,
    clip_id: str,
) -> str:
    """Return ``dialogue_text`` with the gap lines appended, and say so in the log."""
    if not lines:
        return dialogue_text
    log_event(
        LOGGER,
        logging.WARNING,
        "clip_dialogue_graph_fallback",
        project_id=Path(project_dir).name,
        clip_id=clip_id,
        line_ids=[line.line_id for line in lines],
        speakers=sorted({line.speaker_id for line in lines}),
        message=(
            f"{clip_id}: {len(lines)} authored line(s) on its pictures were not in the "
            "package's acting rows; appended from the graph so they are still spoken"
        ),
    )
    extra = "\n".join(line.as_prompt_line() for line in lines)
    base = str(dialogue_text or "").rstrip()
    return f"{base}\n{extra}" if base else extra


__all__ = ["GraphLine", "append_graph_lines", "graph_dialogue_gap"]
