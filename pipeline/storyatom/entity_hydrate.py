"""Put Story Atom's people, places and things where the render path looks.

``media_runtime.render_references`` iterates ``graph.cast``, ``graph.ages``,
``graph.locations`` and ``graph.props``. Featured ``cast_``, walk-on ``xtr_``
and crowd ``crd_`` all land on ``graph.cast`` (extras keep the cast image
cascade; crowds are one group plate). Those lists used to be filled by
translating Story Atom into ``narrative_graph.v5.json`` — so when the translate
produced nothing, the renderer had nothing to draw, and a project whose people
Story Atom had fully written rendered zero images with no error anywhere.

This fills the same lists straight from the Story Atom graph. It is NOT a
translate: nothing is re-authored, reshaped into a second schema, or validated
against one. Each node carries across the fields the renderer actually reads,
and anything Story Atom did not write stays empty rather than being invented.

Only identity is bridged. Generated media — ``reference_artifact_ids``,
``base_reference_artifact_id`` — is deliberately left untouched, because that
is production state the renderer owns and a hydrate must never overwrite it.
An existing node keeps its artifacts and gains any authored fields it lacked.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    return "" if value in (None, [], {}) else str(value).strip()


def _str_map(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {str(k): _text(v) for k, v in value.items() if _text(v)}


def _states_for(rows: list[dict[str, Any]], *, age_id: str = "") -> list[Any]:
    from pipeline.graph.v5.models import EntityState

    states: list[EntityState] = []
    for row in rows:
        state_id = _text(row.get("cid"))
        if not state_id:
            continue
        condition = _text(row.get("condition"))
        states.append(
            EntityState(
                state_id=state_id,
                age_id=age_id,
                label=_text(row.get("name")) or _text(row.get("label")) or state_id,
                description=condition or _text(row.get("name")),
                trigger=_text(row.get("cause")),
                wardrobe=_str_map(row.get("wardrobe")),
                appearance_delta=condition,
            )
        )
    return states


def _genotype(row: dict[str, Any]) -> dict[str, str]:
    raw = row.get("genotype")
    if isinstance(raw, str) and raw.strip():
        return {"species": raw.strip()}
    return _str_map(raw)


def _merge_states_onto_age(age: Any, sa_rows: list[dict[str, Any]]) -> int:
    """Attach or refresh ``states_agent`` plates without dropping media ids."""
    incoming = _states_for(sa_rows, age_id=_text(getattr(age, "age_id", "")))
    if not incoming:
        return 0
    by_id = {
        _text(getattr(item, "state_id", "")): item
        for item in list(getattr(age, "states", None) or [])
        if _text(getattr(item, "state_id", ""))
    }
    added = 0
    for state in incoming:
        current = by_id.get(state.state_id)
        if current is None:
            by_id[state.state_id] = state
            added += 1
            continue
        updates = {
            "label": state.label or current.label,
            "description": state.description or current.description,
            "trigger": state.trigger or current.trigger,
            "wardrobe": state.wardrobe or current.wardrobe,
            "appearance_delta": state.appearance_delta or current.appearance_delta,
        }
        if hasattr(current, "model_copy"):
            by_id[state.state_id] = current.model_copy(update=updates)
        else:
            for key, value in updates.items():
                setattr(current, key, value)
    age.states = list(by_id.values())
    return added


def _append_age(
    graph: Any,
    have_ages: set[str],
    added: dict[str, int],
    age_row: dict[str, Any],
    parent_id: str,
    states_by_age: dict[str, list[dict[str, Any]]],
    states_by_cast: dict[str, list[dict[str, Any]]] | None = None,
) -> None:
    from pipeline.graph.v5.models import CastAgeNode

    age_id = _text(age_row.get("cid"))
    if not age_id:
        return
    sa_states = list(states_by_age.get(age_id) or [])
    extras = (states_by_cast or {}).get(parent_id) or []
    if extras and not sa_states:
        sa_states = list(extras)
    if age_id in have_ages:
        existing = next(
            (item for item in (getattr(graph, "ages", None) or []) if item.age_id == age_id),
            None,
        )
        if existing is not None:
            _merge_states_onto_age(existing, sa_states)
        return
    graph.ages.append(
        CastAgeNode(
            age_id=age_id,
            cast_id=parent_id,
            source_age_id=age_id,
            label=_text(age_row.get("band")) or _text(age_row.get("label")) or age_id,
            physiological=_str_map(
                {
                    key: age_row.get(key)
                    for key in ("build", "height", "face", "hair", "marks")
                }
            ),
            states=_states_for(sa_states, age_id=age_id),
        )
    )
    have_ages.add(age_id)
    added["ages"] += 1


def hydrate_entities_from_storyatom(graph: Any, project_dir: Path | str) -> dict[str, int]:
    """Fill the runtime graph's entity lists from Story Atom. Returns counts.

    Existing nodes are preserved: only entities Story Atom knows about and the
    graph does not are added, so re-running is safe and never discards media
    already rendered against an id.
    """
    from pipeline.graph.v5.models import CastNode, LocationNode, PropNode, SubLocationNode
    from pipeline.storyatom.location_degree_views import (
        camera_views_from_degree_bags,
        primary_degree_family,
    )
    from pipeline.storyatom.v15_graph import (
        _nodes_by_prefix,
        _parent_from_edges,
        find_sandbox_dir,
        load_project_graph,
    )

    added = {
        "cast": 0,
        "extras": 0,
        "crowds": 0,
        "ages": 0,
        "locations": 0,
        "sublocations": 0,
        "props": 0,
    }

    # `_graph()` is called many times per render, so the quiet paths log at
    # DEBUG. Only an actual hydration is worth a line at INFO.
    sandbox = find_sandbox_dir(Path(project_dir))
    if sandbox is None:
        logger.debug("entity_hydrate_no_sandbox project_dir=%s", project_dir)
        return added
    sa = load_project_graph(sandbox)
    if not sa:
        logger.debug("entity_hydrate_graph_unreadable sandbox=%s", sandbox)
        return added

    have_cast = {node.cast_id for node in graph.cast}
    have_ages = {node.age_id for node in (getattr(graph, "ages", None) or [])}
    have_locations = {node.location_id for node in graph.locations}
    have_sublocations = {
        node.location_id for node in (getattr(graph, "sublocations", None) or [])
    }
    have_props = {node.prop_id for node in graph.props}

    # Ages, grouped by the cast member they belong to. The edge carries machine
    # ids — the rehydrated copy substitutes names and would bind to nothing.
    ages_by_cast: dict[str, list[dict[str, Any]]] = {}
    for row in _nodes_by_prefix(sa, "age_"):
        edges = row.get("edges")
        parent = ""
        if isinstance(edges, list):
            for edge in edges:
                if isinstance(edge, dict) and edge.get("type") == "belongs_to":
                    parent = _text(edge.get("to"))
                    break
        if parent:
            ages_by_cast.setdefault(parent, []).append(row)

    states_by_age: dict[str, list[dict[str, Any]]] = {}
    states_by_cast: dict[str, list[dict[str, Any]]] = {}
    for row in _nodes_by_prefix(sa, "state_"):
        age_id = _text(row.get("age_id"))
        cast_id = _text(row.get("cast_id"))
        if age_id:
            states_by_age.setdefault(age_id, []).append(row)
        elif cast_id:
            states_by_cast.setdefault(cast_id, []).append(row)

    for row in _nodes_by_prefix(sa, "cast_"):
        cast_id = _text(row.get("cid"))
        if not cast_id:
            continue
        age_rows = ages_by_cast.get(cast_id, [])
        if cast_id not in have_cast:
            graph.cast.append(
                CastNode(
                    cast_id=cast_id,
                    name=_text(row.get("name")) or cast_id,
                    role=_text(row.get("role")),
                    description=_text(row.get("station")),
                    genotype=_str_map(row.get("genotype")),
                    phenotype=_str_map(row.get("color")),
                    age_ids=[_text(a.get("cid")) for a in age_rows if _text(a.get("cid"))],
                )
            )
            have_cast.add(cast_id)
            added["cast"] += 1

        for age_row in age_rows:
            _append_age(
                graph, have_ages, added, age_row, cast_id, states_by_age, states_by_cast
            )

    for row in _nodes_by_prefix(sa, "xtr_"):
        extra_id = _text(row.get("cid"))
        if not extra_id:
            continue
        appearance = _text(row.get("appearance")) or _text(row.get("description"))
        genotype = _genotype(row)
        age_rows = ages_by_cast.get(extra_id, [])
        if extra_id not in have_cast:
            graph.cast.append(
                CastNode(
                    cast_id=extra_id,
                    name=_text(row.get("label") or row.get("name")) or extra_id,
                    role=_text(row.get("role")) or "extra",
                    description=appearance,
                    tier="extra",
                    species=_text(genotype.get("species")),
                    genotype=genotype,
                    phenotype=_str_map(row.get("color")),
                    age_ids=[_text(a.get("cid")) for a in age_rows if _text(a.get("cid"))],
                )
            )
            have_cast.add(extra_id)
            added["extras"] += 1
        for age_row in age_rows:
            _append_age(
                graph, have_ages, added, age_row, extra_id, states_by_age, states_by_cast
            )

    for row in _nodes_by_prefix(sa, "crd_"):
        crowd_id = _text(row.get("cid"))
        if not crowd_id or crowd_id in have_cast:
            continue
        appearance = _text(row.get("appearance")) or _text(row.get("description"))
        how_many = _text(row.get("how_many"))
        genotype = _genotype(row)
        for key in ("branch", "scale", "occasion"):
            val = _text(row.get(key))
            if val:
                genotype[key] = val
        place = row.get("place")
        if isinstance(place, dict) and place.get("expression"):
            genotype["place"] = _text(place.get("expression"))
        elif isinstance(place, str) and place.strip():
            genotype["place"] = place.strip()
        if how_many:
            genotype["how_many"] = how_many
        graph.cast.append(
            CastNode(
                cast_id=crowd_id,
                name=_text(row.get("label") or row.get("name")) or crowd_id,
                role="crowd",
                description=appearance,
                tier="crowd",
                species=_text(genotype.get("species")),
                genotype=genotype,
                phenotype={},
            )
        )
        have_cast.add(crowd_id)
        added["crowds"] += 1

    for row in _nodes_by_prefix(sa, "loc_"):
        location_id = _text(row.get("cid"))
        if not location_id or location_id in have_locations:
            continue
        graph.locations.append(
            LocationNode(
                location_id=location_id,
                name=_text(row.get("name")) or location_id,
                description=_text(row.get("description")),
                camera_views=camera_views_from_degree_bags(
                    location_id=location_id,
                    row=row,
                    view_class="environment",
                ),
            )
        )
        have_locations.add(location_id)
        added["locations"] += 1

    if getattr(graph, "sublocations", None) is None:
        graph.sublocations = []

    for row in _nodes_by_prefix(sa, "subloc_"):
        sub_id = _text(row.get("cid"))
        if not sub_id or sub_id in have_sublocations:
            continue
        parent_id = _parent_from_edges(row, sa) or _text(row.get("parent"))
        if not parent_id.startswith("loc_"):
            # An unattached room is still a real space. Park it under itself
            # rather than dropping the tour.
            parent_id = parent_id or sub_id
        family = primary_degree_family(row)
        if row.get("has_interior") and not row.get("has_exterior"):
            space = "interior"
        elif row.get("has_exterior") and not row.get("has_interior"):
            space = "exterior"
        elif family == "radial":
            space = "interior"
        elif family == "orbital":
            space = "exterior"
        else:
            space = ""
        graph.sublocations.append(
            SubLocationNode(
                location_id=sub_id,
                parent_location_id=parent_id,
                name=_text(row.get("name")) or sub_id,
                description=_text(row.get("description")),
                space_kind=space,
                camera_views=camera_views_from_degree_bags(
                    location_id=sub_id,
                    row=row,
                    view_class=space or "environment",
                ),
            )
        )
        have_sublocations.add(sub_id)
        added["sublocations"] += 1

    for row in _nodes_by_prefix(sa, "prop_"):
        prop_id = _text(row.get("cid"))
        if not prop_id or prop_id in have_props:
            continue
        graph.props.append(
            PropNode(
                prop_id=prop_id,
                name=_text(row.get("name")) or prop_id,
                appearance=_text(row.get("description")),
                function=_text(row.get("function")),
            )
        )
        added["props"] += 1

    if any(added.values()):
        logger.info(
            "entity_hydrate_from_storyatom sandbox=%s cast=%d extras=%d crowds=%d ages=%d locations=%d sublocations=%d props=%d",
            sandbox,
            added["cast"],
            added["extras"],
            added["crowds"],
            added["ages"],
            added["locations"],
            added["sublocations"],
            added["props"],
        )
    return added


__all__ = ["hydrate_entities_from_storyatom"]
