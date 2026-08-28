"""Localhost Morpheus-agent loop: sockets, missing media, one-state plans.

The Studio agent already has ``update_entity_reference_and_propagate``.
This module is the *fast debug* side of that tool: it runs against a
project directory on disk, needs no Railway, and never spends unless the
caller later fires a live regen.

The inventory includes both current provider-call identities and the concrete
cast/age/state/location/prop sockets they satisfy. That keeps this diagnostic
useful after reference packages began grouping several plates into one call.
"""

from __future__ import annotations

import json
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
    items = list(expected_items(sa, "references"))
    for cast in sa.nodes("cast_"):
        cast_id = _text(cast.get("cid"))
        if cast_id:
            items.append(f"cast:{cast_id}:base")
    for age in sa.nodes("age_"):
        age_id = _text(age.get("cid"))
        cast_id = _text(age.get("cast_id"))
        if not cast_id:
            cast_id = next(
                (
                    _text(cast.get("cid"))
                    for cast in sa.nodes("cast_")
                    if _belongs_to(age, _text(cast.get("cid")))
                ),
                "",
            )
        if cast_id and age_id:
            items.append(f"cast:{cast_id}:{age_id}:age")
    for state in sa.nodes("state_"):
        state_id = _text(state.get("cid"))
        cast_id = _state_parent(sa, state)
        age_id = _text(state.get("age_id"))
        if cast_id and state_id:
            items.append(
                f"cast:{cast_id}:{age_id}:{state_id}"
                if age_id
                else f"cast:{cast_id}:{state_id}"
            )
    for location in [*sa.nodes("loc_"), *sa.nodes("subloc_")]:
        location_id = _text(location.get("cid"))
        if location_id:
            items.append(f"location:{location_id}")
    for prop in sa.nodes("prop_"):
        prop_id = _text(prop.get("cid"))
        if prop_id:
            items.append(f"prop:{prop_id}")

    for item in dict.fromkeys(items):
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


# ── where a change actually lives ──────────────────────────────────────
# Clothes are state_. Hair/body are age_. Name/eyes are cast_.
# resolve_reference("Wren") returns the person. That is not the coat.

_WARDROBE_WORDS = (
    "coat", "cloak", "dress", "robe", "shirt", "jacket", "hat", "hood",
    "boot", "shoe", "trouser", "pants", "skirt", "wardrobe", "clothes",
    "clothing", "outfit", "wearing", "wear", "garment", "sleeve", "pocket",
    "uniform", "kimono", "sari", "armor", "armour", "scarf", "glove",
    "bridal", "gown", "suit", "cape", "vest", "belt",
)
_CONDITION_WORDS = (
    "wet", "soaked", "dirt", "dirty", "mud", "blood", "wound", "injured",
    "carrying", "carried", "held", "condition",
)
_AGE_WORDS = (
    "hair", "face", "height", "build", "body", "marks", "younger", "older",
    "age", "nape", "beard", "scar",
)
_IDENTITY_WORDS = (
    "name", "eyes", "skin", "genotype", "voice", "pitch", "alias", "who she is",
    "who he is",
)
_LOCATION_WORDS = (
    "location", "room", "street", "pavilion", "dusk", "set", "building",
    "interior", "exterior",
)


def classify_facet(query: str) -> str:
    """Which layer of the graph this request is about."""
    text = str(query or "").lower()
    if any(word in text for word in _WARDROBE_WORDS):
        return "wardrobe"
    if any(word in text for word in _CONDITION_WORDS):
        return "condition"
    if any(word in text for word in _AGE_WORDS):
        return "age"
    if any(word in text for word in _IDENTITY_WORDS):
        return "identity"
    if any(word in text for word in _LOCATION_WORDS):
        return "location"
    return "unknown"


def _cast_aliases(row: dict[str, Any]) -> list[str]:
    payload = _payload(row)
    names = [_text(payload.get("name") or row.get("name")), _cid(row)]
    aliases = payload.get("aliases") or row.get("aliases") or []
    if isinstance(aliases, list):
        for alias in aliases:
            if isinstance(alias, dict):
                names.append(_text(alias.get("expression") or alias.get("name")))
            else:
                names.append(_text(alias))
    return [name for name in names if name]


def _match_cast(sa: StoryAtomGraph, query: str, entity_id: str = "") -> dict[str, Any] | None:
    want = _text(entity_id)
    if want:
        for row in (*sa.cast(), *sa.extras()):
            if _cid(row) == want:
                return row
    lowered = str(query or "").lower()
    hits: list[tuple[int, dict[str, Any]]] = []
    for row in (*sa.cast(), *sa.extras()):
        for alias in _cast_aliases(row):
            token = alias.lower()
            if token and token in lowered:
                hits.append((len(token), row))
                break
    if not hits:
        return None
    hits.sort(key=lambda item: item[0], reverse=True)
    return hits[0][1]


def _wardrobe_blob(row: dict[str, Any]) -> dict[str, str]:
    payload = _payload(row)
    wardrobe = payload.get("wardrobe") if isinstance(payload.get("wardrobe"), dict) else {}
    return {
        key: _text(wardrobe.get(key))
        for key in ("headware", "headwear", "top", "bottoms", "footware", "footwear")
        if _text(wardrobe.get(key))
    }


def _garment_keys(query: str) -> list[str]:
    text = str(query or "").lower()
    return [word for word in _WARDROBE_WORDS if word in text]


def locate_change(
    sa: StoryAtomGraph,
    query: str,
    entity_id: str = "",
) -> dict[str, Any]:
    """Walk the whole graph and name the node that actually owns this change.

    Clothes live on ``state_``. A name resolve that stops at ``cast_`` is
    how Wren's coat was edited on the person and never on the outfit.
    """
    facet = classify_facet(query)
    who = _match_cast(sa, query, entity_id)
    who_id = _cid(who) if who else _text(entity_id)
    who_name = _text((_payload(who).get("name") if who else "") or who_id)
    garments = _garment_keys(query)

    ages = [
        row
        for row in sa.nodes("age_")
        if who_id and (_belongs_to(row, who_id) or _text(row.get("cast_id")) == who_id)
    ]
    states = [
        row
        for row in sa.nodes("state_")
        if who_id
        and (
            _belongs_to(row, who_id)
            or _text(row.get("cast_id")) == who_id
            or any(_belongs_to(row, _cid(age)) for age in ages)
        )
    ]

    hits: list[dict[str, Any]] = []
    if facet in {"wardrobe", "condition", "unknown"}:
        for row in states:
            wardrobe = _wardrobe_blob(row)
            blob = " ".join(wardrobe.values()).lower()
            condition = _text(row.get("condition") or _payload(row).get("condition"))
            score = 1
            matched_field = "wardrobe.top" if wardrobe.get("top") else "wardrobe"
            if garments and any(word in blob for word in garments):
                score = 10
                for key, value in wardrobe.items():
                    if any(word in value.lower() for word in garments):
                        matched_field = f"wardrobe.{key}"
                        break
            if facet == "condition":
                matched_field = "condition"
                score = 8 if condition else 2
            hits.append(
                {
                    "cid": _cid(row),
                    "kind": "state",
                    "name": _text(row.get("name") or row.get("label")),
                    "field": matched_field,
                    "current": wardrobe if facet != "condition" else condition,
                    "score": score,
                    "write": {
                        "tool": "update_graph_node",
                        "node_type": "state",
                        "node_id": _cid(row),
                        "updates_hint": (
                            {"wardrobe": {matched_field.split(".", 1)[-1]: "<new garment text>"}}
                            if facet != "condition"
                            else {"condition": "<new condition text>"}
                        ),
                    },
                    "media": {
                        "tool": "update_entity_reference_and_propagate",
                        "entity_kind": "cast",
                        "entity_id": who_id,
                        "state_tag": _cid(row),
                        "regenerate_reference": True,
                        "reference_edit_prompt": _text(query),
                        "propagate": True,
                    },
                }
            )
    if facet == "age" and ages:
        for row in ages:
            payload = _payload(row)
            field = "hair" if "hair" in str(query).lower() else "face" if "face" in str(query).lower() else "build"
            hits.append(
                {
                    "cid": _cid(row),
                    "kind": "age",
                    "name": _text(payload.get("band") or row.get("band")),
                    "field": field,
                    "current": _text(payload.get(field)),
                    "score": 8,
                    "write": {
                        "tool": "update_graph_node",
                        "node_type": "age",
                        "node_id": _cid(row),
                        "updates_hint": {field: "<new text>"},
                    },
                    "media": {
                        "tool": "update_entity_reference_and_propagate",
                        "entity_kind": "cast",
                        "entity_id": who_id,
                        "reference_edit_prompt": _text(query),
                    },
                }
            )
    if facet == "identity" and who:
        hits.append(
            {
                "cid": who_id,
                "kind": "cast",
                "name": who_name,
                "field": "identity",
                "current": _text(_payload(who).get("name")),
                "score": 8,
                "write": {
                    "tool": "update_graph_node",
                    "node_type": "cast",
                    "node_id": who_id,
                    "updates_hint": {"name": "<new text>"},
                },
            }
        )

    hits.sort(key=lambda item: int(item.get("score") or 0), reverse=True)
    owner = hits[0] if hits else None
    law = (
        "Clothes, coats, dresses, outfits, shoes, hats live on state_ wardrobe. "
        "Never write those fields onto the cast_. The cast is the person. "
        "The state is what they are wearing in this stretch of the story."
    )
    return {
        "ok": bool(owner),
        "query": _text(query),
        "facet": facet,
        "who": {"cid": who_id, "name": who_name} if who_id else None,
        "law": law,
        "owner": owner,
        "also_on_this_person": [
            {
                "cid": item["cid"],
                "kind": item["kind"],
                "field": item["field"],
                "current": item["current"],
            }
            for item in hits
        ],
        "do_not": (
            f"Do not call update_graph_node on {who_id} for clothes. "
            "Do not call update_entity_reference_and_propagate without state_tag "
            "when the owner is a state_."
            if facet in {"wardrobe", "condition", "unknown"}
            else ""
        ),
        "next": (
            "1) update_graph_node on owner.cid with the real field. "
            "2) update_entity_reference_and_propagate with state_tag=that state_ "
            "and regenerate_reference=true (the STATE plate, not the cast base). "
            "Verify wardrobe.top then the variant file."
        ),
    }


def _merge_fields(bag: dict[str, Any], updates: dict[str, Any]) -> dict[str, Any]:
    out = dict(bag)
    for key, value in updates.items():
        if isinstance(out.get(key), dict) and isinstance(value, dict):
            out[key] = {**out[key], **value}
        else:
            out[key] = value
    return out


def _patch_json_node(path: Path, node_id: str, updates: dict[str, Any]) -> bool:
    if not path.is_file():
        return False
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    nodes = payload.get("nodes") if isinstance(payload, dict) else None
    if not isinstance(nodes, list):
        return False
    want = _text(node_id)
    changed = False
    for node in nodes:
        if not isinstance(node, dict):
            continue
        if _text(node.get("cid") or node.get("id")) != want:
            continue
        if isinstance(node.get("fields"), dict):
            node["fields"] = _merge_fields(node["fields"], updates)
        else:
            for key, value in _merge_fields(node, updates).items():
                node[key] = value
        changed = True
        break
    if not changed:
        return False
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return True


def _patch_v5_nested_state(project_dir: Path, node_id: str, updates: dict[str, Any]) -> bool:
    path = Path(project_dir) / "graph" / "narrative_graph.v5.json"
    if not path.is_file():
        return False
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    want = _text(node_id)
    changed = False
    for age in payload.get("ages") or []:
        if not isinstance(age, dict):
            continue
        if want.startswith("age_") and _text(age.get("age_id")) == want:
            if "physiological" in updates and isinstance(age.get("physiological"), dict):
                age["physiological"] = _merge_fields(age["physiological"], updates["physiological"])
            else:
                for key, value in updates.items():
                    if key in {"hair", "face", "height", "build", "marks"}:
                        phys = age.setdefault("physiological", {})
                        if isinstance(phys, dict):
                            phys[key] = value
                            changed = True
            changed = True
        for state in age.get("states") or []:
            if not isinstance(state, dict):
                continue
            if _text(state.get("state_id")) != want:
                continue
            if isinstance(updates.get("wardrobe"), dict):
                current = state.get("wardrobe") if isinstance(state.get("wardrobe"), dict) else {}
                state["wardrobe"] = {**current, **updates["wardrobe"]}
            if "condition" in updates:
                state["description"] = updates["condition"]
            changed = True
    if not changed:
        return False
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return True


def patch_owning_fields(
    project_dir: Path | str,
    node_id: str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    """Write the change on the node that owns it (state_ wardrobe, age_ body)."""
    root = Path(project_dir)
    want = _text(node_id)
    if not want or not isinstance(updates, dict) or not updates:
        return {"ok": False, "error": "node_id and updates are required"}
    sa = open_project(root)
    written: list[str] = []
    if sa.sandbox_dir:
        graph_dir = Path(sa.sandbox_dir) / "graph"
        for path in [graph_dir / "project_graph.json", *sorted(graph_dir.glob("project_graph.*.json"))]:
            if _patch_json_node(path, want, updates):
                written.append(str(path))
    if _patch_v5_nested_state(root, want, updates):
        written.append(str(root / "graph" / "narrative_graph.v5.json"))
    if not written:
        return {
            "ok": False,
            "error": f"could not write {want} — no matching state_/age_ node in the graph",
        }
    verify = open_project(root)
    row = next((item for item in [*verify.nodes("state_"), *verify.nodes("age_")] if _cid(item) == want), None)
    return {
        "ok": True,
        "node_id": want,
        "updated": sorted(updates.keys()),
        "written": written,
        "readback": _payload(row) if row else {},
    }


__all__ = [
    "apply_lineage",
    "contact_tree",
    "inventory",
    "missing",
    "open_project",
    "plan_lineage",
    "plan_state",
]
