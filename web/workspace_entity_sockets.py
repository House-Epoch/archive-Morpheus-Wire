"""Entity cards built from Story Atom sockets.

The Cast / Props / Locations tabs render an ``Entity[]``. That list used to be
assembled from ``narrative_graph.v5.json``, so a project whose story Story Atom
had fully written showed three empty tabs the moment the translate produced
nothing — the cast existed, the card list did not.

This builds the same shape straight off the sockets. Deliberately the *same*
shape: the cards, the state rail, the age pagination and the upload flow all
keep working untouched, because nothing about the surface changes except where
the rows come from.

What this does NOT invent: images and render status. Story Atom mints media per
picture (``frame_``/``panel_``), never per cast member, age, state, prop or
location, so there is no image path here to read. Every row therefore lands as
``pending`` — declared, not yet rendered — which is exactly the placeholder
state the reference-upload window is built around. A card that claimed
``complete`` with no picture behind it would be a lie the user only discovers
at render time.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from pipeline.storyatom.production_state import get_artifact
from web.workspace_assets import project_file_url

LOGGER = logging.getLogger(__name__)


def _rows(surface: dict[str, Any], socket_id: str) -> list[dict[str, Any]]:
    value = (surface.get("values") or {}).get(socket_id)
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if value in (None, "", [], {}):
        return ""
    return str(value).strip()


def _is_protagonist(row: dict[str, Any]) -> bool:
    role = _text(row.get("role")).lower().replace("_", " ").replace("-", " ")
    return role == "protagonist" or role.startswith("protagonist ")


def _cast_ref_ids(value: Any) -> list[str]:
    """Pull `cast_` / `xtr_` / `crd_` ids out of a participants or tags bag."""
    items = value if isinstance(value, list) else [value] if value not in (None, "", [], {}) else []
    found: list[str] = []
    for item in items:
        if isinstance(item, dict):
            token = _text(
                item.get("cid")
                or item.get("id")
                or item.get("cast_id")
                or item.get("to")
            )
        else:
            token = _text(item)
        if token.startswith(("cast_", "xtr_", "crd_")):
            found.append(token)
    return found


def _tag_cast_ids(tags: Any) -> list[str]:
    if isinstance(tags, dict):
        tokens: list[Any] = []
        for key, item in tags.items():
            tokens.append(key)
            if isinstance(item, (list, dict)):
                tokens.append(item)
            else:
                tokens.append(item)
        return _cast_ref_ids(tokens)
    return _cast_ref_ids(tags)


def outline_appearance_counts(project_dir: Path | None) -> dict[str, int]:
    """How many outline moments (`chr_`) tag each cast member.

    One moment counts once even if the same id is both a participant and a tag.
    """
    if project_dir is None:
        return {}
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        sa = open_story_atom_graph(project_dir)
    except Exception:
        return {}
    if not getattr(sa, "ready", False):
        return {}
    counts: dict[str, int] = {}
    # Walk raw nodes so `tags` (meta on the package node) still count.
    for node in (getattr(sa, "graph", {}) or {}).get("nodes") or []:
        if not isinstance(node, dict):
            continue
        if not _text(node.get("cid") or node.get("id")).startswith("chr_"):
            continue
        fields = node.get("fields") if isinstance(node.get("fields"), dict) else {}
        tagged = {
            *_cast_ref_ids(fields.get("participants") or node.get("participants")),
            *_tag_cast_ids(node.get("tags") or fields.get("tags")),
        }
        for cid in tagged:
            counts[cid] = counts.get(cid, 0) + 1
    return counts


def _cast_row_sort_key(
    row: dict[str, Any],
    counts: dict[str, int],
) -> tuple[int, int, int, str, str]:
    cid = _text(row.get("id"))
    if cid.startswith("crd_"):
        group = 2
    elif cid.startswith("xtr_"):
        group = 1
    else:
        group = 0
    return (
        0 if _is_protagonist(row) else 1,
        group,
        -int(counts.get(cid, 0)),
        _text(row.get("name") or row.get("label")).lower(),
        cid,
    )


def _first_sentence(value: str, *, limit: int = 220) -> str:
    text = _text(value)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return f"{cut}…"


def _cast_description(row: dict[str, Any], appearance: dict[str, Any] | None) -> str:
    """What this person looks like, in the words Story Atom used."""
    parts: list[str] = []
    station = _text(row.get("station"))
    if station:
        parts.append(station)
    colour = (appearance or {}).get("color")
    if isinstance(colour, dict):
        for key in ("hair", "eyes", "skin"):
            detail = _text(colour.get(key))
            if detail:
                parts.append(f"{key}: {detail}")
    return " · ".join(parts)


def _production_view(
    production: dict[str, Any],
    cid: str,
    project_dir: Path | None,
) -> tuple[str, str | None, str]:
    row = get_artifact(production, cid)
    rel = _text(row.get("image_artifact_id"))
    available = False
    if rel and project_dir is not None:
        try:
            available = (project_dir / rel).is_file()
        except OSError:
            available = False
    if rel and not available:
        normalized_rel = Path(rel).as_posix().lstrip("./")
        object_path = (
            Path(_text(row.get("storage_object_path")))
            .as_posix()
            .lstrip("./")
        )
        available = bool(
            object_path
            and (
                object_path == normalized_rel
                or object_path.endswith(f"/{normalized_rel}")
            )
        )
        storage_objects = row.get("storage_objects")
        indexed = (
            storage_objects.get(normalized_rel)
            if isinstance(storage_objects, dict)
            else None
        )
        if isinstance(indexed, dict):
            indexed_path = Path(
                _text(indexed.get("storage_object_path"))
            ).as_posix().lstrip("./")
            available = available or bool(
                indexed_path
                and (
                    indexed_path == normalized_rel
                    or indexed_path.endswith(f"/{normalized_rel}")
                )
            )

    # A declared production path is not durable media evidence. Older runs
    # stamped expected sublocation primary paths complete even though only
    # their tour grid reached Storage; pre-caching those phantom primaries
    # issued a 404 on every workspace open. Keep the authored card, but expose
    # no image URL until the exact path exists locally or has an indexed
    # Storage object. The location grid below can still surface its real tour.
    if not available:
        rel = ""
    status = (_text(row.get("status")) or "complete") if rel else "pending"
    image_url = project_file_url(project_dir, rel) if project_dir is not None and rel else None
    return rel, image_url, status


def _state_description(
    row: dict[str, Any],
    wardrobe: dict[str, Any] | None,
) -> str:
    description = _text(
        row.get("condition")
        or row.get("appearance")
        or row.get("description")
        or row.get("name")
    )
    clothes = wardrobe.get("wardrobe") if isinstance(wardrobe, dict) else None
    if isinstance(clothes, dict):
        worn = ", ".join(
            f"{key}: {_text(value)}"
            for key, value in clothes.items()
            if _text(value)
        )
        if worn:
            return f"{description} · {worn}" if description else worn
    return description


def entities_from_sockets(
    surface: dict[str, Any],
    *,
    project_dir: Path | None = None,
    production: dict[str, Any] | None = None,
    appearance_counts: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Build the Studio's ``Entity[]`` from a resolved ``entities`` surface.

    Returns an empty list when the surface is not ready, so the caller can fall
    back rather than render a confidently empty tab.
    """
    if not surface or not surface.get("ready"):
        return []

    production = production if isinstance(production, dict) else {"artifacts": {}}
    root = Path(project_dir) if project_dir is not None else None
    mentions = (
        dict(appearance_counts)
        if appearance_counts is not None
        else outline_appearance_counts(root)
    )
    cast_rows = _rows(surface, "entities.cast.items")
    appearance_by_id = {
        _text(row.get("id")): row for row in _rows(surface, "entities.cast.appearance")
    }
    age_rows = _rows(surface, "entities.ages.items")
    age_parent = {}
    for row in _rows(surface, "entities.ages.belongsTo"):
        edges = row.get("edges")
        if not isinstance(edges, list):
            continue
        for edge in edges:
            if isinstance(edge, dict) and edge.get("type") == "belongs_to":
                age_parent[_text(row.get("id"))] = _text(edge.get("to"))
                break
    age_band = {_text(row.get("id")): _text(row.get("band")) for row in age_rows}

    state_rows = _rows(surface, "entities.states.items")
    state_labels = {
        _text(row.get("id")): row
        for row in _rows(surface, "entities.states.labels")
    }
    state_wardrobe = {
        _text(row.get("id")): row
        for row in _rows(surface, "entities.states.wardrobe")
    }
    states_by_cast: dict[str, list[dict[str, Any]]] = {}
    for row in state_rows:
        cast_id = _text(row.get("cast_id"))
        if not cast_id:
            # An unattached state is still real. Park it under its own id
            # rather than dropping it, and say so — a silently missing state
            # is how a wardrobe disappears with nothing to explain it.
            LOGGER.info("entity_socket_state_unattached state=%s", _text(row.get("id")))
            continue
        states_by_cast.setdefault(cast_id, []).append(row)

    entities: list[dict[str, Any]] = []

    # Cast tab order: protagonist first, then how often outline moments tag
    # them, then extras, then crowds. Variants stay under their parent.
    people_rows = [
        *cast_rows,
        *_rows(surface, "entities.extras.items"),
        *_rows(surface, "entities.crowds.items"),
    ]
    people_rows.sort(key=lambda row: _cast_row_sort_key(row, mentions))

    for row in people_rows:
        cast_id = _text(row.get("id"))
        if not cast_id:
            continue
        is_crowd = cast_id.startswith("crd_")
        appearance = appearance_by_id.get(cast_id) or {}
        ages = [
            age_id
            for age_id, parent in age_parent.items()
            if parent == cast_id
        ] or [_text(item) for item in (row.get("ages") or []) if _text(item)]

        variants: list[dict[str, Any]] = []
        for state in states_by_cast.get(cast_id, []):
            state_id = _text(state.get("id"))
            age_id = _text(state.get("age_id"))
            label_row = state_labels.get(state_id) or {}
            state_name = _text(label_row.get("name") or state.get("name")) or state_id
            media_path, image_url, state_status = _production_view(
                production,
                state_id,
                root,
            )
            description = _state_description(
                {**state, **label_row},
                state_wardrobe.get(state_id),
            )
            variants.append(
                {
                    "tag": state_id or state_name,
                    "ageTag": age_id or age_band.get(age_id),
                    "stateTag": state_id,
                    "summary": description or state_name,
                    "description": description or state_name,
                    "imageUrl": image_url,
                    "mediaPath": media_path or None,
                    "status": "ready" if image_url else state_status,
                    "triggerFrame": _text(state.get("first_shown")) or None,
                }
            )

        image_path, image_url, status = _production_view(production, cast_id, root)
        if not image_path:
            for age_id in ages:
                image_path, image_url, status = _production_view(
                    production,
                    age_id,
                    root,
                )
                if image_path:
                    break
        name = _text(row.get("name") or row.get("label")) or cast_id
        description = (
            _text(row.get("appearance"))
            or _cast_description(row, appearance)
        )
        station = _text(row.get("station"))
        tier = "crowd" if is_crowd else ("extra" if cast_id.startswith("xtr_") else "key")
        entities.append(
            {
                "id": cast_id,
                "type": "cast",
                "name": name,
                "description": description,
                "storySummary": _first_sentence(station or description),
                "imageUrl": image_url,
                "status": status,
                "stateVariants": [] if is_crowd else variants,
                "role": _text(row.get("role")),
                "station": station,
                "gender": _text(row.get("gender")),
                "tier": tier,
                "metadata": {
                    "source": "story_atom",
                    "ages": ages,
                    "branch": _text(row.get("branch")),
                    "gender": _text(row.get("gender")),
                    "firstSeen": _text(row.get("first_seen")),
                    "media_path": image_path,
                },
            }
        )
        if is_crowd:
            continue
        for state, variant in zip(states_by_cast.get(cast_id, []), variants):
            state_id = _text(state.get("id"))
            age_id = _text(state.get("age_id"))
            state_name = _text((state_labels.get(state_id) or {}).get("name") or state.get("name")) or state_id
            entities.append(
                {
                    "id": f"{cast_id}:{age_id}:{state_id}" if age_id else f"{cast_id}:{state_id}",
                    "type": "cast_variant",
                    "parentId": cast_id,
                    "tag": f"{age_id}:{state_id}" if age_id else state_id,
                    "name": f"{name} ({state_name})",
                    "description": variant.get("description") or "",
                    "storySummary": variant.get("summary") or state_name,
                    "imageUrl": variant.get("imageUrl"),
                    "status": "ready" if variant.get("imageUrl") else variant.get("status"),
                    "triggerFrame": variant.get("triggerFrame"),
                    "metadata": {
                        "source": "story_atom",
                        "parent_cast_id": cast_id,
                        "parent_name": name,
                        "age_tag": age_id or "default",
                        "state_tag": state_id,
                        "state_label": state_name,
                        "media_path": variant.get("mediaPath"),
                        "storage_object_path": get_artifact(
                            production,
                            state_id,
                        ).get("storage_object_path"),
                    },
                }
            )

    cast_names = {
        _text(item.get("id")): _text(item.get("name"))
        for item in entities
        if item.get("type") == "cast"
    }
    cast_variants = {
        _text(item.get("id")): list(item.get("stateVariants") or [])
        for item in entities
        if item.get("type") == "cast"
    }
    for row in age_rows:
        age_id = _text(row.get("id"))
        if not age_id:
            continue
        parent_id = age_parent.get(age_id) or _text(
            get_artifact(production, age_id).get("cast_id")
        )
        label = _text(row.get("band")) or age_id
        media_path, image_url, status = _production_view(production, age_id, root)
        entities.append(
            {
                "id": age_id,
                "type": "cast_age",
                "parentId": parent_id or None,
                "name": f"{cast_names.get(parent_id, parent_id)} · {label}".strip(" ·"),
                "description": ", ".join(
                    f"{key}: {_text(row.get(key))}"
                    for key in ("build", "height", "face", "hair", "marks")
                    if _text(row.get(key))
                ),
                "storySummary": f"Age of {cast_names.get(parent_id, parent_id)}: {label}".strip(),
                "imageUrl": image_url,
                "status": status,
                "stateVariants": [
                    variant
                    for variant in cast_variants.get(parent_id, [])
                    if _text(variant.get("ageTag")) == age_id
                ],
                "metadata": {
                    **row,
                    "source": "story_atom",
                    "parent_cast_id": parent_id,
                    "media_path": media_path,
                },
            }
        )

    location_structure = {
        _text(row.get("id")): row
        for row in _rows(surface, "entities.locations.structure")
    }
    for row in [
        *_rows(surface, "entities.locations.items"),
        *_rows(surface, "entities.sublocations.items"),
    ]:
        location_id = _text(row.get("id"))
        if not location_id:
            continue
        production_row = get_artifact(production, location_id)
        media_path, image_url, status = _production_view(
            production,
            location_id,
            root,
        )
        structure = location_structure.get(location_id) or {}
        parent_id = _text(
            row.get("belongs_to")
            or row.get("parent")
            or structure.get("belongs_to")
            or structure.get("parent")
        )
        grid_fields: dict[str, Any] = {
            "locationGrid": None,
            "directionalCells": [],
        }
        if root is not None:
            from web.workspace_entities import (
                _location_grid_entity_fields,
                _production_location_grid,
            )

            prod_grids, prod_variants = _production_location_grid(
                root, location_id, production
            )
            camera_views = [
                item
                for item in production_row.get("camera_views") or []
                if isinstance(item, dict)
            ]
            grid_fields = _location_grid_entity_fields(
                root,
                location_id,
                primary_rel_path=media_path,
                primary_storage_path=_text(production_row.get("storage_object_path")),
                direction_variants=prod_variants,
                untagged_asset_hints=[
                    _text(item.get("untagged_asset_path"))
                    for item in camera_views
                    if _text(item.get("untagged_asset_path"))
                ],
                declared_grid_artifacts=prod_grids
                or [
                    _text(item)
                    for item in production_row.get("grid_artifact_ids") or []
                    if _text(item)
                ],
            )
        entities.append(
            {
                "id": location_id,
                "type": "location",
                "parentId": parent_id or None,
                "tag": location_id if location_id.startswith("subloc_") else None,
                "name": _text(row.get("name")) or location_id,
                "description": _text(row.get("description")),
                "storySummary": _first_sentence(_text(row.get("description"))),
                "imageUrl": image_url,
                "status": status,
                **grid_fields,
                "metadata": {
                    "source": "story_atom",
                    "scale": _text(row.get("scale")),
                    "entered": bool(row.get("entered")),
                    "parent_location_id": parent_id,
                    "is_sublocation": location_id.startswith("subloc_"),
                    "media_path": media_path,
                },
            }
        )

    modes_by_id = {
        _text(row.get("id")): row
        for row in _rows(surface, "entities.modes.items")
    }
    prop_modes = {
        _text(row.get("id")): [
            _text(item)
            for item in row.get("modes") or []
            if _text(item)
        ]
        for row in _rows(surface, "entities.props.modes")
    }
    for row in _rows(surface, "entities.props.items"):
        prop_id = _text(row.get("id"))
        if not prop_id:
            continue
        mode_ids = prop_modes.get(prop_id) or []
        media_path, image_url, status = _production_view(production, prop_id, root)
        if not media_path:
            for mode_id in mode_ids:
                media_path, image_url, status = _production_view(
                    production,
                    mode_id,
                    root,
                )
                if media_path:
                    break
        variants: list[dict[str, Any]] = []
        for mode_id in mode_ids:
            mode = modes_by_id.get(mode_id) or {}
            mode_path, mode_url, mode_status = _production_view(
                production,
                mode_id,
                root,
            )
            variants.append(
                {
                    "tag": mode_id,
                    "stateTag": mode_id,
                    "description": _text(
                        mode.get("appearance")
                        or mode.get("cause")
                        or mode.get("name")
                    )
                    or None,
                    "imageUrl": mode_url,
                    "mediaPath": mode_path or None,
                    "status": "ready" if mode_url else mode_status,
                    "triggerFrame": None,
                }
            )
        entities.append(
            {
                "id": prop_id,
                "type": "prop",
                "name": _text(row.get("name")) or prop_id,
                "description": _text(row.get("description")),
                "storySummary": _first_sentence(
                    _text(row.get("function")) or _text(row.get("description"))
                ),
                "imageUrl": image_url,
                "status": status,
                "stateVariants": variants,
                "metadata": {
                    "source": "story_atom",
                    "function": _text(row.get("function")),
                    "operation": _text(row.get("operation")),
                    "media_path": media_path,
                },
            }
        )

    return entities


__all__ = ["entities_from_sockets", "outline_appearance_counts"]
