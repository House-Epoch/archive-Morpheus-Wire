"""Materialize Studio outline surfaces from the Story Atom outline stage.

``atom_outline`` is the product name for Story Atom phases:

  1. world
  2. story
  3. enrich (cast / locations / props)

The outline is the reading of the source and it stops there. Scenes are cut in
stage 3, after the reference images are approved, so nothing here should treat a
graph without them as unfinished.

The Story Atom outline payload is authoritative. Studio
still reads a markdown outline plus bible summary files for review UI; this
module writes those from the graph so outline/skeleton surfaces always reflect
the Story Atom outline result (never a separate legacy authoring path).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from core.windows_path import path_write_bytes_atomic

# The only authoring plan behind atom_outline. `scenes` left this tuple when the
# cut moved to stage 3: these names are stamped into the bible files as the
# provenance of what produced them, so listing a phase the outline never ran
# would credit it with the cut.
ATOM_OUTLINE_PHASE_NAMES: tuple[str, ...] = ("world", "story", "enrich")
# Canonical outline markdown path for atom_outline.
ATOM_OUTLINE_MD = Path("creative_output") / "atom_outline.md"
# Legacy path still read by older workspace helpers; dual-written for one cutover.
LEGACY_OUTLINE_SKELETON_MD = Path("creative_output") / "outline_skeleton.md"


def _line(text: str) -> str:
    return str(text or "").strip()


def _review_payload(graph: dict[str, Any]) -> dict[str, Any]:
    """Project a packaged Story Atom graph for the legacy Studio read model."""
    if not isinstance(graph.get("nodes"), list):
        return dict(graph)
    from pipeline.storyatom.v15_graph import _nodes_by_prefix, project_story_brief

    brief = project_story_brief(graph)
    synopsis = brief.get("synopsis") or {}
    summary = next(
        (_line(synopsis.get(key)) for key in ("premise", "follows", "turnsOn", "changes")
         if _line(synopsis.get(key))),
        "",
    )
    cast = _nodes_by_prefix(graph, "cast_")
    locations = _nodes_by_prefix(graph, "loc_")
    props = _nodes_by_prefix(graph, "prop_")
    aesthetic = _nodes_by_prefix(graph, "aes_")
    return {
        "project": {"title": graph.get("project")},
        "story": {
            "synopsis": summary,
            "themes": [
                _line(item.get("name") or item.get("statement"))
                for item in (brief.get("themes") or [])
                if isinstance(item, dict) and _line(item.get("name") or item.get("statement"))
            ],
        },
        "world": {"description": aesthetic[0].get("register") if aesthetic else ""},
        "cast": cast,
        "locations": locations,
        "props": props,
        # An outline has no scene cut yet; chronicle items are the authored plan.
        "scenes": [],
        "chronology": brief.get("items") or [],
        "narratives": brief.get("narratives") or [],
    }


def atom_outline_markdown(graph: dict[str, Any]) -> str:
    """Render a human review markdown outline from a stage-1 graph."""
    payload = _review_payload(dict(graph or {}))

    project = payload.get("project") if isinstance(payload.get("project"), dict) else {}
    story = payload.get("story") if isinstance(payload.get("story"), dict) else {}
    world = payload.get("world") if isinstance(payload.get("world"), dict) else {}
    cast = [item for item in (payload.get("cast") or []) if isinstance(item, dict)]
    locations = [item for item in (payload.get("locations") or []) if isinstance(item, dict)]
    props = [item for item in (payload.get("props") or []) if isinstance(item, dict)]
    scenes = sorted(
        (item for item in (payload.get("scenes") or []) if isinstance(item, dict)),
        key=lambda item: int(item.get("ordinal") or item.get("number") or 0),
    )

    cast_names = {
        str(item.get("cast_id") or item.get("cid") or ""): _line(item.get("name") or item.get("cast_id") or item.get("cid"))
        for item in cast
        if item.get("cast_id") or item.get("cid")
    }
    location_names = {
        str(item.get("location_id") or item.get("cid") or ""): _line(item.get("name") or item.get("location_id") or item.get("cid"))
        for item in locations
        if item.get("location_id") or item.get("cid")
    }
    prop_names = {
        str(item.get("prop_id") or item.get("cid") or ""): _line(item.get("name") or item.get("prop_id") or item.get("cid"))
        for item in props
        if item.get("prop_id") or item.get("cid")
    }

    lines: list[str] = [
        f"# {_line(project.get('title') or project.get('project_id') or 'Atom Outline')}",
        "",
        "<!-- atom_outline: story_atom stages world/story/enrich -->",
        "",
        "## Summary",
        "",
        _line(
            story.get("synopsis")
            or story.get("premise")
            or story.get("logline")
            or story.get("summary")
        )
        or "_Story premise will appear after Story Atom stages 1–4 complete._",
        "",
        "## World",
        "",
        _line(world.get("description") or world.get("summary") or world.get("setting"))
        or "_World foundation from Story Atom stage 1._",
        "",
        "## Cast",
        "",
    ]
    if cast:
        for item in cast:
            cid = str(item.get("cast_id") or item.get("cid") or "")
            name = cast_names.get(cid, "")
            desc = _line(item.get("role") or item.get("summary") or "")
            lines.append(f"- **{name}** (`{cid}`){(': ' + desc) if desc else ''}")
    else:
        lines.append("- _(none)_")
    lines.extend(["", "## Locations", ""])
    if locations:
        for item in locations:
            cid = str(item.get("location_id") or item.get("cid") or "")
            name = location_names.get(cid, "")
            lines.append(f"- **{name}** (`{cid}`)")
    else:
        lines.append("- _(none)_")
    lines.extend(["", "## Props", ""])
    if props:
        for item in props:
            cid = str(item.get("prop_id") or item.get("cid") or "")
            name = prop_names.get(cid, "")
            lines.append(f"- **{name}** (`{cid}`)")
    else:
        lines.append("- _(none)_")
    chronology = [item for item in (payload.get("chronology") or []) if isinstance(item, dict)]
    if chronology:
        lines.extend(["", "## Chronology", ""])
        for item in chronology:
            lines.append(f"- {_line(item.get('line') or item.get('id'))} (`{_line(item.get('id'))}`)")
    lines.extend(["", "## Scenes", ""])
    if not scenes:
        # No scope cuts scenes during the outline: the cut runs in stage 3, once
        # the reference images are approved. So an outline with no scenes is a
        # finished outline, and saying "incomplete" here reported a failure on a
        # pass that did everything it owed.
        lines.append("_Scenes are cut once your reference images are approved._")
    for scene in scenes:
        sid = str(scene.get("scene_id") or "")
        ordinal = int(scene.get("ordinal") or scene.get("number") or 0)
        title = _line(scene.get("title") or sid)
        summary = _line(scene.get("summary") or scene.get("description") or "")
        cast_ids = [str(x) for x in (scene.get("cast_ids") or []) if str(x).strip()]
        loc_ids = [str(x) for x in (scene.get("location_ids") or []) if str(x).strip()]
        prop_ids = [str(x) for x in (scene.get("prop_ids") or []) if str(x).strip()]
        lines.append(f"### Scene {ordinal}: {title}")
        lines.append("")
        if summary:
            lines.append(summary)
            lines.append("")
        if cast_ids:
            lines.append(
                "Cast: "
                + ", ".join(cast_names.get(cid, cid) for cid in cast_ids)
            )
        if loc_ids:
            lines.append(
                "Locations: "
                + ", ".join(location_names.get(lid, lid) for lid in loc_ids)
            )
        if prop_ids:
            lines.append(
                "Props: " + ", ".join(prop_names.get(pid, pid) for pid in prop_ids)
            )
        lines.append("")
        lines.append(f"///SCENE: id={sid}|title={title}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path_write_bytes_atomic(path, (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def materialize_atom_outline_artifacts(
    project_dir: Path | str,
    graph: dict[str, Any],
) -> dict[str, Any]:
    """Write outline review artifacts from the completed Story Atom outline graph.

    Returns a small report of paths written. Always dual-writes the legacy
    ``outline_skeleton.md`` path so older readers still hydrate.
    """
    root = Path(project_dir).resolve()
    payload = _review_payload(dict(graph or {}))
    markdown = atom_outline_markdown(graph)
    atom_path = root / ATOM_OUTLINE_MD
    legacy_path = root / LEGACY_OUTLINE_SKELETON_MD
    path_write_bytes_atomic(atom_path, markdown.encode("utf-8"))
    path_write_bytes_atomic(legacy_path, markdown.encode("utf-8"))


    cast = [item for item in (payload.get("cast") or []) if isinstance(item, dict)]
    locations = [item for item in (payload.get("locations") or []) if isinstance(item, dict)]
    props = [item for item in (payload.get("props") or []) if isinstance(item, dict)]
    scenes = [item for item in (payload.get("scenes") or []) if isinstance(item, dict)]
    story = payload.get("story") if isinstance(payload.get("story"), dict) else {}

    bible_dir = root / "bible"
    _write_json(
        bible_dir / "bible_cast.json",
        {"cast": cast, "source": "atom_outline", "storyAtomPhases": list(ATOM_OUTLINE_PHASE_NAMES)},
    )
    _write_json(
        bible_dir / "bible_locations.json",
        {
            "locations": locations,
            "source": "atom_outline",
            "storyAtomPhases": list(ATOM_OUTLINE_PHASE_NAMES),
        },
    )
    _write_json(
        bible_dir / "bible_props.json",
        {"props": props, "source": "atom_outline", "storyAtomPhases": list(ATOM_OUTLINE_PHASE_NAMES)},
    )
    _write_json(
        bible_dir / "bible_summary.json",
        {
            "foundation_excerpt": _line(
                story.get("synopsis")
                or story.get("premise")
                or story.get("logline")
                or story.get("summary")
                or ""
            ),
            "story_premise": _line(
                story.get("synopsis")
                or story.get("premise")
                or story.get("logline")
                or story.get("summary")
                or ""
            ),
            "arc_summary": _line(story.get("arc") or story.get("summary") or ""),
            "thematic_through_lines": list(story.get("themes") or []),
            "scene_count": len(scenes),
            "scene_titles": [
                _line(item.get("title") or item.get("scene_id"))
                for item in sorted(scenes, key=lambda s: int(s.get("ordinal") or 0))
            ],
            "entity_counts": {
                "cast": len(cast),
                "locations": len(locations),
                "props": len(props),
            },
            "source": "atom_outline",
            "storyAtomPhases": list(ATOM_OUTLINE_PHASE_NAMES),
        },
    )

    return {
        "atomOutlineMarkdown": str(ATOM_OUTLINE_MD).replace("\\", "/"),
        "legacyOutlineMarkdown": str(LEGACY_OUTLINE_SKELETON_MD).replace("\\", "/"),
        "sceneCount": len(scenes),
        "castCount": len(cast),
        "locationCount": len(locations),
        "propCount": len(props),
    }


__all__ = [
    "ATOM_OUTLINE_MD",
    "ATOM_OUTLINE_PHASE_NAMES",
    "LEGACY_OUTLINE_SKELETON_MD",
    "atom_outline_markdown",
    "materialize_atom_outline_artifacts",
]
