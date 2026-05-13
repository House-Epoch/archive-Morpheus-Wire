"""Deterministic Bible artifact builder.

Reads ``creative_output/outline_skeleton.md`` and projects the entity and story
foundation data into reviewable JSON files under ``{project_dir}/bible``.
This module intentionally makes no LLM calls.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pipeline.graph.parser import parse_skeleton


def _model_to_json(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {str(k): _model_to_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_model_to_json(item) for item in value]
    return value


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp_path.replace(path)
    return path


def _extract_story_foundation(skeleton_text: str) -> dict[str, Any]:
    foundation_end = skeleton_text.find("///CAST:")
    foundation_text = skeleton_text[:foundation_end] if foundation_end >= 0 else skeleton_text

    def _clean_section(value: str) -> str:
        lines: list[str] = []
        for raw_line in value.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            line = re.sub(r"^[-*]\s*", "", line)
            line = re.sub(r"^\d+\.\s*", "", line)
            line = re.sub(
                r"^(?:\*\*)?(?:Story premise|Arc summary|Thematic through-lines)(?:\*\*)?\s*(?:[—:-])?\s*",
                "",
                line,
                flags=re.IGNORECASE,
            )
            line = line.strip()
            if line:
                lines.append(line)
        return "\n".join(lines).strip()

    def _section(label: str) -> str:
        labels = ["Story premise", "Arc summary", "Thematic through-lines"]
        other_labels = [re.escape(item) for item in labels if item.lower() != label.lower()]
        next_label = "|".join(other_labels)
        pattern = (
            rf"(?ims)(?:^|\n)\s*(?:[-*]\s*)?(?:\*\*)?{re.escape(label)}(?:\*\*)?"
            rf"\s*(?:[—:-])?\s*(.*?)"
            rf"(?=\n\s*(?:[-*]\s*)?(?:\*\*)?(?:{next_label})(?:\*\*)?\s*(?:[—:-])?"
            rf"|\n\s*#{1,6}\s+[A-Z]\.?\s+|\n///[A-Z_]+:|\Z)"
        )
        match = re.search(pattern, foundation_text)
        if not match:
            return ""
        return _clean_section(match.group(1))

    lines = skeleton_text.splitlines()
    non_tag_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("///"):
            continue
        non_tag_lines.append(stripped)
        if len(" ".join(non_tag_lines)) >= 1200:
            break

    scene_titles: list[str] = []
    for match in re.finditer(r"^///SCENE:\s*(.+)$", skeleton_text, flags=re.MULTILINE):
        raw = match.group(1)
        title_match = re.search(r"(?:^|\|)\s*title=([^|]+)", raw)
        if title_match:
            scene_titles.append(title_match.group(1).strip())

    story_premise = _section("Story premise")
    arc_summary = _section("Arc summary")
    thematic_text = _section("Thematic through-lines")
    thematic_through_lines = [
        line.strip()
        for line in thematic_text.splitlines()
        if line.strip()
    ]

    return {
        "foundation_excerpt": "\n".join(non_tag_lines).strip(),
        "story_premise": story_premise,
        "scene_count": len(scene_titles),
        "scene_titles": scene_titles,
        "thematic_through_lines": thematic_through_lines,
        "arc_summary": arc_summary,
    }


def build_bible(project_dir: str | Path) -> dict[str, str]:
    """Build Bible JSON artifacts for a project.

    Returns a mapping of logical artifact name to project-relative path.
    """
    base = Path(project_dir)
    skeleton_path = base / "creative_output" / "outline_skeleton.md"
    if not skeleton_path.exists():
        raise FileNotFoundError(f"outline_skeleton.md not found: {skeleton_path}")

    skeleton_text = skeleton_path.read_text(encoding="utf-8")
    warnings: list[str] = []
    parsed = parse_skeleton(skeleton_text, warnings)

    bible_dir = base / "bible"
    cast_path = _write_json(
        bible_dir / "bible_cast.json",
        {
            "cast": [_model_to_json(item) for item in parsed.get("cast", [])],
            "warnings": warnings,
        },
    )
    locations_path = _write_json(
        bible_dir / "bible_locations.json",
        {
            "locations": [_model_to_json(item) for item in parsed.get("locations", [])],
            "warnings": warnings,
        },
    )
    props_path = _write_json(
        bible_dir / "bible_props.json",
        {
            "props": [_model_to_json(item) for item in parsed.get("props", [])],
            "warnings": warnings,
        },
    )
    summary_path = _write_json(
        bible_dir / "bible_summary.json",
        {
            **_extract_story_foundation(skeleton_text),
            "entity_counts": {
                "cast": len(parsed.get("cast", [])),
                "locations": len(parsed.get("locations", [])),
                "props": len(parsed.get("props", [])),
            },
            "warnings": warnings,
        },
    )

    return {
        "cast": cast_path.relative_to(base).as_posix(),
        "locations": locations_path.relative_to(base).as_posix(),
        "props": props_path.relative_to(base).as_posix(),
        "summary": summary_path.relative_to(base).as_posix(),
    }


__all__ = ["build_bible"]
