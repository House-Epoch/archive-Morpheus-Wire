"""Localhost Morpheus-agent loop: sockets, missing media, one-state plans.

The Studio agent already has ``update_entity_reference_and_propagate``.
This module is the *fast debug* side of that tool: it runs against a
project directory on disk, needs no Railway, and never spends unless the
caller later fires a live regen.

Item ids match the spend planner (``cast:…:base``, ``cast:…:age``,
``cast:…:state``, ``location:…``, ``prop:…``) so a plan here is the same
work a paid reference job would describe.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from media.paths import (
    cast_age_identity_path,
    cast_composite_path,
    cast_state_variant_rel,
    location_photo_grid_path,
    location_primary_path,
    prop_image_path,
    prop_state_grid_path,
)
from pipeline.media.items import expected_items
from pipeline.storyatom.graph_handle import StoryAtomGraph, open_story_atom_graph


def _text(value: Any) -> str:
    return str(value or "").strip()


def _path_present(project_dir: Path, rel: str) -> bool:
    token = _text(rel).replace("\\", "/")
    return bool(token) and (project_dir / token).is_file()


def _state_parent(sa: StoryAtomGraph, row: dict[str, Any]) -> str:
    cast_id = _text(row.get("cast_id"))
    if cast_id:
        return cast_id
    for edge in row.get("edges") or []:
        if not isinstance(edge, dict):
            continue
        if _text(edge.get("type")) != "belongs_to":
            continue
        target = _text(edge.get("to"))
        if target.startswith(("cast_", "xtr_")):
            return target
    return ""


def inventory(sa: StoryAtomGraph) -> list[dict[str, Any]]:
    """Every reference socket and whether its plate is on disk."""
    root = sa.project_dir
    rows: list[dict[str, Any]] = []

    for item in expected_items(sa, "references"):
        kind, media, detail = _describe_item(sa, item)
        rows.append(
            {
                "item": item,
                "kind": kind,
                "media": media,
                "present": _path_present(root, media) if media else False,
                "detail": detail,
            }
        )
    return rows


def _describe_item(sa: StoryAtomGraph, item: str) -> tuple[str, str, str]:
    parts = item.split(":")
    if item.startswith("cast:") and item.endswith(":base"):
        cid = parts[1]
        return "base", cast_composite_path(cid), cid
    if item.startswith("cast:") and item.endswith(":age"):
        cid, age_id = parts[1], parts[2]
        return "age", cast_age_identity_path(cid, age_id), f"{cid} / {age_id}"
    if item.startswith("cast:") and len(parts) >= 3:
        cid = parts[1]
        if len(parts) == 4:
            age_id, state_id = parts[2], parts[3]
        else:
            age_id, state_id = "", parts[2]
        rel = cast_state_variant_rel(cid, state_id=state_id, age_id=age_id)
        return "state", rel, f"{cid} / {state_id}"
    if item.startswith("location:"):
        cid = parts[1]
        if cid.startswith("subloc_"):
            return "subloc", location_photo_grid_path(cid), cid
        return "location", location_primary_path(cid), cid
    if item.startswith("prop:"):
        cid = parts[1]
        node = next((row for row in sa.props() if _text(row.get("cid")) == cid), {})
        modes = node.get("modes") if isinstance(node.get("modes"), list) else []
        mode_ids = [_text(mode if isinstance(mode, str) else (mode or {}).get("cid")) for mode in modes]
        mode_ids = [mid for mid in mode_ids if mid]
        rel = prop_state_grid_path(cid, mode_ids) if mode_ids else prop_image_path(cid)
        return "prop", rel, cid
    return "other", "", item


def missing(sa: StoryAtomGraph) -> list[dict[str, Any]]:
    return [row for row in inventory(sa) if not row["present"]]


def plan_state(sa: StoryAtomGraph, state_id: str) -> dict[str, Any]:
    """What editing / regenerating one state would touch."""
    want = _text(state_id)
    row = sa.node(want) if want else None
    if row is None:
        for candidate in sa.nodes("state_"):
            if _text(candidate.get("cid")) == want:
                row = candidate
                break
    if not row:
        return {"ok": False, "error": f"no state socket named {want!r}"}

    cid = _text(row.get("cid"))
    cast_id = _state_parent(sa, row)
    age_id = _text(row.get("age_id"))
    media = cast_state_variant_rel(cast_id, state_id=cid, age_id=age_id)
    wardrobe = row.get("wardrobe") if isinstance(row.get("wardrobe"), dict) else {}
    frames = [
        _text(frame.get("cid"))
        for frame in [*sa.nodes("frame_"), *sa.nodes("panel_")]
        if cid
        and cid
        in json_blob(frame)
    ]
    return {
        "ok": True,
        "state_id": cid,
        "cast_id": cast_id,
        "age_id": age_id,
        "name": _text(row.get("name") or row.get("label")),
        "wardrobe": {
            key: wardrobe[key]
            for key in ("headware", "headwear", "top", "bottoms", "footware", "footwear")
            if _text(wardrobe.get(key))
        },
        "condition": _text(row.get("condition")),
        "cause": _text(row.get("cause")),
        "media": media,
        "media_present": _path_present(sa.project_dir, media),
        "touching_pictures": frames,
        "agent_tool": "update_entity_reference_and_propagate",
        "regen": {
            "entity_kind": "cast",
            "entity_id": cast_id,
            "state_tag": cid,
            "regenerate_reference": True,
            "propagate": bool(frames),
            "dry_run": True,
        },
        "notes": [
            "Cause/trigger is story (where it happened). It does not enter the plate prompt.",
            "A missing plate is a hole: regen fills this state only when state_tag is set.",
            "propagate=true realigns frames/panels that already show this state.",
        ],
    }


def json_blob(row: dict[str, Any]) -> str:
    bits = [str(value) for value in row.values()]
    return " ".join(bits)


def open_project(project_dir: Path | str) -> StoryAtomGraph:
    root = Path(project_dir)
    if (root / "graph" / "project_graph.json").is_file():
        from pipeline.storyatom.production_state import empty_state
        from pipeline.storyatom.v15_graph import load_project_graph

        graph = load_project_graph(root)
        return StoryAtomGraph(
            project_dir=root,
            sandbox_dir=root,
            graph=graph if isinstance(graph, dict) else {"nodes": []},
            production=empty_state(),
        )
    return open_story_atom_graph(root)


__all__ = [
    "inventory",
    "missing",
    "open_project",
    "plan_state",
]
