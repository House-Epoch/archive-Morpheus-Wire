"""Workspace project summary helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.project_runtime_config import project_scopes_from_config
from web.workspace_assets import project_file_url as _project_file_url
from web.workspace_cover import (
    _load_project_cover_meta,
    _manifest_project_cover,
    _project_cover_rel,
)
from web.workspace_graph_data import load_workspace_graph_data as _graph_data
from web.workspace_phase_status import _status_from_phase_files
from web.workspace_state import load_json
from web.workspace_utils import _sentence_limited_summary


def _project_selection_description(project_dir: Path, onboarding: dict[str, Any]) -> str:
    graph = _graph_data(project_dir)
    world = graph.get("world") if isinstance(graph, dict) else {}
    if isinstance(world, dict):
        world_description = _sentence_limited_summary(
            world.get("world_description"),
            world.get("culture"),
            world.get("era"),
        )
        if world_description:
            return world_description

    bible_summary = load_json(project_dir / "bible" / "bible_summary.json", {})
    if isinstance(bible_summary, dict):
        bible_description = _sentence_limited_summary(
            bible_summary.get("story_premise"),
            bible_summary.get("foundation_excerpt"),
        )
        if bible_description:
            return bible_description

    cover_meta = _load_project_cover_meta(project_dir)
    cover_description = _sentence_limited_summary(cover_meta.get("summary"))
    if cover_description:
        return cover_description

    return _sentence_limited_summary(onboarding.get("extraDetails"))


def _build_project_summary(
    project_id: str,
    project_dir: Path,
    manifest: dict[str, Any],
    onboarding: dict[str, Any],
    completion_state: dict[int, bool] | None = None,
) -> dict[str, Any]:
    status, progress = _status_from_phase_files(project_dir, manifest, completion_state=completion_state)
    phase0 = (manifest.get("phases") or {}).get("phase_0", {}) or {}
    created_at = phase0.get("completedAt") or datetime.now(timezone.utc).isoformat()
    updated_at = manifest.get("updatedAt") or created_at
    cover_meta = _load_project_cover_meta(project_dir)
    manifest_cover = _manifest_project_cover(manifest)
    cover_rel = _project_cover_rel(project_dir, manifest=manifest, completion_state=completion_state)
    return {
        "id": project_id,
        "name": manifest.get("projectName") or onboarding.get("projectName") or project_id,
        "description": _project_selection_description(project_dir, onboarding),
        "status": status,
        "createdAt": created_at,
        "updatedAt": updated_at,
        "creativityLevel": (
            "creative"
            if onboarding.get("creativeFreedom") == "unbounded"
            else onboarding.get("creativeFreedom", "balanced")
        ),
        "projectScope": onboarding.get("projectScope", "film"),
        # Full ordered scope list (primary first); the scalar above stays the
        # legacy mirror so pre-multi-scope clients keep working.
        "projectScopes": project_scopes_from_config(onboarding),
        "beatBudget": onboarding.get("beatBudget", "auto"),
        "generationMode": "assisted",
        "progress": progress,
        "coverImageUrl": _project_file_url(project_dir, cover_rel),
        "coverSummary": cover_meta.get("summary") or manifest_cover.get("summary"),
        "coverGenerationStatus": cover_meta.get("generationStatus") or manifest_cover.get("generationStatus"),
    }
