"""Build deterministic wiki_model.json from project_graph.json."""

from __future__ import annotations

from typing import Any

from storyatom.graph.normalize import format_dialogue_block_text, normalize_dialogue_block


def build_wiki_model(graph: dict[str, Any]) -> dict[str, Any]:
    meta = graph.get("meta") or {}
    world = graph.get("world") or {}
    story = graph.get("story") or {}
    scenes = graph.get("scenes") or []
    stats = graph.get("stats") or {}

    cast_name_by_id = {
        str(c.get("id")): str(c.get("name") or c.get("id") or "")
        for c in (world.get("cast") or [])
        if c.get("id")
    }

    sections: list[dict[str, Any]] = []

    sections.append(
        {
            "id": "title",
            "heading": meta.get("name") or "Story Atom",
            "body": [
                f"Project: {meta.get('project_id', '')}",
                f"Logline: {story.get('logline') or ''}",
                f"Time span: {story.get('time_span') or ''}",
            ],
        }
    )

    sections.append(
        {
            "id": "dashboard",
            "heading": "Dashboard",
            "kind": "stats_grid",
            "stats": [
                {"label": "Cast", "value": len(world.get("cast") or [])},
                {"label": "Props", "value": len(world.get("props") or [])},
                {"label": "Locations", "value": len(world.get("locations") or [])},
                {"label": "Principles", "value": len(world.get("principles") or [])},
                {"label": "Narratives", "value": len(story.get("narratives") or [])},
                {"label": "Scenes", "value": stats.get("scenes", len(scenes))},
                {"label": "Beats", "value": stats.get("beats", 0)},
                {"label": "Frames", "value": stats.get("frames", 0)},
            ],
        }
    )

    # --- World Dossier (plan: Cast, Props, Locations + world grounding) ---
    sections.append(
        {
            "id": "world_dossier",
            "heading": "World Dossier",
            "kind": "part",
            "body": [
                f"Era: {world.get('era') or ''}",
                f"Advancements: {world.get('advancements') or ''}",
            ],
        }
    )

    sections.append(
        {
            "id": "world",
            "heading": "Principles",
            "part": "world_dossier",
            "items": [
                {"title": p.get("tag") or "principle", "text": p.get("description") or ""}
                for p in (world.get("principles") or [])
            ],
        }
    )

    species_items = _species_items(world.get("species"))
    if species_items:
        sections.append(
            {
                "id": "species",
                "heading": "Species",
                "part": "world_dossier",
                "items": species_items,
            }
        )

    sections.append(
        {
            "id": "cast",
            "heading": "Cast",
            "part": "world_dossier",
            "items": [
                {
                    "title": c.get("name") or c.get("id") or "cast",
                    "text": _cast_blurb(c),
                }
                for c in (world.get("cast") or [])
            ],
        }
    )

    sections.append(
        {
            "id": "locations",
            "heading": "Locations",
            "part": "world_dossier",
            "items": [
                {
                    "title": loc.get("name") or loc.get("id") or "location",
                    "text": loc.get("description") or _enrich_loc(loc),
                }
                for loc in (world.get("locations") or [])
            ],
        }
    )

    sections.append(
        {
            "id": "factions",
            "heading": "Factions",
            "part": "world_dossier",
            "items": [
                {
                    "title": f.get("name") or f.get("id") or "faction",
                    "text": f.get("description") or "",
                }
                for f in (world.get("factions") or [])
            ],
        }
    )

    sections.append(
        {
            "id": "props",
            "heading": "Props",
            "part": "world_dossier",
            "items": [
                {
                    "title": p.get("name") or p.get("id") or "prop",
                    "text": f"{p.get('function') or ''} | {p.get('operation') or ''}".strip(" |"),
                }
                for p in (world.get("props") or [])
            ],
        }
    )

    sections.append(
        {
            "id": "narratives",
            "heading": "Narratives",
            "part": "world_dossier",
            "items": [
                {
                    "title": n.get("title") or n.get("id") or "narrative",
                    "text": n.get("synopsis") or "",
                }
                for n in (story.get("narratives") or [])
            ],
        }
    )

    # --- Story Cells (plan: scene → beat → frame containers) ---
    sections.append(
        {
            "id": "story_cells",
            "heading": "Story Cells",
            "kind": "part",
            "body": ["Scene containers with nested beats and frames."],
        }
    )

    # Story-level dialogue index (speaker-blocked when possible)
    story_dg = normalize_dialogue_block(
        [
            {
                "speaker_id": d.get("cast_id") or d.get("speaker_id"),
                "speaker_name": cast_name_by_id.get(str(d.get("cast_id") or ""), d.get("speaker_name")),
                "line": d.get("line") or d.get("note") or "",
                "excerpt": d.get("excerpt"),
            }
            for d in (story.get("dialogue") or [])
        ],
        cast_name_by_id=cast_name_by_id,
    )
    # Keep only entries that have real lines; notes alone still ok as line
    story_dg = [x for x in story_dg if x.get("line")]
    if story_dg:
        sections.append(
            {
                "id": "story_dialogue",
                "heading": "Story dialogue (index)",
                "part": "story_cells",
                "body": [format_dialogue_block_text(story_dg)],
                "items": [],
                "kind": "dialogue",
            }
        )

    for sc in scenes:
        scene_items: list[dict[str, Any]] = [
            {"title": "Summary", "text": sc.get("summary") or "", "kind": "body"},
        ]
        for beat in sc.get("beats") or []:
            order = beat.get("order")
            bid = beat.get("id")
            tension = (beat.get("tension") or {}).get("emotional", "")
            tod = beat.get("time_of_day") or ""
            loc = beat.get("location_id") or ""
            scene_items.append(
                {
                    "title": f"Beat {order}: {bid}",
                    "text": f"Tension: {tension}. Time: {tod}. Location: {loc}.",
                    "kind": "beat_header",
                }
            )

            # Beat-level dialogue block (primary coverage for PDF)
            beat_dg = _extract_dialogue(beat, cast_name_by_id)
            if beat_dg:
                scene_items.append(
                    {
                        "title": "Dialogue",
                        "text": format_dialogue_block_text(beat_dg),
                        "kind": "dialogue",
                        "dialogue_block": beat_dg,
                    }
                )
            else:
                scene_items.append(
                    {
                        "title": "Dialogue",
                        "text": "(no spoken lines blocked for this beat)",
                        "kind": "dialogue_empty",
                    }
                )

            for ev in beat.get("events") or []:
                scene_items.append(
                    {
                        "title": f"Event {ev.get('id')}",
                        "text": ev.get("description") or "",
                        "kind": "event",
                    }
                )
                ev_dg = _extract_dialogue(ev, cast_name_by_id)
                # Only print event dialogue if it differs / is the only source and beat was empty
                if ev_dg and not beat_dg:
                    scene_items.append(
                        {
                            "title": "Event dialogue",
                            "text": format_dialogue_block_text(ev_dg),
                            "kind": "dialogue",
                            "dialogue_block": ev_dg,
                        }
                    )

            for fr in beat.get("frames") or []:
                scene_items.append(
                    {
                        "title": f"Frame {fr.get('event_id') or fr.get('parent_beat_id')}",
                        "text": fr.get("shot_description") or "",
                        "kind": "frame",
                    }
                )
                fr_dg = _extract_dialogue(fr, cast_name_by_id)
                if fr_dg and not beat_dg:
                    scene_items.append(
                        {
                            "title": "Frame dialogue",
                            "text": format_dialogue_block_text(fr_dg),
                            "kind": "dialogue",
                            "dialogue_block": fr_dg,
                        }
                    )

        sections.append(
            {
                "id": sc.get("id") or "scene",
                "heading": f"Scene {sc.get('number')}: {sc.get('title') or ''}",
                "part": "story_cells",
                "kind": "scene_cell",
                "items": scene_items,
            }
        )

    return {
        "format": "storyatom.wiki_model/v3",
        "title": meta.get("name") or "Story Atom Wiki",
        "project_id": meta.get("project_id"),
        "parts": ["dashboard", "world_dossier", "story_cells"],
        "sections": sections,
    }


def _extract_dialogue(node: dict[str, Any], cast_name_by_id: dict[str, str]) -> list[dict[str, Any]]:
    """Pull speaker-blocked dialogue from beat/event/frame node."""
    raw = node.get("dialogue_block")
    if raw is None:
        edges = node.get("edges") if isinstance(node.get("edges"), dict) else {}
        raw = edges.get("dialogue")
    if raw is None:
        raw = node.get("dialogue_edges")
    if raw is None:
        raw = node.get("dialogue")
    block = normalize_dialogue_block(raw, cast_name_by_id=cast_name_by_id)
    # Resolve names
    for row in block:
        sid = str(row.get("speaker_id") or "")
        if sid and cast_name_by_id.get(sid):
            if not row.get("speaker_name") or row.get("speaker_name") in (sid, "UNKNOWN"):
                row["speaker_name"] = cast_name_by_id[sid]
    return block


def _cast_blurb(c: dict[str, Any]) -> str:
    g = c.get("genotype") or {}
    color = g.get("color") if isinstance(g.get("color"), dict) else {}
    parts = [
        f"id={c.get('id')}",
        f"gender={g.get('gender')}",
        f"hair={color.get('hair') or g.get('hair')}",
        f"eyes={color.get('eyes') or g.get('eyes')}",
        f"skin={color.get('skin') or g.get('skin')}",
        f"species={g.get('species')}",
    ]
    ages = c.get("ages") or []
    if ages:
        parts.append("ages=" + ", ".join(a.get("label") or a.get("id") or "" for a in ages))
    return "; ".join(str(p) for p in parts if p)


def _enrich_loc(loc: dict[str, Any]) -> str:
    e = loc.get("enrichment") or {}
    bits = [e.get("interior") or "", e.get("exterior") or ""]
    return " / ".join(b for b in bits if b)


def _species_items(species: Any) -> list[dict[str, str]]:
    """Normalize the world species graph into wiki display items."""
    if isinstance(species, list):
        return [
            {"title": str(value.get("name") or "Species"), "text": _species_text(value)}
            if isinstance(value, dict)
            else {"title": str(value), "text": "Common species classification"}
            for value in species
            if value
        ]
    if not isinstance(species, dict):
        return []

    items: list[dict[str, str]] = []
    enum_values = species.get("enum") or []
    if isinstance(enum_values, str):
        enum_values = [enum_values]
    for value in enum_values:
        if value:
            items.append({"title": str(value), "text": "Common species classification"})
    for value in species.get("custom") or []:
        if isinstance(value, dict):
            items.append(
                {
                    "title": str(value.get("name") or "Custom species"),
                    "text": _species_text(value),
                }
            )
        elif value:
            items.append({"title": str(value), "text": "Custom species classification"})
    return items


def _species_text(value: dict[str, Any]) -> str:
    description = str(value.get("description") or "").strip()
    anatomy = str(value.get("anatomy") or "").strip()
    if description and anatomy:
        return f"{description}\nAnatomy: {anatomy}"
    return description or (f"Anatomy: {anatomy}" if anatomy else "")
