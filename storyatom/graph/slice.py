"""DAG context slices for agent calls.

Plan rule: give each model call only its node, ancestors, participating entities,
adjacent continuity, and original source excerpt — not the entire graph.
"""

from __future__ import annotations

from typing import Any


def thin_entity(node: dict[str, Any] | None, *, keys: tuple[str, ...] | None = None) -> dict[str, Any] | None:
    if not node or not isinstance(node, dict):
        return None
    if keys is None:
        keys = ("id", "name", "description", "genotype", "ages", "function", "operation")
    return {k: node.get(k) for k in keys if k in node and node.get(k) is not None}


def world_participants(
    world: dict[str, Any],
    *,
    cast_ids: list[str] | None = None,
    location_ids: list[str] | None = None,
    prop_ids: list[str] | None = None,
    faction_ids: list[str] | None = None,
    culture_ids: list[str] | None = None,
    enrichments: dict[str, Any] | None = None,
) -> dict[str, Any]:
    wanted = {
        "cast": set(cast_ids or []),
        "locations": set(location_ids or []),
        "props": set(prop_ids or []),
        "factions": set(faction_ids or []),
        "cultures": set(culture_ids or []),
    }
    sliced: dict[str, Any] = {
        key: [node for node in (world.get(key) or []) if node.get("id") in ids]
        for key, ids in wanted.items()
    }
    if enrichments:
        sliced["enrichments"] = {
            key: {
                node_id: value
                for node_id, value in (enrichments.get(key) or {}).items()
                if node_id in ids
            }
            for key, ids in wanted.items()
            if key in ("cast", "locations", "props")
        }
    return sliced


def thin_sub_location(sub: dict[str, Any] | None) -> dict[str, Any] | None:
    """Keep only what a downstream stager needs: identity + the six directional views."""
    from storyatom.graph.normalize import DIRECTIONAL_VIEWS

    if not isinstance(sub, dict):
        return None
    out: dict[str, Any] = {}
    for key in ("id", "name"):
        if sub.get(key):
            out[key] = sub.get(key)
    for view in DIRECTIONAL_VIEWS:
        if sub.get(view):
            out[view] = sub.get(view)
    return out or None


def thin_location_enrichment(enrichment: dict[str, Any] | None) -> dict[str, Any] | None:
    """Phase 3 location unit → identity + per-zone sub_location views only.

    Drops scale/notes/zone prose so a beat call carries the geography it must
    stage in without the rest of the enrich payload.
    """
    if not isinstance(enrichment, dict):
        return None
    out: dict[str, Any] = {}
    if enrichment.get("location_id"):
        out["location_id"] = enrichment.get("location_id")
    for zone in ("interior", "exterior"):
        block = enrichment.get(zone)
        if not isinstance(block, dict):
            continue
        subs = block.get("sub_locations")
        if isinstance(subs, dict):
            subs = [subs]
        if not isinstance(subs, list):
            continue
        thinned = [t for t in (thin_sub_location(s) for s in subs) if t]
        if thinned:
            out[zone] = {"sub_locations": thinned}
    return out or None


def thin_location_enrichments(
    enrichments: dict[str, Any] | None,
    location_ids: list[str] | None,
) -> dict[str, Any]:
    """Slice entities.json → {locations: {loc_id: thinned}} for the edged locations.

    Every sub_location of an edged location is kept — a beat may legitimately move
    to a sub_location the parent scene did not name — but each is trimmed to
    identity plus its six views.
    """
    if not isinstance(enrichments, dict):
        return {}
    wanted = {x for x in (location_ids or []) if isinstance(x, str)}
    if not wanted:
        return {}
    locations = enrichments.get("locations")
    if not isinstance(locations, dict):
        return {}
    sliced = {
        loc_id: thinned
        for loc_id, value in locations.items()
        if loc_id in wanted and (thinned := thin_location_enrichment(value))
    }
    return {"locations": sliced} if sliced else {}


def thin_cast_states(enrichments: dict[str, Any] | None) -> dict[str, Any]:
    """`{cast_id: {age_id: [state_id…]}}` — the pointer targets, without the prose.

    Scenes and beats are required to emit `cast_age_state` pointers but used to be
    handed only the *names* of enriched entities, so they guessed state ids. This
    is the smallest slice that lets them point precisely.
    """
    cast_map = (enrichments or {}).get("cast")
    if not isinstance(cast_map, dict):
        return {}
    out: dict[str, Any] = {}
    for cast_id, doc in cast_map.items():
        if not isinstance(doc, dict):
            continue
        ages: dict[str, Any] = {}
        for age in doc.get("ages") or []:
            if not isinstance(age, dict):
                continue
            age_id = age.get("age_id") or age.get("id")
            if not age_id:
                continue
            ages[str(age_id)] = [
                {"state_id": state.get("id"), "name": state.get("name")}
                for state in (age.get("states") or [])
                if isinstance(state, dict) and state.get("id")
            ]
        if ages:
            out[str(cast_id)] = ages
    return out


def shared_state_names(thinned: dict[str, Any] | None) -> dict[str, list[str]]:
    """State *names* that more than one character uses, and who owns each id.

    States are named for moments and characters share moments, so two people
    coming out of the same scene each get a state for it — similar names, and
    ids that are not interchangeable. A live issue put one character in
    another's `state_post_falls` because that id read like the moment better
    than his own `state_confession_moment` did. The pointer block is correct and
    still lets that happen, because nothing in the id says whose it is. Naming
    the overlaps explicitly is cheaper than hoping the grouping is noticed.
    """
    by_name: dict[str, list[str]] = {}
    owners_by_name: dict[str, set[str]] = {}
    for cast_id, ages in (thinned or {}).items():
        for states in (ages or {}).values():
            for state in states or []:
                name = str((state or {}).get("name") or "").strip().lower()
                if not name:
                    continue
                owner = f"{cast_id}:{state.get('state_id')}"
                by_name.setdefault(name, [])
                owners_by_name.setdefault(name, set()).add(str(cast_id))
                if owner not in by_name[name]:
                    by_name[name].append(owner)
    # Two *characters*, not two ids. One character carrying the same state name
    # across two ages — a child and an adult both "at the party" — is not a
    # collision, and reporting it would hand the agent a warning about
    # "different characters" naming one person twice.
    return {
        name: owners
        for name, owners in by_name.items()
        if len(owners_by_name.get(name, set())) > 1
    }


def thin_prop_states(enrichments: dict[str, Any] | None) -> dict[str, Any]:
    """`{prop_id: [state_id…]}` — the same fix for `prop_state` pointers."""
    prop_map = (enrichments or {}).get("props")
    if not isinstance(prop_map, dict):
        return {}
    out: dict[str, Any] = {}
    for prop_id, doc in prop_map.items():
        if not isinstance(doc, dict):
            continue
        appearance = doc.get("appearance") if isinstance(doc.get("appearance"), dict) else {}
        states = appearance.get("states") or doc.get("states") or []
        rows = [
            {"state_id": state.get("id"), "label": state.get("label") or state.get("name")}
            for state in states
            if isinstance(state, dict) and state.get("id")
        ]
        if rows:
            out[str(prop_id)] = rows
    return out


def adjacent_scenes(scenes: list[dict[str, Any]], index: int) -> dict[str, Any]:
    def compact(scene: dict[str, Any] | None) -> dict[str, Any] | None:
        if not scene:
            return None
        return {k: scene.get(k) for k in ("id", "number", "title", "summary", "entities")}

    return {
        "previous": compact(scenes[index - 1]) if index > 0 else None,
        "next": compact(scenes[index + 1]) if index + 1 < len(scenes) else None,
    }


def slice_for_cast(
    world: dict[str, Any],
    cast: dict[str, Any],
    *,
    enrichments: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from storyatom.graph.culture import cultures_for, world_cultures

    relation_ids = [
        str(r.get("entity_id"))
        for r in (cast.get("relations") or [])
        if isinstance(r, dict) and r.get("entity_id")
    ]
    # Membership is edged either way round and a single-culture world edges
    # neither, so resolve it rather than filtering the relation ids.
    cultures = cultures_for(world_cultures(world), cast)
    return {
        "direct_target": cast,
        "ancestors": {
            "era": (world.get("world") or world).get("era")
            if isinstance(world.get("world"), dict)
            else world.get("era"),
            "advancements": (world.get("world") or world).get("advancements")
            if isinstance(world.get("world"), dict)
            else world.get("advancements"),
        },
        "participating_entities": world_participants(
            world,
            cast_ids=[x for x in relation_ids if x.startswith("cast_")],
            location_ids=[x for x in relation_ids if x.startswith("loc_")],
            prop_ids=[x for x in relation_ids if x.startswith("prop_")],
            faction_ids=[x for x in relation_ids if x.startswith("fac_")],
            culture_ids=[c["id"] for c in cultures],
            enrichments=enrichments,
        ),
        "adjacent_continuity": {},
    }


def slice_for_location(world: dict[str, Any], loc: dict[str, Any]) -> dict[str, Any]:
    from storyatom.graph.culture import cultures_for, world_cultures

    # The people who built this place decide what it is made of and how it is
    # ornamented, the same way they decide how its inhabitants are dressed.
    cultures = cultures_for(world_cultures(world), loc)
    return {
        "direct_target": loc,
        "ancestors": {
            "era": (world.get("world") or world).get("era")
            if isinstance(world.get("world"), dict)
            else world.get("era"),
        },
        "participating_entities": (
            world_participants(world, culture_ids=[c["id"] for c in cultures]) if cultures else {}
        ),
        "adjacent_continuity": {},
    }


def slice_for_prop(world: dict[str, Any], prop: dict[str, Any]) -> dict[str, Any]:
    from storyatom.graph.culture import cultures_for, world_cultures

    cultures = cultures_for(world_cultures(world), prop)
    return {
        "direct_target": prop,
        "ancestors": {
            "era": (world.get("world") or world).get("era")
            if isinstance(world.get("world"), dict)
            else world.get("era"),
        },
        "participating_entities": (
            world_participants(world, culture_ids=[c["id"] for c in cultures]) if cultures else {}
        ),
        "adjacent_continuity": {},
    }


def slice_for_beat(
    scene: dict[str, Any],
    world: dict[str, Any],
    story: dict[str, Any],
    scenes: list[dict[str, Any]],
    scene_index: int,
) -> dict[str, Any]:
    from storyatom.graph.normalize import extract_cast_ids, extract_prop_ids

    entity_edges = scene.get("entities") or {}
    narrative_ids = set(scene.get("narrative_edges") or [])
    narratives = [n for n in (story.get("narratives") or []) if n.get("id") in narrative_ids]
    cast_ids = extract_cast_ids(
        entity_edges.get("cast_age_state")
        if entity_edges.get("cast_age_state") is not None
        else entity_edges.get("cast")
    )
    prop_ids = extract_prop_ids(
        entity_edges.get("prop_state")
        if entity_edges.get("prop_state") is not None
        else entity_edges.get("props")
    )
    loc_ids = list(
        entity_edges.get("main_locations")
        or entity_edges.get("locations")
        or entity_edges.get("location")
        or []
    )
    if isinstance(loc_ids, str):
        loc_ids = [loc_ids]
    return {
        "direct_target": scene,
        "ancestors": {
            "story": {
                "logline": story.get("logline"),
                "time_span": story.get("time_span"),
            },
            "narratives": narratives,
        },
        "participating_entities": world_participants(
            world,
            cast_ids=cast_ids,
            location_ids=[x for x in loc_ids if isinstance(x, str)],
            prop_ids=prop_ids,
        ),
        "adjacent_continuity": adjacent_scenes(scenes, scene_index),
    }


def slice_for_frame(
    *,
    event: dict[str, Any],
    beat: dict[str, Any],
    scene: dict[str, Any],
    world: dict[str, Any],
    story: dict[str, Any],
    previous_event: dict[str, Any] | None,
    next_event: dict[str, Any] | None,
    enrichments: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ev_entities = event.get("entities") or {}
    scene_entities = scene.get("entities") or {}
    cast_ids = [
        str(row.get("cast_id"))
        for row in (ev_entities.get("present") or [])
        if isinstance(row, dict) and row.get("cast_id")
    ] or list(scene_entities.get("cast") or [])
    prop_ids = list(ev_entities.get("props_present") or []) or list(scene_entities.get("props") or [])
    location_ids = (
        [beat.get("main_location_id") or beat.get("location_id")]
        if (beat.get("main_location_id") or beat.get("location_id"))
        else list(
            scene_entities.get("main_locations")
            or scene_entities.get("locations")
            or []
        )
    )
    narrative_ids = set(
        ((event.get("edges") or {}).get("narratives") or scene.get("narrative_edges") or [])
    )
    narratives = [n for n in (story.get("narratives") or []) if n.get("id") in narrative_ids]
    beat_parent = {key: value for key, value in beat.items() if key != "events"}
    return {
        "direct_target": event,
        "ancestors": {
            "scene": scene,
            "beat": beat_parent,
            "narratives": narratives,
        },
        "participating_entities": world_participants(
            world,
            cast_ids=cast_ids,
            location_ids=[x for x in location_ids if x],
            prop_ids=prop_ids,
            enrichments=enrichments,
        ),
        "adjacent_continuity": {
            "previous_event": previous_event,
            "next_event": next_event,
        },
    }


def map_frame_from_parents(
    visual: dict[str, Any],
    *,
    event: dict[str, Any],
    beat: dict[str, Any],
    parent_scene_id: str,
    parent_beat_id: str,
    event_id: str,
    location_enrichment: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Hybrid frame: keep LLM/DeepSeek visual fields; map dialogue/tod/space/camera view edge.

    DeepSeek (or model) supplies shot_description + visible cast/props + camera facing;
    this step deterministically inherits parent dialogue/time_of_day/assigned sub_location
    and builds first-class camera_facing_direction → sub_location.*_view (description from enrich).
    """
    from storyatom.graph.normalize import (
        normalize_dialogue_block,
        normalize_event_space,
        resolve_frame_camera_sublocation_view,
    )

    out = dict(visual or {})
    out["event_id"] = event_id
    out["parent_beat_id"] = parent_beat_id
    out["parent_scene_id"] = parent_scene_id

    # Prefer LLM/DeepSeek shot prose; fall back to event description
    shot = (out.get("shot_description") or "").strip()
    if not shot:
        # Accept plain-text alternate keys some providers emit
        for alt in ("shot", "prose", "frame_string", "text", "description"):
            alt_v = out.get(alt)
            if isinstance(alt_v, str) and alt_v.strip():
                shot = alt_v.strip()
                break
        out["shot_description"] = shot or event.get("description") or f"Shot for {event_id}"

    edges = event.get("edges") or {}
    if not out.get("dialogue_block"):
        # The beat's block is a *rollup* of its events' lines, so falling back to
        # it hands every silent frame in a speaking beat the whole beat's
        # dialogue. A live trailer turned 3 authored lines into 12 placements —
        # one line printed across all six shots of its beat — and a short film
        # turned 196 into 277. Only borrow it where the assignment is
        # unambiguous: a beat holding a single event has nowhere else to put it.
        beat_events = beat.get("events")
        single_event_beat = not isinstance(beat_events, list) or len(beat_events) <= 1
        # Refusing the rollup stopped one line printing across six shots. It also
        # opened the opposite hole: when the agent writes dialogue on the beat and
        # on none of its events, no event qualifies and every line is dropped
        # outright. Measured on this repo — a three-event beat carrying three
        # authored lines placed zero of them, and nothing reported the loss,
        # because a frame with no dialogue is indistinguishable from a silent one.
        #
        # A rollup no event claims is unassigned, not absent. It lands on the
        # beat's first event, which is the wrong staging and the right count:
        # over-placing on one shot is a note an author can fix, and a vanished
        # line is one they cannot see. `dialogue_assignment` marks it so the
        # coverage pass can say where the guess was made.
        orphaned = bool(beat.get("dialogue_block")) and not any(
            (ev.get("dialogue_block") or (ev.get("edges") or {}).get("dialogue"))
            for ev in (beat_events if isinstance(beat_events, list) else [])
            if isinstance(ev, dict)
        )
        first_event_id = None
        if isinstance(beat_events, list) and beat_events:
            first = beat_events[0]
            first_event_id = first.get("id") if isinstance(first, dict) else None
        claims_orphans = orphaned and (single_event_beat or event.get("id") == first_event_id)

        src_dg = (
            event.get("dialogue_block")
            or edges.get("dialogue")
            or (beat.get("dialogue_block") if single_event_beat or claims_orphans else None)
            or []
        )
        out["dialogue_block"] = normalize_dialogue_block(src_dg)
        if claims_orphans and not single_event_beat and out["dialogue_block"]:
            out["dialogue_assignment"] = "beat_fallback"
    out["dialogue_edges"] = out.get("dialogue_block") or []

    if not out.get("description_edges") and edges.get("description"):
        out["description_edges"] = [edges["description"]]

    out.setdefault("time_of_day", beat.get("time_of_day") or "day")
    out.setdefault("entities_visible", [])
    out.setdefault("props_visible", [])
    cam = out.get("camera") if isinstance(out.get("camera"), dict) else {}
    if not isinstance(cam, dict):
        cam = {}
    cam.setdefault("angle", "eye level")
    cam.setdefault("focus", "primary action")
    cam.setdefault("focal_length", cam.get("focal_length") or "50mm equivalent")
    out["camera"] = cam

    # Assigned by beat event: main location + interior/exterior sub_location
    spaced = normalize_event_space(event)
    out["assigned_by_beat"] = {
        "main_location_id": beat.get("main_location_id") or beat.get("location_id"),
        "interior": spaced.get("interior"),
        "exterior": spaced.get("exterior"),
    }
    # Surface on frame root for consumers that expect them
    out["interior"] = spaced.get("interior")
    out["exterior"] = spaced.get("exterior")
    if out["assigned_by_beat"]["main_location_id"]:
        out["main_location_id"] = out["assigned_by_beat"]["main_location_id"]

    # First-class camera_facing_direction → sublocation directional view (plan Phase 6)
    out = resolve_frame_camera_sublocation_view(
        out,
        location_enrichment=location_enrichment,
    )

    # Beat staging → derived frame geometry (script-only, no LLM)
    from storyatom.graph.staging import (
        apply_staging_to_visible,
        eyeline_flags,
        resolve_frame_staging,
    )

    staging = beat.get("staging") if isinstance(beat.get("staging"), dict) else None
    if staging:
        event_order = [
            str(e.get("id")) for e in (beat.get("events") or []) if isinstance(e, dict) and e.get("id")
        ]
        resolved = resolve_frame_staging(
            staging=staging,
            event_id=event_id,
            event_order=event_order,
            camera_facing=(out.get("camera") or {}).get("facing_direction"),
            focal_length=(out.get("camera") or {}).get("focal_length"),
            camera_position_sector=(out.get("camera") or {}).get("position_sector"),
            camera_position_ring=(out.get("camera") or {}).get("position_depth_ring"),
        )
        if resolved:
            out["staging_resolved"] = resolved
            out = apply_staging_to_visible(out, resolved)
            flags = eyeline_flags(resolved)
            if flags:
                out["continuity_flags"] = flags
    return out
