"""Materialize Studio outline surfaces from Story Atom stages 1–4.

``atom_outline`` is the product name for Story Atom phases:

  1. world
  2. story
  3. enrich (cast / locations / props)
  4. scenes

After stage-1 translate, the graph-v5 checkpoint is authoritative. Studio still
reads a markdown outline plus bible summary files for review UI; this module
writes those from the graph so outline/skeleton surfaces always reflect the
Story Atom 1–4 result (never a separate legacy authoring path).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pipeline.graph.v5.models import NarrativeGraphV5

# Story Atom stages 1–4 — the only authoring plan behind atom_outline.
ATOM_OUTLINE_PHASE_NAMES: tuple[str, ...] = ("world", "story", "enrich", "scenes")
# Canonical outline markdown path for atom_outline (Story Atom 1–4).
ATOM_OUTLINE_MD = Path("creative_output") / "atom_outline.md"
# Legacy path still read by older workspace helpers; dual-written for one cutover.
LEGACY_OUTLINE_SKELETON_MD = Path("creative_output") / "outline_skeleton.md"


def _line(text: str) -> str:
    return str(text or "").strip()


def _stage1_authors_scenes(project: dict[str, Any]) -> bool:
    """Whether this project's scope segments scenes in its stage-1 plan."""
    try:
        from pipeline.storyatom.adapter import stage1_authors_scenes

        return stage1_authors_scenes(str(project.get("scope") or "film"))
    except Exception:  # noqa: BLE001 - outline copy must never break the phase
        return True


def atom_outline_markdown(graph: NarrativeGraphV5 | dict[str, Any]) -> str:
    """Render a human review markdown outline from a stage-1 graph."""
    if isinstance(graph, NarrativeGraphV5):
        payload = graph.model_dump(mode="json")
    else:
        payload = dict(graph or {})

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
        str(item.get("cast_id") or ""): _line(item.get("name") or item.get("cast_id"))
        for item in cast
        if item.get("cast_id")
    }
    location_names = {
        str(item.get("location_id") or ""): _line(item.get("name") or item.get("location_id"))
        for item in locations
        if item.get("location_id")
    }
    prop_names = {
        str(item.get("prop_id") or ""): _line(item.get("name") or item.get("prop_id"))
        for item in props
        if item.get("prop_id")
    }

    lines: list[str] = [
        f"# {_line(project.get('title') or project.get('project_id') or 'Atom Outline')}",
        "",
        "<!-- atom_outline: story_atom stages world/story/enrich/scenes -->",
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
            name = cast_names.get(str(item.get("cast_id") or ""), "")
            desc = _line(item.get("role") or item.get("summary") or "")
            lines.append(f"- **{name}** (`{item.get('cast_id')}`){(': ' + desc) if desc else ''}")
    else:
        lines.append("- _(none)_")
    lines.extend(["", "## Locations", ""])
    if locations:
        for item in locations:
            name = location_names.get(str(item.get("location_id") or ""), "")
            lines.append(f"- **{name}** (`{item.get('location_id')}`)")
    else:
        lines.append("- _(none)_")
    lines.extend(["", "## Props", ""])
    if props:
        for item in props:
            name = prop_names.get(str(item.get("prop_id") or ""), "")
            lines.append(f"- **{name}** (`{item.get('prop_id')}`)")
    else:
        lines.append("- _(none)_")
    lines.extend(["", "## Scenes", ""])
    if not scenes:
        # A trailer never runs the `scenes` phase: its containers are built by
        # the stage-3 `cut`, which selects across the finished world. Calling
        # that "incomplete" reads as a failure on a pass that did all it owed.
        lines.append(
            "_The cut assembles this trailer's shots after World approval._"
            if not _stage1_authors_scenes(project)
            else "_No scenes yet — Story Atom stage 4 (scenes) incomplete._"
        )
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
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def materialize_atom_outline_artifacts(
    project_dir: Path | str,
    graph: NarrativeGraphV5 | dict[str, Any],
) -> dict[str, Any]:
    """Write outline review artifacts from the Story Atom 1–4 graph.

    Returns a small report of paths written. Always dual-writes the legacy
    ``outline_skeleton.md`` path so older readers still hydrate.
    """
    root = Path(project_dir).resolve()
    markdown = atom_outline_markdown(graph)
    atom_path = root / ATOM_OUTLINE_MD
    legacy_path = root / LEGACY_OUTLINE_SKELETON_MD
    atom_path.parent.mkdir(parents=True, exist_ok=True)
    atom_path.write_text(markdown, encoding="utf-8")
    legacy_path.write_text(markdown, encoding="utf-8")

    if isinstance(graph, NarrativeGraphV5):
        payload = graph.model_dump(mode="json")
    else:
        payload = dict(graph or {})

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
