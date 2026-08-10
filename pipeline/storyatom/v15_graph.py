"""Project Story Atom v1.5 ``graph/project_graph.json`` into translate intermediates.

v1.5 stores truth in ``store.db`` and projects ``graph/project_graph.json`` as
a flat node list (cid/type/fields). The wire translate path historically read
coalesced v1 JSON files (``world.json``, ``entities.json``, …). This module
rebuilds those intermediate shapes so existing translate helpers keep working.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def is_v15_sandbox(sandbox_dir: Path | str) -> bool:
    root = Path(sandbox_dir)
    return (root / "graph" / "project_graph.json").is_file() or (
        root / "source" / "grid.json"
    ).is_file()


def load_project_graph(sandbox_dir: Path | str) -> dict[str, Any] | None:
    path = Path(sandbox_dir) / "graph" / "project_graph.json"
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _nodes_by_prefix(graph: dict[str, Any], prefix: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for node in graph.get("nodes") or []:
        if not isinstance(node, dict):
            continue
        cid = str(node.get("cid") or "")
        if cid.startswith(prefix):
            fields = node.get("fields") if isinstance(node.get("fields"), dict) else {}
            # Prefer rehydrated fields when present (ids expanded to text).
            rehyd = node.get("rehydrated") if isinstance(node.get("rehydrated"), dict) else {}
            re_fields = rehyd.get("fields") if isinstance(rehyd.get("fields"), dict) else {}
            merged = {**fields, **re_fields}
            row = dict(merged)
            row.setdefault("id", cid)
            row.setdefault("cid", cid)
            out.append(row)
    return out


def _first(graph: dict[str, Any], prefix: str) -> dict[str, Any]:
    rows = _nodes_by_prefix(graph, prefix)
    return rows[0] if rows else {}


def project_world(graph: dict[str, Any]) -> dict[str, Any]:
    """Shape expected by ``_world_node`` / cast-location loaders."""
    aes = _first(graph, "aes_")
    vis = _first(graph, "vis_")
    spc = _first(graph, "spc_")
    cast_rows = []
    for item in _nodes_by_prefix(graph, "cast_"):
        ages = item.get("ages") if isinstance(item.get("ages"), list) else []
        # ages may be id strings; join age_ nodes
        age_nodes = {a["cid"]: a for a in _nodes_by_prefix(graph, "age_")}
        state_nodes = {s["cid"]: s for s in _nodes_by_prefix(graph, "state_")}
        resolved_ages: list[dict[str, Any]] = []
        for age_ref in ages or []:
            if isinstance(age_ref, dict):
                resolved_ages.append(age_ref)
                continue
            aid = str(age_ref)
            age = age_nodes.get(aid, {"id": aid, "cid": aid})
            states_raw = age.get("states") if isinstance(age.get("states"), list) else []
            states: list[dict[str, Any]] = []
            for st in states_raw:
                if isinstance(st, dict):
                    states.append(st)
                else:
                    sid = str(st)
                    states.append(state_nodes.get(sid, {"id": sid, "name": sid}))
            resolved_ages.append({**age, "id": age.get("id") or aid, "states": states})
        genotype = item.get("genotype")
        if not isinstance(genotype, dict):
            genotype = {}
        species = (
            genotype.get("species")
            or item.get("species")
            or ""
        )
        cast_rows.append(
            {
                "id": item.get("cid") or item.get("id"),
                "name": item.get("name") or "",
                "role": item.get("role") or item.get("station") or "",
                "species": species,
                "genotype": genotype,
                "ages": resolved_ages,
                "description": item.get("pitch") or item.get("description") or "",
            }
        )
    locations = []
    for item in _nodes_by_prefix(graph, "loc_"):
        locations.append(
            {
                "id": item.get("cid") or item.get("id"),
                "name": item.get("name") or "",
                "description": item.get("description") or "",
                "scale": item.get("scale") or "",
                "sub_locations": item.get("sub_locations") or [],
            }
        )
    props = []
    for item in _nodes_by_prefix(graph, "prop_"):
        props.append(
            {
                "id": item.get("cid") or item.get("id"),
                "name": item.get("name") or "",
                "description": item.get("description") or "",
                "function": item.get("function") or "",
            }
        )
    principles = []
    for index, p in enumerate(aes.get("principles") or []):
        if isinstance(p, str) and p.strip():
            principles.append({"tag": f"p{index+1}", "description": p.strip()})
        elif isinstance(p, dict):
            principles.append(p)
    species_enum = []
    if spc:
        species_enum.append(str(spc.get("name") or spc.get("cid") or "species"))
    # v1 coalesce shape: top-level cast/locations/props + nested world body.
    return {
        "world": {
            "era": str(aes.get("period_characteristics") or aes.get("register") or ""),
            "advancements": str(aes.get("advancements") or ""),
            "principles": principles,
            "species": {
                "enum": species_enum,
                "custom": [spc] if spc else [],
            },
            "visual_register": str(vis.get("register") or aes.get("register") or ""),
        },
        "cast": cast_rows,
        "locations": locations,
        "props": props,
    }


def project_story(graph: dict[str, Any]) -> dict[str, Any]:
    syn = _first(graph, "syn_")
    ke_rows = _nodes_by_prefix(graph, "ke_")
    nar_rows = _nodes_by_prefix(graph, "nar_")
    dlg_rows = _nodes_by_prefix(graph, "dlg_")
    key_events = []
    for index, item in enumerate(ke_rows):
        key_events.append(
            {
                "id": item.get("cid") or f"evt_{index+1}",
                "summary": item.get("description")
                or item.get("summary")
                or item.get("what")
                or "",
            }
        )
    # Also surface chr_ events if no ke_
    if not key_events:
        for index, item in enumerate(_nodes_by_prefix(graph, "chr_")[:40]):
            key_events.append(
                {
                    "id": item.get("cid") or f"evt_{index+1}",
                    "summary": item.get("description") or "",
                }
            )
    narratives = []
    for item in nar_rows:
        narratives.append(
            {
                "id": item.get("cid"),
                "title": item.get("title") or item.get("name") or "",
                "synopsis": item.get("description") or item.get("synopsis") or "",
            }
        )
    dialogue = []
    for item in dlg_rows:
        dialogue.append(
            {
                "speaker": item.get("speaker") or item.get("who") or "",
                "speaker_name": item.get("speaker_name") or "",
                "text": item.get("text") or item.get("line") or "",
                "excerpt": item.get("excerpt") or item.get("evidence"),
            }
        )
    return {
        "logline": str(
            syn.get("premise")
            or syn.get("follows")
            or syn.get("logline")
            or ""
        ),
        "key_events": key_events,
        "narratives": narratives,
        "dialogue": dialogue,
    }


def project_entities(graph: dict[str, Any]) -> dict[str, Any]:
    """Enrichment bag — cast ages/states already merged into world cast when possible."""
    return {"cast": {}, "locations": {}, "props": {}}


def project_scenes(graph: dict[str, Any]) -> list[dict[str, Any]]:
    scenes = []
    for item in _nodes_by_prefix(graph, "scene_"):
        scenes.append(
            {
                "id": item.get("cid"),
                "number": item.get("number") or item.get("delivery_order"),
                "title": item.get("title") or "",
                "summary": item.get("summary") or "",
                "events": item.get("events") or [],
                "location": item.get("location"),
                "cast_present": item.get("cast_present") or [],
                "props_present": item.get("props_present") or [],
                "dialogue": item.get("dialogue") or [],
                "narratives": item.get("narratives") or [],
            }
        )
    # Trailer cuts may stand in for scenes
    if not scenes:
        for item in _nodes_by_prefix(graph, "cut_"):
            scenes.append(
                {
                    "id": item.get("cid"),
                    "number": item.get("delivery_order") or item.get("number"),
                    "title": item.get("title") or item.get("cid") or "",
                    "summary": item.get("summary") or item.get("description") or "",
                    "events": item.get("events") or [],
                    "location": item.get("location"),
                    "cast_present": item.get("cast_present") or [],
                    "props_present": item.get("props_present") or [],
                    "dialogue": item.get("dialogue") or [],
                }
            )
    return scenes


def project_beats(graph: dict[str, Any]) -> dict[str, Any]:
    by_scene: dict[str, list[dict[str, Any]]] = {}
    for item in _nodes_by_prefix(graph, "beat_"):
        scene_id = str(item.get("scene_id") or item.get("of") or "scene_unknown")
        by_scene.setdefault(scene_id, []).append(
            {
                "id": item.get("cid"),
                "delivery_order": item.get("delivery_order"),
                "intent": item.get("intent") or "",
                "events": item.get("events") or item.get("source_events") or [],
                "dialogue": item.get("dialogue") or [],
                "cast_present": item.get("cast_present") or [],
                "movements": item.get("movements") or [],
            }
        )
    return {"by_scene": by_scene}


def project_frames(graph: dict[str, Any]) -> list[dict[str, Any]]:
    frames = []
    for item in _nodes_by_prefix(graph, "frame_"):
        frames.append(
            {
                "id": item.get("cid"),
                "delivery_order": item.get("delivery_order"),
                "evt_id": item.get("evt_id"),
                "location": item.get("location"),
                "shot": item.get("shot"),
                "angle": item.get("angle"),
                "view": item.get("view"),
                "composition": item.get("composition"),
                "subjects": item.get("subjects") or [],
                "props": item.get("props") or [],
                "dialogue": item.get("dialogue") or [],
                "focus": item.get("focus"),
                "motion_phase": item.get("motion_phase"),
            }
        )
    # Comic panels are the picture unit
    if not frames:
        for item in _nodes_by_prefix(graph, "panel_"):
            frames.append(
                {
                    "id": item.get("cid"),
                    "delivery_order": item.get("delivery_order"),
                    "location": item.get("location"),
                    "composition": item.get("composition"),
                    "subjects": item.get("subjects") or [],
                    "dialogue": item.get("dialogue") or [],
                }
            )
    return frames


def project_source_grid(sandbox_dir: Path | str) -> dict[int, str]:
    """v1.5 ``source/grid.json`` rows → line number map."""
    path = Path(sandbox_dir) / "source" / "grid.json"
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    lines: dict[int, str] = {}
    for row in payload.get("rows") or []:
        if not isinstance(row, dict):
            continue
        try:
            number = int(row.get("r"))
        except (TypeError, ValueError):
            continue
        lines[number] = str(row.get("text") or "").rstrip()
    return lines
