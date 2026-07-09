from __future__ import annotations

from pathlib import Path
from typing import Any

from core.visual_references import normalize_visual_references
from web.workspace_assets import project_file_url as _project_file_url
from web.workspace_sources import _build_source_documents
from web.workspace_state import read_text


def _build_creative_concept(
    project_dir: Path,
    manifest: dict[str, Any],
    onboarding: dict[str, Any],
) -> dict[str, Any]:
    project_name = manifest.get("projectName") or onboarding.get("projectName") or project_dir.name
    pitch_md = read_text(project_dir / "source_files" / "pitch.md")
    # Coerce to str: PowerShell ConvertTo-Json can persist Get-Content strings as
    # objects with a "value" field (PSPath/PSChildName metadata), which used to
    # crash workspace_snapshot via AttributeError on .splitlines().
    raw_summary = onboarding.get("extraDetails")
    if isinstance(raw_summary, dict):
        raw_summary = (
            raw_summary.get("value")
            or raw_summary.get("sourceText")
            or raw_summary.get("text")
            or ""
        )
    if raw_summary is None:
        raw_summary = ""
    if not isinstance(raw_summary, str):
        raw_summary = str(raw_summary)
    source_summary = raw_summary.strip() or pitch_md.strip()
    first_line = next((line.strip() for line in source_summary.splitlines() if line.strip()), "")
    genres = onboarding.get("genre") or onboarding.get("genres") or []
    if isinstance(genres, str):
        genre_text = genres
    else:
        genre_text = ", ".join(str(item) for item in genres if str(item).strip())
    moods = onboarding.get("mood") or []
    if isinstance(moods, str):
        tone = moods
    else:
        tone = ", ".join(str(item) for item in moods if str(item).strip())

    visual_references = []
    for ref in normalize_visual_references(onboarding.get("visualReferences"), project_dir=project_dir):
        visual_references.append(
            {
                **ref,
                "imageUrl": _project_file_url(project_dir, ref.get("path")),
            }
        )

    return {
        "title": project_name,
        "logline": first_line or f"{project_name} concept",
        "synopsis": source_summary,
        "tone": tone,
        "genre": genre_text,
        "sourceText": source_summary,
        "sourceDocuments": _build_source_documents(project_dir),
        "visualReferences": visual_references,
    }
