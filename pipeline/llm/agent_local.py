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


_DROP = object()


def _cid(row: dict[str, Any]) -> str:
    return _text(row.get("cid") or row.get("id"))


def _payload(row: dict[str, Any]) -> dict[str, Any]:
    fields = row.get("fields")
    if isinstance(fields, dict) and fields:
        return fields
    return {
        key: value
        for key, value in row.items()
        if key not in {"cid", "id", "type", "wave", "authored_by", "rehydrated", "fields", "edges"}
    }


def _mentions(row: dict[str, Any], target: str) -> bool:
    if not target:
        return False
    if _cid(row) == target:
        return True
    blob = json_blob(row) + " " + json_blob(_payload(row))
    return target in blob


def _belongs_to(row: dict[str, Any], parent: str) -> bool:
    if _text(row.get("cast_id") or row.get("parent") or row.get("location_id")) == parent:
        return True
    for edge in row.get("edges") or _payload(row).get("edges") or []:
        if not isinstance(edge, dict):
            continue
        if _text(edge.get("type")) == "belongs_to" and _text(edge.get("to")) == parent:
            return True
    return False


def _rewrite_value(value: Any, old: str, new: str | None) -> Any:
    if isinstance(value, str):
        if value.strip() == old:
            return new if new is not None else _DROP
        return value
    if isinstance(value, list):
        out: list[Any] = []
        for item in value:
            rewritten = _rewrite_value(item, old, new)
            if rewritten is _DROP:
                continue
            out.append(rewritten)
        return out
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            rewritten = _rewrite_value(item, old, new)
            if rewritten is _DROP:
                continue
            out[key] = rewritten
        return out
    return value


def _descendants(sa: StoryAtomGraph, root_id: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    frontier = [root_id]
    while frontier:
        parent = frontier.pop()
        for prefix in ("age_", "state_", "subloc_", "xtr_", "crd_"):
            for row in sa.nodes(prefix):
                cid = _cid(row)
                if not cid or cid in seen or cid == root_id:
                    continue
                if _belongs_to(row, parent) or _mentions(row, parent):
                    # extras/crowds mentioning a cast in prose should not all attach
                    if prefix in {"xtr_", "crd_"} and not _belongs_to(row, parent):
                        continue
                    if prefix == "subloc_" and not parent.startswith(("loc_", "subloc_")):
                        continue
                    if prefix in {"age_", "state_"} and not parent.startswith(("cast_", "xtr_", "age_")):
                        continue
                    seen.add(cid)
                    found.append(row)
                    frontier.append(cid)
    return found


def contact_tree(sa: StoryAtomGraph, entity_id: str) -> dict[str, Any]:
    """Everything downstream of one node — the contact tree back to now."""
    want = _text(entity_id)
    row = sa.node(want)
    if row is None:
        for prefix in ("cast_", "xtr_", "crd_", "age_", "state_", "loc_", "subloc_", "prop_"):
            for candidate in sa.nodes(prefix):
                if _cid(candidate) == want:
                    row = candidate
                    break
            if row is not None:
                break
    if not row:
        return {"ok": False, "error": f"no socket named {want!r}"}

    kids = _descendants(sa, want)
    kid_ids = [_cid(item) for item in kids if _cid(item)]
    watch = {want, *kid_ids}
    pictures: list[dict[str, str]] = []
    for picture in sa.pictures():
        fields = picture.fields or {}
        if any(token in picture.subjects or token == picture.location_id or token in json_blob(fields) for token in watch):
            pictures.append({"cid": picture.cid, "kind": picture.kind})
    pages: list[str] = []
    picture_ids = {item["cid"] for item in pictures}
    for page in sa.pages():
        if any(token in json_blob(page) for token in picture_ids | watch):
            pages.append(_cid(page))

    return {
        "ok": True,
        "entity_id": want,
        "name": _text(row.get("name") or row.get("label")),
        "kind": (
            "cast"
            if want.startswith(("cast_", "xtr_", "crd_"))
            else "state"
            if want.startswith("state_")
            else "location"
            if want.startswith(("loc_", "subloc_"))
            else "prop"
            if want.startswith("prop_")
            else "other"
        ),
        "descendants": [
            {"cid": _cid(item), "name": _text(item.get("name") or item.get("label"))}
            for item in kids
        ],
        "pictures": pictures,
        "pages": [cid for cid in pages if cid],
        "notes": [
            "This is the contact tree: earlier-phase edits walk these nodes forward to current media.",
            "Change = tailor details then regen these plates/pictures.",
            "Replace = rewire these pictures to another cast, then regen.",
            "Remove = strip them from these pictures, drop descendants, then regen.",
        ],
    }


def plan_lineage(
    sa: StoryAtomGraph,
    entity_id: str,
    *,
    action: str,
    replacement_id: str = "",
) -> dict[str, Any]:
    """What changing, replacing, or removing one entity would rewrite."""
    tree = contact_tree(sa, entity_id)
    if not tree.get("ok"):
        return tree
    verb = _text(action).lower()
    if verb not in {"change", "replace", "remove"}:
        return {"ok": False, "error": "action must be change, replace, or remove"}
    replacement = _text(replacement_id)
    if verb == "replace":
        if not replacement:
            return {"ok": False, "error": "replace needs replacement_id"}
        if sa.node(replacement) is None and not any(
            _cid(row) == replacement for row in sa.cast()
        ):
            return {"ok": False, "error": f"no replacement socket named {replacement!r}"}
        if replacement == tree["entity_id"]:
            return {"ok": False, "error": "replacement_id must be a different cast"}

    enact = {
        "change": "update_entity_reference_and_propagate (or update_graph_node + run_dirty_media)",
        "replace": "apply_lineage_edit then regen the listed pictures",
        "remove": "apply_lineage_edit then regen the listed pictures",
    }[verb]
    return {
        **tree,
        "action": verb,
        "replacement_id": replacement or None,
        "rewire": [
            {
                "picture": item["cid"],
                "from": tree["entity_id"],
                "to": replacement if verb == "replace" else None,
            }
            for item in tree.get("pictures") or []
        ],
        "drop_descendants": [_text(item.get("cid")) for item in tree.get("descendants") or []]
        if verb == "remove"
        else [],
        "agent_tool": "apply_lineage_edit" if verb in {"replace", "remove"} else enact,
        "enact": enact,
        "regen_after": True,
    }


def apply_lineage(
    project_dir: Path | str,
    entity_id: str,
    *,
    action: str,
    replacement_id: str = "",
) -> dict[str, Any]:
    """Rewire or strip a cast down the contact tree, then drop them if removing."""
    from pipeline.storyatom.graph_edit import GraphEditError, delete_node, set_node_fields

    sa = open_project(project_dir)
    plan = plan_lineage(sa, entity_id, action=action, replacement_id=replacement_id)
    if not plan.get("ok"):
        return plan
    verb = plan["action"]
    old = plan["entity_id"]
    new = plan.get("replacement_id") if verb == "replace" else None
    if verb == "change":
        return {
            "ok": False,
            "error": "change is a look/detail edit — use update_entity_reference_and_propagate",
            "plan": plan,
        }

    strip_ids = [old, *(plan.get("drop_descendants") or [])]
    drop_set = set(plan.get("drop_descendants") or [])
    patched: list[str] = []
    for node in sa.graph.get("nodes") or []:
        if not isinstance(node, dict):
            continue
        cid = _cid(node)
        if not cid or cid == old or cid in drop_set:
            continue
        payload = _payload(node)
        rewritten = payload
        for token in strip_ids:
            replacement = new if verb == "replace" and token == old and isinstance(new, str) else None
            rewritten = _rewrite_value(rewritten, token, replacement)
        if rewritten == payload:
            continue
        try:
            set_node_fields(
                project_dir,
                cid,
                rewritten,
                reason=f"lineage_{verb}_{old}",
                actor="morpheus_lineage",
            )
            patched.append(cid)
        except GraphEditError as exc:
            return {"ok": False, "error": str(exc), "patched": patched, "plan": plan}

    dropped: list[str] = []
    if verb == "remove":
        def _drop_rank(cid: str) -> int:
            if cid.startswith("state_"):
                return 0
            if cid.startswith("subloc_"):
                return 1
            if cid.startswith("age_"):
                return 2
            if cid == old:
                return 9
            return 5

        for cid in sorted([*(plan.get("drop_descendants") or []), old], key=_drop_rank):
            if not cid:
                continue
            try:
                delete_node(
                    project_dir,
                    cid,
                    reason=f"lineage_remove_{old}",
                    actor="morpheus_lineage",
                )
                dropped.append(cid)
            except GraphEditError as exc:
                return {
                    "ok": False,
                    "error": str(exc),
                    "patched": patched,
                    "dropped": dropped,
                    "plan": plan,
                }

    after = open_project(project_dir)
    return {
        "ok": True,
        "action": verb,
        "entity_id": old,
        "replacement_id": new,
        "patched": patched,
        "dropped": dropped,
        "remaining_mentions": [
            item["cid"] for item in contact_tree(after, old).get("pictures") or []
        ]
        if verb == "replace"
        else contact_tree(after, old).get("error"),
        "next": "regen the patched pictures (update_entity_reference_and_propagate / run_dirty_media / regenerate_frame)",
        "plan": plan,
    }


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
    "apply_lineage",
    "contact_tree",
    "inventory",
    "missing",
    "open_project",
    "plan_lineage",
    "plan_state",
]
