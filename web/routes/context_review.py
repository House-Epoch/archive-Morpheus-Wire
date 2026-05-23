from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from core.visual_references import apply_visual_references_to_onboarding


class UIContextIdeaRequest(BaseModel):
    sourceText: str = ""
    visualReferences: list[dict[str, Any]] | None = None


@dataclass(frozen=True)
class ContextReviewRouteDependencies:
    assert_project: Callable[[str], Path]
    load_json: Callable[[Path, Any], Any]
    mark_project_file_change: Callable[..., None]
    sync_project_asset_if_needed: Callable[[Path, str | Path], Awaitable[dict[str, Any] | None]]
    sync_context_review_if_needed: Callable[[], Awaitable[None]]
    ensure_pipeline_catchup: Callable[[str], Awaitable[None]]
    workspace_snapshot: Callable[[str], Awaitable[Any]]


def create_context_review_router(deps: ContextReviewRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.put("/api/projects/{project_id}/context-review/idea")
    async def update_context_review_idea(
        project_id: str,
        req: UIContextIdeaRequest,
    ) -> Any:
        project_dir = deps.assert_project(project_id)
        source_text = str(req.sourceText or "").strip()

        onboarding_path = project_dir / "source_files" / "onboarding_config.json"
        onboarding_path.parent.mkdir(parents=True, exist_ok=True)
        onboarding = deps.load_json(onboarding_path, {})
        if not isinstance(onboarding, dict):
            onboarding = {}
        onboarding["extraDetails"] = source_text
        visual_reference_paths: list[Path] = []
        if req.visualReferences is not None:
            _refs, visual_reference_paths = apply_visual_references_to_onboarding(
                project_dir,
                onboarding,
                req.visualReferences,
                source="context_review",
            )
        onboarding_path.write_text(json.dumps(onboarding, indent=2) + "\n", encoding="utf-8")
        rel_onboarding = onboarding_path.relative_to(project_dir)
        deps.mark_project_file_change(project_dir, rel_onboarding, source="ui_context_review")
        await deps.sync_project_asset_if_needed(project_dir, rel_onboarding)
        for rel_visual_path in visual_reference_paths:
            deps.mark_project_file_change(project_dir, rel_visual_path, source="ui_context_review")
            await deps.sync_project_asset_if_needed(project_dir, rel_visual_path)

        pitch_path = project_dir / "source_files" / "pitch.md"
        pitch_path.parent.mkdir(parents=True, exist_ok=True)
        if source_text:
            pitch_path.write_text(source_text + "\n", encoding="utf-8")
        elif pitch_path.exists():
            pitch_path.write_text("", encoding="utf-8")
        rel_pitch = pitch_path.relative_to(project_dir)
        deps.mark_project_file_change(project_dir, rel_pitch, source="ui_context_review")
        await deps.sync_project_asset_if_needed(project_dir, rel_pitch)

        await deps.sync_context_review_if_needed()
        await deps.ensure_pipeline_catchup(project_id)
        return await deps.workspace_snapshot(project_id)

    return router
