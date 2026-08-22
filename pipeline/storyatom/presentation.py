"""Read Story Atom outline and scripts packets without rewriting them.

Story Atom writes ``graph/outline_package.json`` after wave 3.5 and
``graph/scripts_package.json`` after wave 7. Those packets are the UI contract
for the outline tab/source and the script/frames gate. Morpheus only loads
what is already there.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pipeline.storyatom.v15_graph import find_sandbox_dir

LOGGER = logging.getLogger(__name__)

OUTLINE_FORMAT = "storyatom.outline_package.v1"
SCRIPTS_FORMAT = "storyatom.scripts_package.v1"
OUTLINE_RELPATH = "graph/outline_package.json"
SCRIPTS_RELPATH = "graph/scripts_package.json"


def _text(value: Any) -> str:
    return str(value or "").strip()


@dataclass(frozen=True)
class PresentationPacket:
    """One authored presentation packet Story Atom already wrote."""

    kind: str
    format: str
    wave: str
    path: str
    text: str
    payload: dict[str, Any]

    @property
    def available(self) -> bool:
        return bool(self.format and self.payload)


def _sandbox_graph_file(project_dir: Path | str, relpath: str) -> Path | None:
    sandbox = find_sandbox_dir(project_dir)
    if sandbox is None:
        return None
    path = sandbox / relpath
    try:
        if path.is_file():
            return path
    except OSError:
        return None
    return None


def _load_packet(
    project_dir: Path | str,
    *,
    kind: str,
    relpath: str,
    expected_format: str,
) -> PresentationPacket | None:
    path = _sandbox_graph_file(project_dir, relpath)
    if path is None:
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        LOGGER.warning("storyatom_%s_unreadable path=%s error=%s", kind, path, exc)
        return None
    if not isinstance(payload, dict):
        LOGGER.warning("storyatom_%s_invalid path=%s", kind, path)
        return None
    fmt = _text(payload.get("format"))
    if fmt and fmt != expected_format:
        LOGGER.warning(
            "storyatom_%s_format_unexpected path=%s format=%s expected=%s",
            kind,
            path,
            fmt,
            expected_format,
        )
    return PresentationPacket(
        kind=kind,
        format=fmt or expected_format,
        wave=_text(payload.get("wave")),
        path=path.as_posix(),
        text=str(payload.get("text") or ""),
        payload=payload,
    )


def load_outline_package(project_dir: Path | str) -> PresentationPacket | None:
    """Wave-3.5 outline packet, or None when Story Atom has not written it."""
    return _load_packet(
        project_dir,
        kind="outline",
        relpath=OUTLINE_RELPATH,
        expected_format=OUTLINE_FORMAT,
    )


def load_scripts_package(project_dir: Path | str) -> PresentationPacket | None:
    """Wave-7 scripts/frames packet, or None when Story Atom has not written it."""
    return _load_packet(
        project_dir,
        kind="scripts",
        relpath=SCRIPTS_RELPATH,
        expected_format=SCRIPTS_FORMAT,
    )


def overlay_outline_sockets(
    surface: dict[str, Any],
    packet: PresentationPacket | None,
) -> dict[str, Any]:
    """Fill outline synopsis sockets from the packet when Story Atom wrote them."""
    if packet is None or not packet.payload:
        return surface
    synopsis = next(
        (row for row in (packet.payload.get("synopsis") or []) if isinstance(row, dict)),
        None,
    )
    strings = synopsis.get("strings") if isinstance(synopsis, dict) else {}
    if not isinstance(strings, dict):
        strings = {}
    mapping = {
        "premise": "outline.synopsis.premise",
        "follows": "outline.synopsis.follows",
        "turns_on": "outline.synopsis.turnsOn",
        "changes": "outline.synopsis.changes",
        "costs": "outline.synopsis.costs",
        "ends_on": "outline.synopsis.endsOn",
        "not_this": "outline.synopsis.notThis",
    }
    values = dict(surface.get("values") or {})
    labels = dict(surface.get("labels") or {})
    unresolved = [
        item
        for item in (surface.get("unresolved") or [])
        if item not in mapping.values()
    ]
    filled = False
    for src, dest in mapping.items():
        text = _text(strings.get(src))
        if not text:
            continue
        values[dest] = text
        labels.setdefault(dest, dest.rsplit(".", 1)[-1])
        filled = True
    if not filled:
        return surface
    return {
        **surface,
        "values": values,
        "labels": labels,
        "unresolved": unresolved,
        "ready": True,
        "source": "outline_package",
    }


def packet_snapshot(packet: PresentationPacket | None) -> dict[str, Any] | None:
    """Studio-facing view of one packet. No reconstruction."""
    if packet is None:
        return None
    payload = packet.payload
    return {
        "format": packet.format,
        "wave": packet.wave,
        "path": packet.path,
        "text": packet.text,
        "available": True,
        "synopsis": payload.get("synopsis") if isinstance(payload.get("synopsis"), list) else [],
        "arcs": payload.get("arcs") if isinstance(payload.get("arcs"), list) else [],
        "events": payload.get("events") if isinstance(payload.get("events"), list) else [],
        "containers": payload.get("containers") if isinstance(payload.get("containers"), list) else [],
        "orphans": payload.get("orphans") if isinstance(payload.get("orphans"), list) else [],
        "gaps": _collect_gaps(payload),
    }


def _collect_gaps(payload: dict[str, Any]) -> list[dict[str, Any]]:
    gaps: list[dict[str, Any]] = []
    for event in payload.get("events") or []:
        if isinstance(event, dict):
            gaps.extend(row for row in (event.get("gaps") or []) if isinstance(row, dict))
    for container in payload.get("containers") or []:
        if not isinstance(container, dict):
            continue
        gaps.extend(row for row in (container.get("gaps") or []) if isinstance(row, dict))
        for frame in container.get("frames") or []:
            if isinstance(frame, dict):
                gaps.extend(row for row in (frame.get("gaps") or []) if isinstance(row, dict))
    for frame in payload.get("orphans") or []:
        if isinstance(frame, dict):
            gaps.extend(row for row in (frame.get("gaps") or []) if isinstance(row, dict))
    return gaps


__all__ = [
    "OUTLINE_FORMAT",
    "OUTLINE_RELPATH",
    "PresentationPacket",
    "SCRIPTS_FORMAT",
    "SCRIPTS_RELPATH",
    "load_outline_package",
    "load_scripts_package",
    "overlay_outline_sockets",
    "packet_snapshot",
]
