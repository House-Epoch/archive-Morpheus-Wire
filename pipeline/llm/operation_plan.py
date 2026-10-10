"""Non-submitting Chat-Write-style operation planning for Morpheus.

This module only plans the agent loop's next operation. It never invokes a
provider, CLI, or media job. Story Atom remains the source of graph/Bible
context; the resulting plan treats that context and tagged references as
ingredients for the selected output path.
"""
from __future__ import annotations

from typing import Any


def plan_output_operations(
    *,
    project_context: dict[str, Any],
    bible_ready: bool,
    references_ready: bool,
) -> dict[str, Any]:
    """Return a fail-closed operation plan for the Morpheus agent loop."""
    if not bible_ready:
        return {"status": "needs_context", "question": "What story, scope, and intended output should Morpheus understand first?", "operations": []}

    output = str(project_context.get("desired_output") or "").strip().lower()
    if output not in {"cinematic", "stills", "video", "cinematic_stills", "comic", "comics", "comic_book", "both"}:
        return {"status": "needs_clarification", "question": "Should this become cinematic stills/video, comic pages, or both?", "operations": []}
    if not references_ready:
        return {"status": "references_needed", "operations": ["prepare_tagged_references"], "media_submission": False}

    operations: list[str] = []
    if output in {"cinematic", "stills", "video", "cinematic_stills", "both"}:
        operations.extend(["create_cinematic_stills"])
        if output in {"cinematic", "video", "both"}:
            operations.append("tell_story_with_video")
    if output in {"comic", "comics", "comic_book", "both"}:
        operations.append("create_comic_pages")

    return {
        "status": "ready",
        "operations": operations,
        "ingredients": ["story_atom_bible", "tagged_references"],
        "video_defaults": {
            "resolution": str(project_context.get("resolution") or "480p"),
            "bitrate_mode": "standard",
            "target_duration_seconds": project_context.get("target_duration_seconds") or "15-30",
        },
        "project_agreement": {
            "duration_seconds": project_context.get("agreed_duration_seconds"),
            "scope": [item.strip() for item in str(project_context.get("agreed_scope") or "").split(",") if item.strip()],
        },
        "media_submission": False,
    }
