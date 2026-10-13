"""What the studio's showcase shows, read straight from a local project's files.

The director chat drives the pipeline; this is the read side: the brief, the
world with its reference images, every story moment with its frame and clip,
the audio tracks and the final cut. URLs point at the project's own files and
are served from verified project folders only.
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import fields as dataclass_fields
from pathlib import Path
from typing import Any

from pipeline.directing.cut import read_cut
from pipeline.directing.event_location import event_location_ids
from pipeline.directing.story_context import StoryContext, load_story_context
from pipeline.directing.story_nodes import variants
from pipeline.directing.story_text import entity_names, humanize

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
_GRAPH_TYPE_LABELS = {
    "syn": "Synopsis", "aes": "Aesthetic", "vis": "Visual register", "cul": "Culture",
    "spc": "Species", "cast": "Character", "age": "Age", "xtr": "Extra",
    "crd": "Crowd", "loc": "Location", "subloc": "Sublocation", "prop": "Prop",
    "mode": "Prop mode", "dlg": "Source dialogue", "dlgx": "Authored dialogue",
    "cho": "Choreography", "chr": "Chronicle moment", "lane": "Story lane",
    "rel": "Relation", "fac": "Faction", "nar": "Narrative", "ke": "Key event",
    "cfl": "Conflict", "thm": "Theme", "lore": "Lore", "arc": "Character arc",
    "vw": "Viewpoint", "mov": "Movement and action", "state": "Character state",
    "state_trigger": "State trigger",
}


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# A node's id prefix is its type; the two-part prefixes first.
_TWO_PART_TYPES = ("state_trigger",)


def _live_graph_nodes(root: Path, graph_path: Path | None) -> list[dict[str, Any]] | None:
    """Story Atom's graph read straight from its store while it writes (the JSON projection lands at the end).

    None when the persisted ``project_graph.json`` is at least as new as the store.
    """
    from pipeline.directing.story_nodes import _store, load_nodes

    store = _store(root)
    if store is None:
        return None
    wal = store.with_name(store.name + "-wal")
    stamp = max(store.stat().st_mtime, wal.stat().st_mtime if wal.is_file() else 0.0)
    if graph_path is not None and graph_path.is_file() and graph_path.stat().st_mtime >= stamp:
        return None
    out = []
    for cid, fields in load_nodes(root).items():
        tags = fields.get("tags") if isinstance(fields.get("tags"), dict) else {}
        node_type = next((t for t in _TWO_PART_TYPES if cid.startswith(t + "_")), cid.split("_", 1)[0])
        out.append({"cid": cid, "type": node_type, "wave": tags.get("wave"), "authored_by": tags.get("authored_by"),
                    "scope": tags.get("scope"),
                    "fields": {k: v for k, v in fields.items() if k not in ("tags", "edges", "cid")}})
    return out


def _authored_graph(root: Path) -> list[dict[str, Any]]:
    """Read Story Atom's persisted authored nodes through wave 3.5.

    The graph JSON is the existing project authority. This read model does not
    regenerate it from a vendor store or infer missing story facts.
    """
    from core.storyatom_paths import resolve_story_atom_graph_path

    graph_path = resolve_story_atom_graph_path(root)
    live = _live_graph_nodes(root, graph_path)
    graph = {"nodes": live} if live is not None else (_read_json(graph_path) if graph_path else None)
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    if not isinstance(nodes, list):
        return []

    out: list[dict[str, Any]] = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        raw_wave = node.get("wave")
        try:
            wave = float(raw_wave)
        except (TypeError, ValueError):
            continue
        if not 1 <= wave <= 3.5:
            continue
        fields = node.get("fields") if isinstance(node.get("fields"), dict) else {}
        cid = str(node.get("cid") or fields.get("cid") or "").strip()
        if not cid:
            continue
        node_type = str(node.get("type") or "node")
        display = node.get("display")
        title = display.strip() if isinstance(display, str) and display.strip() else next((
            fields[key].strip() for key in ("title", "name", "label", "line")
            if isinstance(fields.get(key), str) and fields[key].strip()
        ), _GRAPH_TYPE_LABELS.get(node_type, node_type.replace("_", " ").title()))
        out.append({
            "id": cid,
            "wave": str(raw_wave),
            "type": node_type,
            "title": title,
            "authoredBy": str(node.get("authored_by") or ""),
            "scope": node.get("scope"),
            "fields": fields,
            "body": str(node.get("body") or ""),
        })
    out.sort(key=lambda item: (float(item["wave"]), item["type"], item["id"]))
    return out


def _url(root: Path, rel: str | Path | None) -> str | None:
    """A cache-busting URL for a file inside the project, or None if it is not there."""
    if not rel:
        return None
    target = root / rel
    if not target.is_file() or target.stat().st_size == 0:
        return None
    return f"/api/projects/{root.name}/file/{Path(rel).as_posix()}?v={target.stat().st_mtime_ns}"


def _first(root: Path, *candidates: str | None) -> str | None:
    for rel in candidates:
        found = _url(root, rel)
        if found:
            return found
    return None


def _duration(path: Path) -> float | None:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                             capture_output=True, text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return round(float(out.stdout.strip()), 2)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _entities(root: Path, context: StoryContext, events: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    appears: dict[str, list[int]] = {}
    for index, event in enumerate(events, 1):
        ids = set(event.get("cast_ids") or []) | set(event.get("prop_ids") or []) | set(event_location_ids(context, event))
        for cid in ids:
            appears.setdefault(str(cid), []).append(index)

    def card(cid: str, info: dict[str, Any], kind: str, prefixes: tuple[str, ...], *legacy: str) -> dict[str, Any]:
        uploaded = bool(info.get("uploaded_base_identity"))
        image = _first(root, f"references/{kind}/{cid}.png", info.get("reference_image"), *legacy)
        return {
            "id": cid, "name": str(info.get("name") or cid), "description": str(info.get("description") or ""),
            "imageUrl": image, "source": "Your photo" if uploaded else ("Generated" if image else None),
            "moments": appears.get(cid, []),
            # Ages and wardrobe states, prop modes, places inside a place: each edited from the first image.
            "variants": [{"id": vid, "name": str(node.get("name") or node.get("band") or vid),
                          "imageUrl": _url(root, f"references/{kind}/{vid}.png")}
                         for prefix in prefixes for vid, node in variants(root, prefix, cid)],
        }

    return {
        # Older projects kept their plates in cast/, locations/ and props/; they still show.
        "cast": [card(cid, info, "cast", ("age_", "state_"), f"cast/composites/{cid}_ref.png") for cid, info in context.cast.items()],
        "locations": [{**card(cid, info, "locations", ("subloc_",), f"locations/variants/{cid}_north_eye.png"),
                       "tourUrl": _first(root, f"references/locations/{cid}_tour.png", f"locations/{cid}_grid.png")}
                      for cid, info in context.locations.items()],
        "props": [card(cid, info, "props", ("mode_",), f"props/generated/{cid}.png") for cid, info in context.props.items()],
    }


def _boards(root: Path) -> list[dict[str, Any]]:
    """Rendered Director Boards: the board, its six storyboard cells and its clip."""
    from pipeline.directing.director_boards import Board, Shot, clip_path

    out = []
    # Only the board specs (board_01.json), not the inspections saved beside them (board_01.inspection.json).
    for spec in sorted((root / "frames" / "director_boards").glob("board_*.json")):
        data = _read_json(spec)
        if not re.fullmatch(r"board_\d+", spec.stem) or not isinstance(data, dict):
            continue
        fields = {f.name for f in dataclass_fields(Board)}
        board = Board(**{**{k: v for k, v in data.items() if k in fields},
                         "shots": [Shot(**shot) for shot in data.get("shots") or []]})
        clip = clip_path(root, board)
        out.append({
            "id": board.id, "index": board.index, "place": board.place, "durationSec": board.duration,
            "moments": board.moments, "imageUrl": _url(root, board.image(root).relative_to(root)),
            "clipUrl": _url(root, clip.relative_to(root)) if clip.is_file() else None,
            "clipSec": _duration(clip) if clip.is_file() else None,
            "cells": [{"shot": shot.id, "moment": shot.moment, "start": shot.start, "end": shot.end, "action": shot.action,
                       "url": _url(root, cell.relative_to(root))} for shot, cell in zip(board.shots, board.cells(root))],
        })
    return out


def _moments(root: Path, context: StoryContext, boards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    names = entity_names(context)
    cut = set(read_cut(root) or [])
    # Where each moment sits on its board: its first cell, and its span inside the board's clip.
    on_board: dict[str, dict[str, Any]] = {}
    for board in boards:
        for cell in board["cells"]:
            spot = on_board.setdefault(cell["moment"], {"board": board, "cell": cell["url"], "start": cell["start"], "end": cell["end"]})
            spot["end"] = cell["end"]
    moments = []
    for index, event in enumerate(context.events, 1):
        cid = str(event.get("cid") or f"chr_{index:04d}")
        seq = int(event.get("seq") or index)
        spot = on_board.get(cid)
        clip_path = next((p for p in (root / f"video/clips/clip_{seq:04d}_{cid}.mp4", root / f"video/clips/{cid}.mp4") if p.is_file()), None)
        dialogue = event.get("dialogue") if isinstance(event.get("dialogue"), list) else []
        moments.append({
            "id": cid, "seq": seq, "line": humanize(str(event.get("line") or ""), names),
            "inCut": cid in cut,
            "locationIds": event_location_ids(context, event),
            "castIds": [str(c) for c in event.get("cast_ids") or []],
            "boardId": spot["board"]["id"] if spot else None,
            "frameUrl": (spot or {}).get("cell") or _first(root, f"frames/composed/frame_{seq:04d}_{cid}.png", f"frames/composed/{cid}.png"),
            # A board's clip is shared by its moments; each plays from its own start inside it.
            **({"clipUrl": spot["board"]["clipUrl"], "clipSec": round(spot["end"] - spot["start"], 2), "clipStart": spot["start"]}
               if spot and spot["board"]["clipUrl"] else
               {"clipUrl": _url(root, clip_path.relative_to(root)) if clip_path else None,
                "clipSec": _duration(clip_path) if clip_path else None, "clipStart": 0.0}),
            "dialogue": [{"speaker": str(d.get("speaker_name") or d.get("speaker") or ""), "text": str(d.get("text") or "")}
                         for d in dialogue if isinstance(d, dict) and d.get("text")],
        })
    return moments


def _audio(root: Path) -> list[dict[str, Any]]:
    from pipeline.media.audio_tracks import list_audio_tracks

    try:
        tracks = list_audio_tracks(root)
    except Exception:
        return []
    return [{"id": t["track"], "kind": t.get("kind"), "name": t.get("name") or Path(t["path"]).name,
             "url": _url(root, t["path"]), "durationSec": t.get("duration_sec"), "offsetSec": t.get("offset_sec") or 0}
            for t in tracks]


def _activity(root: Path, limit: int = 6) -> list[dict[str, str]]:
    lines = []
    path = root / "chat" / "transcript.jsonl"
    if path.is_file():
        for raw in path.read_text(encoding="utf-8").splitlines()[-200:]:
            try:
                message = json.loads(raw)
            except ValueError:
                continue
            if message.get("role") in ("activity", "error") and message.get("content"):
                text = str(message["content"]).splitlines()[0]
                # A failure line can carry a whole command; the card shows what happened.
                text = text.split(": Command '", 1)[0] if ": Command '" in text else text
                lines.append({"text": text if len(text) <= 120 else text[:119] + "…", "at": message.get("at") or "",
                              "tone": "bad" if message["role"] == "error" else "good"})
    return lines[-limit:][::-1]


def _references(root: Path) -> list[dict[str, str]]:
    box = root / "references" / "dropbox"
    if not box.is_dir():
        return []
    files = sorted((p for p in box.iterdir() if p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True)
    kinds = {".mp3": "Track", ".wav": "Track", ".m4a": "Track", ".pdf": "Script", ".txt": "Script", ".md": "Script",
             ".docx": "Script", ".mp4": "Clip", ".mov": "Clip"}
    return [{"file": p.name, "kind": "Image" if p.suffix.lower() in IMAGE_EXT else kinds.get(p.suffix.lower(), "File"),
             "url": _url(root, p.relative_to(root)) or ""} for p in files[:12]]


def _final_cut(root: Path) -> dict[str, Any] | None:
    export = root / "export"
    films = sorted((p for p in export.glob("*.mp4") if p.is_file() and ".concat" not in p.name), key=lambda p: p.stat().st_mtime, reverse=True) if export.is_dir() else []
    return {"url": _url(root, films[0].relative_to(root)), "durationSec": _duration(films[0]), "name": films[0].name} if films else None


def studio_view(project_dir: Path | str) -> dict[str, Any]:
    root = Path(project_dir).resolve()
    manifest = _read_json(root / "project.json") or {}
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    brief = meta.get("conversation_context") if isinstance(meta.get("conversation_context"), dict) else {}
    context = load_story_context(root) if (root / "story_context.json").is_file() else None
    # While Story Atom runs (or before its first summary lands) the graph itself is shown, part by part.
    from pipeline.storyatom.live import live_context, story_progress

    progress = story_progress(root)
    if (progress and progress["running"]) or not (context and (context.cast or context.events)):
        context = live_context(root, context) or context
    boards = _boards(root)
    moments = _moments(root, context, boards) if context else []
    return {
        "brief": {
            "name": manifest.get("name") or root.name,
            "scope": manifest.get("scope"), "style": manifest.get("media_style"), "aspect": manifest.get("aspect_ratio"),
            "premise": brief.get("premise") or (context.premise if context else "") or "",
            "synopsis": brief.get("synopsis") or brief.get("premise") or (context.premise if context else "") or "",
            "notes": brief.get("notes") or "",
            "logline": (context.logline if context else "") or "",
            "look": brief.get("look") or "",
            "durationSec": brief.get("agreed_duration_seconds"),
            "coverUrl": _first(root, "project_cover.png", "reports/project_cover.png"),
            "moodboardUrl": _url(root, "references/style/moodboard.png"),
        },
        **(_entities(root, context, context.events) if context else {"cast": [], "locations": [], "props": []}),
        "moments": moments,
        "authoredGraph": _authored_graph(root),
        "boards": boards,
        "storyProgress": progress,
        "audio": _audio(root),
        "finalCut": _final_cut(root),
        "activity": _activity(root),
        "references": _references(root),
        # Comic pages appear once a comic stage renders them.
        "comicPages": [],
    }


def _iso(timestamp: float) -> str:
    from datetime import datetime, timezone

    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()


def project_progress(view: dict[str, Any]) -> int:
    """How far along the project is: story, references, frames, clips, final cut."""
    moments = [m for m in view["moments"] if m["inCut"]] or view["moments"]
    steps = [
        bool(view["moments"]),
        any(e["imageUrl"] for e in view["cast"] + view["locations"]),
        bool(moments) and all(m["frameUrl"] for m in moments),
        bool(moments) and all(m["clipUrl"] for m in moments),
        bool(view["finalCut"]),
    ]
    return 20 * sum(steps)


def workspace_snapshot(project_id: str, project_dir: Path | str) -> dict[str, Any]:
    """Everything the studio shows for one project: its shelf card and its showcase."""
    root = Path(project_dir).resolve()
    view = studio_view(root)
    manifest = _read_json(root / "project.json") or {}
    created = (root / "project.json").stat().st_ctime if (root / "project.json").is_file() else root.stat().st_ctime
    changed = max((p.stat().st_mtime for p in (root / "chat" / "transcript.jsonl", root / "project.json") if p.is_file()), default=created)
    brief = view["brief"]
    return {
        "project": {
            "id": project_id,
            "name": brief["name"],
            "description": brief["premise"] or brief["logline"],
            "status": "complete" if view["finalCut"] else "in_production",
            "progress": project_progress(view),
            "createdAt": manifest.get("created_at") or _iso(created),
            "updatedAt": _iso(changed),
            # No cover yet: the first rendered frame makes the poster.
            "coverImageUrl": brief["coverUrl"] or next((m["frameUrl"] for m in view["moments"] if m["frameUrl"]), None),
            "mediaStyle": brief["style"],
            "projectScope": brief["scope"],
        },
        "studio": view,
    }
