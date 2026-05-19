from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from web.workspace_graph import graph_path
from web.workspace_state import invalidate_workspace_snapshot_cache, load_json, read_text
from web.workspace_utils import _graph_registry


def _context_review_field(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text.replace("|", "/")


def _context_review_entity_image(entity_type: str, item: dict[str, Any]) -> str:
    if entity_type == "cast":
        return _context_review_field(item.get("composite_path") or item.get("storage_object_path") or "")
    if entity_type == "location":
        return _context_review_field(item.get("primary_image_path") or item.get("storage_object_path") or "")
    return _context_review_field(item.get("image_path") or item.get("storage_object_path") or "")


def write_context_review_from_graph(project_dir: Path) -> Path:
    """Mirror UI-authored graph entity notes into source_files.

    Phase 1 reads source_files directly. Keeping this compact text mirror
    lets the Creative Coordinator see operator-provided entities, image
    labels, and embedded state/sublocation hints before it writes the
    parser-owned skeleton, without making graph edits rewrite Phase 1 on
    already-running projects.
    """

    graph = load_json(graph_path(project_dir), {})
    onboarding = load_json(project_dir / "source_files" / "onboarding_config.json", {})
    starting_idea = onboarding.get("extraDetails") or read_text(project_dir / "source_files" / "pitch.md")
    out_path = project_dir / "source_files" / "context_review.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    lines: list[str] = [
        "# Context_Review",
        "",
        "Starting idea:",
        _context_review_field(starting_idea),
        "",
        "These operator-provided story items are suggestions for Phase 1. Preserve ids/names when they match the source, reconcile contradictions with the uploaded story, and keep one persona per cast id.",
        "",
        "**Cast",
    ]

    cast_registry = _graph_registry(graph, "cast")
    for cast_id, item in sorted(cast_registry.items()):
        identity = item.get("identity") if isinstance(item.get("identity"), dict) else {}
        appearance = _context_review_field(
            " ".join(
                part
                for part in [
                    str(identity.get("head") or ""),
                    str(identity.get("eyes") or ""),
                    str(identity.get("hair") or ""),
                    str(identity.get("face") or ""),
                    str(identity.get("skin") or ""),
                    str(identity.get("build") or ""),
                    str(identity.get("stature") or ""),
                    str(identity.get("upperbody") or ""),
                    str(identity.get("lowerbody") or ""),
                ]
                if part
            )
        )
        description = _context_review_field(item.get("story_summary") or item.get("personality") or item.get("arc_summary") or "")
        lines.extend(
            [
                "///Cast",
                f"/:id={cast_id}",
                f"/:name={_context_review_field(item.get('name') or item.get('display_name') or cast_id)}",
                f"/:description={description}",
                f"/:appearance={appearance}",
                f"/:reference_image_path={_context_review_entity_image('cast', item)}",
            ]
        )
        variants = item.get("state_variants") if isinstance(item.get("state_variants"), dict) else {}
        for tag, raw in sorted(variants.items()):
            if str(tag) == "base" or not isinstance(raw, dict):
                continue
            lines.extend(
                [
                    "//:State",
                    f"/:id={_context_review_field(raw.get('state_tag') or tag)}",
                    f"/:name={_context_review_field(raw.get('name') or raw.get('state_tag') or tag)}",
                    f"/:description={_context_review_field(raw.get('description') or '')}",
                ]
            )
        lines.append("")

    lines.append("**Location")
    location_registry = _graph_registry(graph, "locations")
    for location_id, item in sorted(location_registry.items()):
        lines.extend(
            [
                "///Locations",
                f"/:id={location_id}",
                f"/:name={_context_review_field(item.get('name') or location_id)}",
                f"/:description={_context_review_field(item.get('story_summary') or item.get('description') or '')}",
                f"/:size={_context_review_field(item.get('size') or '')}",
                f"/:structures={_context_review_field(item.get('structures') or '')}",
                f"/:appearance={_context_review_field(item.get('appearance') or item.get('description') or '')}",
                f"/:views={_context_review_field(item.get('views') or '')}",
                f"/:parent={_context_review_field(item.get('parent_location_id') or '')}",
                f"/:reference_image_path={_context_review_entity_image('location', item)}",
                "",
            ]
        )

    lines.append("**Props")
    prop_registry = _graph_registry(graph, "props")
    for prop_id, item in sorted(prop_registry.items()):
        lines.extend(
            [
                "///Props",
                f"/:id={prop_id}",
                f"/:name={_context_review_field(item.get('name') or prop_id)}",
                f"/:description={_context_review_field(item.get('story_summary') or item.get('description') or '')}",
                f"/:appearance={_context_review_field(item.get('appearance') or item.get('description') or '')}",
                f"/:use={_context_review_field(item.get('use') or '')}",
                f"/:reference_image_path={_context_review_entity_image('prop', item)}",
            ]
        )
        variants = item.get("state_variants") if isinstance(item.get("state_variants"), dict) else {}
        for tag, raw in sorted(variants.items()):
            if not isinstance(raw, dict):
                continue
            lines.extend(
                [
                    "//:State",
                    f"/:id={_context_review_field(raw.get('state_tag') or tag)}",
                    f"/:name={_context_review_field(raw.get('name') or raw.get('state_tag') or tag)}",
                    f"/:description={_context_review_field(raw.get('description') or raw.get('appearance') or '')}",
                    f"/:use={_context_review_field(raw.get('use') or raw.get('operation') or '')}",
                ]
            )
        lines.append("")

    out_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    invalidate_workspace_snapshot_cache(project_dir)
    return out_path
