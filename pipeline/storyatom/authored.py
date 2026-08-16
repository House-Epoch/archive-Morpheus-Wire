"""Read-only canonical Story Atom registries for Studio/review.

This is authored truth, not generation packages and not production_state.
It never materializes NarrativeGraphV5.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.storyatom.v15_graph import _nodes_by_prefix, find_sandbox_dir, load_project_graph


def _fields(node: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(node, dict):
        return {}
    payload = dict(node)
    fields = node.get("fields")
    if isinstance(fields, dict):
        payload = {**fields, **{k: v for k, v in node.items() if k != "fields"}}
    payload.setdefault("cid", node.get("cid"))
    return payload


def load_authored(project_dir: Path | str) -> dict[str, list[dict[str, Any]]]:
    sandbox = find_sandbox_dir(project_dir)
    if sandbox is None:
        return {}
    graph = load_project_graph(sandbox)
    if not graph:
        return {}
    prefixes = (
        "syn_",
        "cast_",
        "age_",
        "loc_",
        "subloc_",
        "prop_",
        "nar_",
        "ke_",
        "cfl_",
        "thm_",
        "chr_",
        "arc_",
        "scene_",
        "page_",
        "cut_",
        "beat_",
        "panel_",
        "frame_",
    )
    return {prefix: [_fields(node) for node in _nodes_by_prefix(graph, prefix)] for prefix in prefixes}


def outline_projection(project_dir: Path | str) -> dict[str, Any] | None:
    """Read-only outline view over canonical Story Atom ids."""
    authored = load_authored(project_dir)
    if not authored:
        return None
    syn = authored.get("syn_") or []
    synopsis = ""
    if syn:
        synopsis = str(syn[0].get("text") or syn[0].get("synopsis") or syn[0].get("body") or "")
    narratives = []
    for row in authored.get("nar_") or []:
        cid = str(row.get("cid") or "")
        narratives.append(
            {
                "id": cid,
                "title": str(row.get("title") or row.get("name") or cid),
                "description": str(row.get("text") or row.get("summary") or row.get("description") or ""),
                "eventIds": list(row.get("events") or row.get("event_ids") or []),
                "sceneIds": [],
                "castIds": [],
                "locationIds": [],
                "propIds": [],
                "entityIds": [],
            }
        )
    thematics = [
        str(row.get("text") or row.get("title") or row.get("cid") or "")
        for row in authored.get("thm_") or []
        if str(row.get("text") or row.get("title") or row.get("cid") or "")
    ]
    containers = authored.get("scene_") or authored.get("page_") or authored.get("cut_") or []
    return {
        "source": "storyatom.authored",
        "synopsis": synopsis,
        "cast": authored.get("cast_") or [],
        "locations": authored.get("loc_") or [],
        "props": authored.get("prop_") or [],
        "narratives": narratives,
        "key_events": authored.get("ke_") or [],
        "conflicts": authored.get("cfl_") or [],
        "thematics": thematics,
        "containers": containers,
        "chrono": authored.get("chr_") or [],
        "arcs": authored.get("arc_") or [],
    }
