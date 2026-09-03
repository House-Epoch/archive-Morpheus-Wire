"""Where every authored spoken line stands: attached to a picture, owned by a clip, or lost.

Story Atom tags each performable line on exactly one chronicle event (wave 3's
closure obligation). Two later hops can lose it without any finding:

* the numeric frame budget lets ``scene_agent`` leave whole events unwrapped,
  and the speech tagged on them goes unwrapped too (live 2026-09-01: a six-line
  pier scene at a six-frame budget spoke two lines);
* the video acting plan must own every candidate line in a clip; a line that
  never reaches the candidate set is simply absent from ``dialogue_ownership``.

This module is a mechanical read of packaged truth, never an author. It names
the lines, says which hop lost each one, and lets the Studio show that at the
script and video gates instead of a green bill of health. It does not decide
what to do about a loss.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_UNPERFORMABLE_MODES = frozenset({"narration", "indirect", "implied"})


def _text(value: Any) -> str:
    return str(value or "").strip()


def _ids(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, (list, tuple)):
        out: list[str] = []
        for item in value:
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
            elif isinstance(item, dict):
                raw = item.get("cid") or item.get("dialogue_id") or item.get("dlg_id") or item.get("id")
                if isinstance(raw, str) and raw.strip():
                    out.append(raw.strip())
        return out
    return []


@dataclass(frozen=True)
class SpokenLine:
    """One performable line as Story Atom tagged it."""

    line_id: str
    parent_id: str
    speaker: str
    text: str
    chunk_index: int = 1
    chunk_count: int = 1
    order: tuple[int, int, int] = (0, 0, 0)


@dataclass
class DialogueCoverage:
    lines: list[SpokenLine] = field(default_factory=list)
    attached_to_frames: set[str] = field(default_factory=set)
    owned_by_clips: set[str] | None = None
    frame_by_line: dict[str, str] = field(default_factory=dict)
    clip_by_line: dict[str, str] = field(default_factory=dict)
    # line id -> the scene whose chronological span will carry it into a clip
    # (Story Atom's budget carry, read from scene events and lane order).
    scene_carry_by_line: dict[str, str] = field(default_factory=dict)

    @property
    def authored(self) -> int:
        return len(self.lines)

    def missing_after_frames(self) -> list[SpokenLine]:
        return [
            line
            for line in self.lines
            if line.line_id not in self.attached_to_frames and line.line_id not in self.scene_carry_by_line
        ]

    def pending_carry(self) -> list[SpokenLine]:
        """Lines no picture delivers whose scene span will carry them into its clips."""
        return [
            line
            for line in self.lines
            if line.line_id not in self.attached_to_frames and line.line_id in self.scene_carry_by_line
        ]

    def missing_after_clips(self) -> list[SpokenLine]:
        if self.owned_by_clips is None:
            return []
        return [line for line in self.lines if line.line_id not in self.owned_by_clips]

    def carried_by_clips(self) -> list[SpokenLine]:
        """Lines no picture delivers that a clip still speaks (an off-screen carry)."""
        if self.owned_by_clips is None:
            return []
        return [
            line
            for line in self.lines
            if line.line_id in self.owned_by_clips and line.line_id not in self.attached_to_frames
        ]

    def as_report(self) -> dict[str, Any]:
        """The shape the Studio reads: counts, the lost lines, and prose losses."""
        clips_known = self.owned_by_clips is not None
        missing = self.missing_after_clips() if clips_known else self.missing_after_frames()
        stage = "clips" if clips_known else "frames"
        losses: list[str] = []
        for line in missing:
            where = "no clip speaks it" if clips_known else "no frame delivers it"
            losses.append(f"lost: {line.speaker}: \"{line.text}\" ({line.line_id}; {where})")
        carried = self.carried_by_clips() if clips_known else self.pending_carry()
        spoken = (
            len([line for line in self.lines if line.line_id in (self.owned_by_clips or set())])
            if clips_known
            else len([line for line in self.lines if line.line_id in self.attached_to_frames])
        )
        return {
            "authored": self.authored,
            "spoken": spoken,
            "lost": len(losses),
            "losses": losses,
            "stage": stage,
            "phase": "video_generation" if clips_known else "frame_generation",
            "missing": [
                {
                    "id": line.line_id,
                    "parentId": line.parent_id,
                    "speaker": line.speaker,
                    "text": line.text,
                }
                for line in missing
            ],
            "carried": [
                {
                    "id": line.line_id,
                    "speaker": line.speaker,
                    "text": line.text,
                    "clipId": self.clip_by_line.get(line.line_id, ""),
                    "sceneId": self.scene_carry_by_line.get(line.line_id, ""),
                }
                for line in carried
            ],
            "frameByLine": dict(self.frame_by_line),
            "clipByLine": dict(self.clip_by_line),
        }


def _node_fields(node: dict[str, Any]) -> dict[str, Any]:
    fields = node.get("fields")
    return dict(fields) if isinstance(fields, dict) else {}


def spoken_lines(nodes: list[dict[str, Any]]) -> list[SpokenLine]:
    """Every performable line, in source order: ``spk_`` chunks, else ``dlg_``; plus ``dlgx_``.

    A ``dlgx_`` that ``rewords`` a source line supersedes that line's chunks,
    matching the vendor's own projection.
    """
    by_id = {_text(node.get("cid") or node.get("id")): node for node in nodes}
    superseded: set[str] = set()
    for cid, node in by_id.items():
        if cid.startswith("dlgx_"):
            for target in _ids(_node_fields(node).get("rewords")):
                superseded.add(target)
                for other in by_id:
                    if other.startswith(f"spk_{target}_"):
                        superseded.add(other)

    def performable(fields: dict[str, Any]) -> bool:
        speaker = _text(fields.get("speaker") or fields.get("speaker_id"))
        mode = _text(fields.get("mode")).lower()
        return bool(speaker) and mode not in _UNPERFORMABLE_MODES

    lines: list[SpokenLine] = []
    parents_with_chunks: set[str] = set()
    for cid, node in by_id.items():
        if not cid.startswith("spk_") or cid in superseded:
            continue
        fields = _node_fields(node)
        parent = _text(fields.get("parent"))
        parent_fields = _node_fields(by_id.get(parent, {})) if parent else {}
        if parent in superseded or not performable(parent_fields or fields):
            continue
        parents_with_chunks.add(parent)
        extent = parent_fields.get("extent") if isinstance(parent_fields.get("extent"), list) else [0]
        try:
            row = int(extent[0])
        except (TypeError, ValueError):
            row = 0
        chunk = fields.get("chunk_index") if isinstance(fields.get("chunk_index"), int) else 1
        count = fields.get("chunk_count") if isinstance(fields.get("chunk_count"), int) else 1
        lines.append(
            SpokenLine(
                line_id=cid,
                parent_id=parent or cid,
                speaker=_text(fields.get("speaker") or parent_fields.get("speaker")),
                text=_text(fields.get("text") or parent_fields.get("line") or parent_fields.get("text")),
                chunk_index=chunk,
                chunk_count=count,
                order=(row, chunk, 0),
            )
        )
    for cid, node in by_id.items():
        if cid.startswith("dlg_") and cid not in parents_with_chunks and cid not in superseded:
            fields = _node_fields(node)
            if not performable(fields):
                continue
            extent = fields.get("extent") if isinstance(fields.get("extent"), list) else [0]
            try:
                row = int(extent[0])
            except (TypeError, ValueError):
                row = 0
            lines.append(
                SpokenLine(
                    line_id=cid,
                    parent_id=cid,
                    speaker=_text(fields.get("speaker")),
                    text=_text(fields.get("line") or fields.get("text")),
                    order=(row, 1, 0),
                )
            )
        elif cid.startswith("dlgx_"):
            fields = _node_fields(node)
            if not performable(fields):
                continue
            seq = fields.get("seq") if isinstance(fields.get("seq"), int) else 0
            lines.append(
                SpokenLine(
                    line_id=cid,
                    parent_id=cid,
                    speaker=_text(fields.get("speaker")),
                    text=_text(fields.get("text") or fields.get("line")),
                    order=(10**6 + seq, 1, 0),
                )
            )
    lines.sort(key=lambda line: (line.order, line.line_id))
    return lines


def _frame_delivered_ids(frame: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> list[str]:
    """Lines a picture delivers: its own field, its event's field, and cited events."""
    fields = _node_fields(frame)
    found = _ids(fields.get("dialogue")) + _ids(fields.get("dialogue_ids"))
    cited: list[str] = []
    for key in ("evt_id", "chr_id", "chr_ids"):
        cited.extend(_ids(fields.get(key)))
    for edge in fields.get("edges") or []:
        if isinstance(edge, dict) and _text(edge.get("type")) in {"", "cites", "depicts", "delivers"}:
            cited.append(_text(edge.get("to")))
    for cid in cited:
        if cid.startswith(("spk_", "dlg_", "dlgx_")):
            found.append(cid)
            continue
        target = by_id.get(cid)
        if target is not None and cid.startswith(("evt_", "chr_", "beat_", "panel_")):
            target_fields = _node_fields(target)
            found.extend(_ids(target_fields.get("dialogue")) + _ids(target_fields.get("dialogue_ids")))
    return found


def _expand_to_lines(ids: list[str], lines: list[SpokenLine]) -> set[str]:
    """Map dlg_/spk_/dlgx_ references onto the performable line ids."""
    known = {line.line_id for line in lines}
    by_parent: dict[str, list[str]] = {}
    for line in lines:
        by_parent.setdefault(line.parent_id, []).append(line.line_id)
    out: set[str] = set()
    for cid in ids:
        if cid in known:
            out.add(cid)
        for child in by_parent.get(cid, []):
            out.add(child)
    return out


def _scene_span_carry(by_id: dict[str, dict[str, Any]]) -> dict[str, str]:
    """``chr_`` id -> the scene whose chronological span carries that unwrapped event.

    The same rule Story Atom applies when it packages a container
    (``video_contract.unwrapped_chrono_ids_in_span``), read here from the
    packaged graph so the script gate can say which unpictured lines the
    clips will still speak: per lane, the unwrapped run between a scene's
    first and last cited event, the run after its last citation up to the
    next wrapped event, and for the first wrapping scene in a lane the run
    before its first citation. Events without a lane order cannot be placed.
    """
    lanes: dict[str, list[tuple[int, str]]] = {}
    for cid, node in by_id.items():
        if not cid.startswith("chr_"):
            continue
        fields = _node_fields(node)
        lane = _text(fields.get("lane")) or "lane"
        seq = fields.get("lane_seq")
        if not isinstance(seq, int) or isinstance(seq, bool):
            continue
        lanes.setdefault(lane, []).append((seq, cid))
    ordered_lanes = {lane: [cid for _seq, cid in sorted(rows)] for lane, rows in lanes.items()}
    scenes: list[tuple[str, set[str]]] = []
    for cid, node in by_id.items():
        if cid.startswith(("scene_", "page_", "seq_")):
            cited = set(_ids(_node_fields(node).get("events")) + _ids(_node_fields(node).get("chr_ids")))
            if cited:
                scenes.append((cid, cited))
    wrapped = set().union(*(cited for _cid, cited in scenes)) if scenes else set()
    out: dict[str, str] = {}
    # Scene may have named what it carries (carried_chr_ids); that authored
    # list leads, and the lane walk below only adds what it did not name.
    for scene_id, _cited in scenes:
        fields = _node_fields(by_id.get(scene_id, {}))
        for cid in _ids(fields.get("carried_chr_ids")):
            if cid.startswith("chr_") and cid not in wrapped:
                out.setdefault(cid, scene_id)
    for scene_id, cited in scenes:
        for ordered in ordered_lanes.values():
            positions = [index for index, cid in enumerate(ordered) if cid in cited]
            if not positions:
                continue
            first, last = min(positions), max(positions)
            end = last
            while end + 1 < len(ordered) and ordered[end + 1] not in wrapped:
                end += 1
            start = 0 if not any(ordered[index] in wrapped for index in range(first)) else first
            for cid in ordered[start : end + 1]:
                if cid not in wrapped:
                    out.setdefault(cid, scene_id)
    return out


def coverage_from_graph(
    nodes: list[dict[str, Any]],
    *,
    clip_packages: list[dict[str, Any]] | None = None,
) -> DialogueCoverage:
    lines = spoken_lines(nodes)
    by_id = {_text(node.get("cid") or node.get("id")): node for node in nodes}
    coverage = DialogueCoverage(lines=lines)
    for cid, node in by_id.items():
        if not cid.startswith(("frame_", "panel_")):
            continue
        for line_id in _expand_to_lines(_frame_delivered_ids(node, by_id), lines):
            coverage.attached_to_frames.add(line_id)
            coverage.frame_by_line.setdefault(line_id, cid)
    carry = _scene_span_carry(by_id)
    if carry:
        for cid, scene_id in carry.items():
            fields = _node_fields(by_id.get(cid, {}))
            for line_id in _expand_to_lines(_ids(fields.get("dialogue")) + _ids(fields.get("dialogue_ids")), lines):
                if line_id not in coverage.attached_to_frames:
                    coverage.scene_carry_by_line.setdefault(line_id, scene_id)
    if clip_packages is not None:
        owned: set[str] = set()
        for package in clip_packages:
            if not isinstance(package, dict) or _text(package.get("package_kind")) != "clip":
                continue
            clip_id = _text(package.get("clip_id") or package.get("package_id"))
            rows: list[Any] = []
            acting = package.get("acting")
            if isinstance(acting, dict):
                rows.extend(acting.get("dialogue") or [])
            extension = package.get("extension")
            if isinstance(extension, dict):
                rows.extend(extension.get("dialogue") or [])
            rows.extend(package.get("dialogue_ids") or [])
            for line_id in _expand_to_lines(_ids(rows), lines):
                owned.add(line_id)
                coverage.clip_by_line.setdefault(line_id, clip_id)
        coverage.owned_by_clips = owned
    return coverage


def coverage_for_project(project_dir: Path | str) -> DialogueCoverage | None:
    """Read the packaged graph (and clip packages when authored) for one project."""
    from pipeline.storyatom.graph_handle import open_story_atom_graph

    try:
        sa = open_story_atom_graph(project_dir)
    except Exception:  # noqa: BLE001 - a project without a Story Atom graph has no coverage
        return None
    nodes = [node for node in (sa.graph.get("nodes") or []) if isinstance(node, dict)]
    if not nodes:
        return None
    clip_packages: list[dict[str, Any]] | None = None
    try:
        from pipeline.storyatom.packages import PackageRegistry, packages_available

        if packages_available(Path(project_dir)):
            registry = PackageRegistry.load(Path(project_dir))
            records = registry.of_kind("clip")
            if records:
                clip_packages = [dict(record.package) for record in records]
    except Exception:  # noqa: BLE001 - clip packaging is optional evidence
        clip_packages = None
    return coverage_from_graph(nodes, clip_packages=clip_packages)


__all__ = [
    "DialogueCoverage",
    "SpokenLine",
    "coverage_for_project",
    "coverage_from_graph",
    "spoken_lines",
]
