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
_DEFAULT_WAVE_BY_PREFIX = {
    "syn_": "1", "aes_": "1", "world_": "1", "vis_": "1", "cul_": "1", "spc_": "1",
    "cast_": "1", "loc_": "1", "prop_": "1",
    "age_": "2", "state_": "2", "mode_": "2", "subloc_": "2", "rel_": "2", "arc_": "2",
    "chr_": "3", "cho_": "3", "mov_": "3",
    "dlg_": "3.5", "dlgx_": "3.5",
}


def _infer_wave(cid: str, raw_wave: Any) -> tuple[float, str] | None:
    if raw_wave is not None and str(raw_wave).strip().lower() not in ("", "none"):
        text = str(raw_wave).strip()
        if text.lower() == "morpheus":
            return 1.0, "1"
        try:
            w = float(text)
            if 0.0 <= w <= 3.5:
                return w, text
            return None
        except (TypeError, ValueError):
            pass
    for prefix, default_w in _DEFAULT_WAVE_BY_PREFIX.items():
        if cid.startswith(prefix):
            return float(default_w), default_w
    if cid.startswith(("image_", "frame_", "video_", "board_")):
        return None
    return 1.0, "1"


def _live_graph_nodes(root: Path, graph_path: Path | None) -> list[dict[str, Any]] | None:
    """Story Atom's graph read straight from its store while it writes (the JSON projection lands at the end).

    None when the persisted ``project_graph.json`` is at least as new as the store.
    """
    import sqlite3
    from pipeline.directing.story_nodes import _store, load_nodes

    store = _store(root)
    if store is None:
        return None
    wal = store.with_name(store.name + "-wal")
    stamp = max(store.stat().st_mtime, wal.stat().st_mtime if wal.is_file() else 0.0)
    if graph_path is not None and graph_path.is_file() and graph_path.stat().st_mtime >= stamp:
        return None
    meta_by_cid: dict[str, dict[str, Any]] = {}
    try:
        con = sqlite3.connect(f"file:{store}?mode=ro", uri=True)
        try:
            cols = {row[1] for row in con.execute("PRAGMA table_info(nodes)").fetchall()}
            select_cols = ["cid"] + [c for c in ("type", "wave", "authored_by", "scope", "body") if c in cols]
            if len(select_cols) > 1:
                for row in con.execute(f"SELECT {', '.join(select_cols)} FROM nodes WHERE is_current = 1").fetchall():
                    meta_by_cid[str(row[0])] = dict(zip(select_cols[1:], row[1:]))
        finally:
            con.close()
    except Exception:
        pass
    out = []
    for cid, fields in load_nodes(root).items():
        tags = fields.get("tags") if isinstance(fields.get("tags"), dict) else {}
        row_meta = meta_by_cid.get(cid) or {}
        node_type = str(row_meta.get("type") or next((t for t in _TWO_PART_TYPES if cid.startswith(t + "_")), cid.split("_", 1)[0]))
        out.append({
            "cid": cid,
            "type": node_type,
            "wave": row_meta.get("wave") or tags.get("wave"),
            "authored_by": row_meta.get("authored_by") or tags.get("authored_by") or "",
            "scope": row_meta.get("scope") or tags.get("scope"),
            "body": row_meta.get("body") or "",
            "fields": {k: v for k, v in fields.items() if k not in ("tags", "edges", "cid")},
        })
    return out


def _node_image_url(root: Path, cid: str, fields: dict[str, Any]) -> str | None:
    ref = fields.get("reference_image")
    candidates = [ref] if isinstance(ref, str) and ref.strip() else []
    for folder in ("references/cast", "references/locations", "references/props"):
        candidates.append(f"{folder}/{cid}.png")
    return _first(root, *candidates)


def _authored_graph(root: Path) -> list[dict[str, Any]]:
    """Read Story Atom's persisted authored nodes through wave 3.5."""
    from core.storyatom_paths import resolve_story_atom_graph_path

    graph_path = resolve_story_atom_graph_path(root)
    live = _live_graph_nodes(root, graph_path)
    # An empty store (a run that has not written yet, or a sandbox left empty) never hides the graph on disk.
    graph = {"nodes": live} if live else (_read_json(graph_path) if graph_path else None)
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    if not isinstance(nodes, list):
        return []

    out: list[dict[str, Any]] = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        # Story Atom's own projection (storyatom.graph/v1.5) keeps a node's fields on the node itself
        # and who wrote it under `tags`; there a `type` is a field (a relation's kind), not the node's type.
        flat = not isinstance(node.get("fields"), dict)
        fields = {k: v for k, v in node.items() if k not in ("cid", "tags", "edges")} if flat else node["fields"]
        meta = node.get("tags") if flat and isinstance(node.get("tags"), dict) else node
        cid = str(node.get("cid") or fields.get("cid") or "").strip()
        if not cid:
            continue
        wave_info = _infer_wave(cid, meta.get("wave"))
        if wave_info is None:
            continue
        wave_num, wave_str = wave_info
        node_type = str((None if flat else node.get("type")) or next((t for t in _TWO_PART_TYPES if cid.startswith(t + "_")), cid.split("_", 1)[0]) or "node")
        if node_type == "location":
            node_type = "loc"
        display = node.get("display")
        title = display.strip() if isinstance(display, str) and display.strip() else next((
            fields[key].strip() for key in ("title", "name", "label", "line")
            if isinstance(fields.get(key), str) and fields[key].strip()
        ), _GRAPH_TYPE_LABELS.get(node_type, node_type.replace("_", " ").title()))
        image_url = _node_image_url(root, cid, fields)
        entry: dict[str, Any] = {
            "id": cid,
            "wave": wave_str,
            "type": node_type,
            "title": title,
            "authoredBy": str(meta.get("authored_by") or ""),
            "scope": meta.get("scope"),
            "fields": fields,
            "body": str(node.get("body") or ""),
            "_sort_wave": wave_num,
        }
        if image_url:
            entry["imageUrl"] = image_url
        out.append(entry)
    out.sort(key=lambda item: (item.pop("_sort_wave", 1.0), item["type"], item["id"]))
    return out


def _authored_edges(root: Path, authored_nodes: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Build explicit and cross-reference edges between authored Story Atom nodes."""
    from core.storyatom_paths import resolve_story_atom_graph_path
    from pipeline.directing.story_nodes import _store, owner

    valid_ids = {str(n["id"]) for n in authored_nodes if n.get("id")}
    if not valid_ids:
        return []

    edges: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()

    def add_edge(src: str, dst: str, rel: str) -> None:
        if not src or not dst or src == dst or src not in valid_ids or dst not in valid_ids:
            return
        pair = (src, dst, rel or "related_to")
        if pair not in seen:
            seen.add(pair)
            edges.append({"source": src, "target": dst, "type": rel or "related_to"})

    graph_path = resolve_story_atom_graph_path(root)
    graph = _read_json(graph_path) if graph_path else None
    if isinstance(graph, dict) and isinstance(graph.get("edges"), list):
        for raw in graph["edges"]:
            if isinstance(raw, dict):
                add_edge(str(raw.get("from_cid") or ""), str(raw.get("to_cid") or ""), str(raw.get("type") or "related_to"))

    store = _store(root)
    if store is not None:
        import sqlite3

        try:
            con = sqlite3.connect(f"file:{store}?mode=ro", uri=True)
            try:
                tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
                if "edges" in tables:
                    for src, dst, rel in con.execute("SELECT from_cid, to_cid, type FROM edges").fetchall():
                        add_edge(str(src or ""), str(dst or ""), str(rel or "related_to"))
            finally:
                con.close()
        except Exception:
            pass

    cid_pattern = re.compile(r"\b(?:cast|loc|prop|subloc|state|age|mode|chr|dlg|syn|aes|world|rel)_[A-Za-z0-9_]+\b")
    for node in authored_nodes:
        nid = str(node["id"])
        fields = node.get("fields") if isinstance(node.get("fields"), dict) else {}
        parent_id = owner(fields)
        if parent_id:
            add_edge(parent_id, nid, "has_variant")
        blob = json.dumps(fields, ensure_ascii=False) + " " + str(node.get("body") or "")
        for ref_cid in cid_pattern.findall(blob):
            if ref_cid != nid and ref_cid in valid_ids:
                rel = "appears_in" if nid.startswith("chr_") else "references"
                add_edge(nid, ref_cid, rel)

    # Connect top-level entities to the root synopsis/world hub if not already connected
    hub = next((str(n["id"]) for n in authored_nodes if str(n["id"]).startswith(("syn_", "world_"))), None)
    if hub:
        connected = {e["source"] for e in edges} | {e["target"] for e in edges}
        for node in authored_nodes:
            nid = str(node["id"])
            if nid != hub and (nid.startswith(("cast_", "loc_", "prop_", "aes_")) or nid not in connected):
                add_edge(hub, nid, "anchors")

    return edges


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


def _cover(root: Path, context: StoryContext | None) -> dict[str, Any]:
    """The Cover art tab: the cover (None while the shelf shows its stand-in), its source, earlier covers."""
    from pipeline.media.cover_art import cover_state

    state = cover_state(root, context)
    return {**state, "url": _url(root, state["path"]),
            "history": [{"path": rel, "url": _url(root, rel)} for rel in state["history"]]}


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
    authored_graph = _authored_graph(root)
    cover = _cover(root, context)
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
            "coverUrl": cover["url"],
            "cover": cover,
            "moodboardUrl": _url(root, "references/style/moodboard.png"),
        },
        **(_entities(root, context, context.events) if context else {"cast": [], "locations": [], "props": []}),
        "moments": moments,
        "authoredGraph": authored_graph,
        "authoredEdges": _authored_edges(root, authored_graph),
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
            # No cover yet: the studio draws the project's own stand-in. Frames are multi-panel
            # Director Boards with labels, never posters; the cover is rendered before the boards.
            "coverImageUrl": brief["coverUrl"],
            "mediaStyle": brief["style"],
            "projectScope": brief["scope"],
        },
        "studio": view,
    }
