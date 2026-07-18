"""Build deterministic wiki_model.json from project_graph.json."""

from __future__ import annotations

from typing import Any


def build_wiki_model(graph: dict[str, Any]) -> dict[str, Any]:
    meta = graph.get("meta") or {}
    world = graph.get("world") or {}
    story = graph.get("story") or {}
    scenes = graph.get("scenes") or []
    stats = graph.get("stats") or {}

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
            "id": "world",
            "heading": "World",
            "body": [
                f"Era: {world.get('era') or ''}",
                f"Advancements: {world.get('advancements') or ''}",
            ],
            "items": [
                {"title": p.get("tag") or "principle", "text": p.get("description") or ""}
                for p in (world.get("principles") or [])
            ],
        }
    )

    sections.append(
        {
            "id": "cast",
            "heading": "Cast",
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
            "items": [
                {
                    "title": n.get("title") or n.get("id") or "narrative",
                    "text": n.get("synopsis") or "",
                }
                for n in (story.get("narratives") or [])
            ],
        }
    )

    for sc in scenes:
        scene_items: list[dict[str, Any]] = [
            {"title": "Summary", "text": sc.get("summary") or ""},
        ]
        for beat in sc.get("beats") or []:
            events = beat.get("events") or []
            ev_text = "; ".join(e.get("description") or "" for e in events)
            scene_items.append(
                {
                    "title": f"Beat {beat.get('order')}: {beat.get('id')}",
                    "text": f"Tension: {(beat.get('tension') or {}).get('emotional', '')}. {ev_text}",
                }
            )
            for fr in beat.get("frames") or []:
                scene_items.append(
                    {
                        "title": f"Frame {fr.get('event_id') or fr.get('parent_beat_id')}",
                        "text": fr.get("shot_description") or "",
                    }
                )
        sections.append(
            {
                "id": sc.get("id") or "scene",
                "heading": f"Scene {sc.get('number')}: {sc.get('title') or ''}",
                "items": scene_items,
            }
        )

    sections.append(
        {
            "id": "stats",
            "heading": "Graph stats",
            "body": [f"{k}: {v}" for k, v in stats.items()],
        }
    )

    return {
        "format": "storyatom.wiki_model/v1",
        "title": meta.get("name") or "Story Atom Wiki",
        "project_id": meta.get("project_id"),
        "sections": sections,
    }


def _cast_blurb(c: dict[str, Any]) -> str:
    g = c.get("genotype") or {}
    parts = [
        f"id={c.get('id')}",
        f"gender={g.get('gender')}",
        f"hair={g.get('hair')}",
        f"eyes={g.get('eyes')}",
        f"skin={g.get('skin')}",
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
