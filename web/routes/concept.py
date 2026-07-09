from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, UploadFile

from core.visual_references import (
    IMAGE_SUFFIXES,
    apply_visual_references_to_onboarding,
)


@dataclass(frozen=True)
class ConceptRouteDependencies:
    assert_project: Callable[[str], Path]
    creative_concept_payload: Callable[[str], dict[str, Any]]
    load_json: Callable[[Path, Any], Any]
    mark_project_file_change: Callable[..., None]
    sync_project_asset_if_needed: Callable[[Path, str | Path], Awaitable[dict[str, Any] | None]]
    get_projects_persistence: Callable[[Any], Any | None]
    get_http_client: Callable[[], Any]
    ensure_pipeline_catchup: Callable[[str], Awaitable[None]]
    log_exception: Callable[..., None]
    read_source_document_text: Callable[[Path], str]
    project_file_url: Callable[[str | Path | None], str | None]


def create_concept_router(deps: ConceptRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{project_id}/concept")
    async def get_project_concept(project_id: str) -> dict[str, Any]:
        return deps.creative_concept_payload(project_id)

    @router.post("/api/projects/{project_id}/concept/upload")
    async def upload_project_concept_file(
        project_id: str,
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        source_dir = project_dir / "source_files"
        source_dir.mkdir(parents=True, exist_ok=True)
        target = source_dir / (file.filename or "upload.bin")
        content = await file.read()
        target.write_bytes(content)
        rel_path = target.relative_to(project_dir)
        deps.mark_project_file_change(project_dir, rel_path, source="ui_concept_upload")
        await deps.sync_project_asset_if_needed(project_dir, rel_path)

        onboarding_path = source_dir / "onboarding_config.json"
        onboarding = deps.load_json(onboarding_path, {})
        if not isinstance(onboarding, dict):
            onboarding = {}
        source_files = [
            str(item)
            for item in (onboarding.get("sourceFiles") or [])
            if isinstance(item, str) and item.strip()
        ]
        rel_text = str(rel_path)
        if rel_text not in source_files:
            onboarding["sourceFiles"] = [*source_files, rel_text]
            onboarding_path.write_text(json.dumps(onboarding, indent=2) + "\n", encoding="utf-8")
            rel_onboarding = onboarding_path.relative_to(project_dir)
            deps.mark_project_file_change(
                project_dir,
                rel_onboarding,
                source="ui_concept_upload",
            )
            await deps.sync_project_asset_if_needed(project_dir, rel_onboarding)

        is_image = target.suffix.lower() in IMAGE_SUFFIXES
        extracted_text = "" if is_image else deps.read_source_document_text(target)

        return {
            "text": extracted_text,
            "path": rel_text,
            "isImage": is_image,
            "imageUrl": deps.project_file_url(rel_path) if is_image else None,
        }

    @router.post("/api/projects/{project_id}/concept")
    async def set_project_concept(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        onboarding_path = project_dir / "source_files" / "onboarding_config.json"
        onboarding_path.parent.mkdir(parents=True, exist_ok=True)
        onboarding = deps.load_json(onboarding_path, {})
        onboarding["extraDetails"] = (
            payload.get("synopsis")
            or payload.get("sourceText")
            or onboarding.get("extraDetails", "")
        )
        if payload.get("genre"):
            onboarding["genre"] = [
                item.strip()
                for item in str(payload["genre"]).split(",")
                if item.strip()
            ]
        elif payload.get("genres"):
            genres = payload.get("genres") or []
            if isinstance(genres, str):
                onboarding["genre"] = [
                    item.strip()
                    for item in genres.split(",")
                    if item.strip()
                ]
            else:
                onboarding["genre"] = [
                    str(item).strip()
                    for item in genres
                    if str(item).strip()
                ]
        if payload.get("tone"):
            onboarding["mood"] = [
                item.strip()
                for item in str(payload["tone"]).split(",")
                if item.strip()
            ]
        if payload.get("mediaStyle"):
            style_slug = str(payload["mediaStyle"]).strip()
            onboarding["mediaStyle"] = style_slug
            from pipeline.graph.prompt_assembler import MEDIA_STYLE_PREFIX as _STYLE_PREFIX_TABLE

            if style_slug in _STYLE_PREFIX_TABLE:
                onboarding["mediaStylePrefix"] = _STYLE_PREFIX_TABLE[style_slug]
            elif not onboarding.get("mediaStylePrefix"):
                onboarding["mediaStylePrefix"] = _STYLE_PREFIX_TABLE.get("live_clear", "")
        if payload.get("frameCount") is not None:
            frame_count = payload.get("frameCount")
            onboarding["frameBudget"] = (
                frame_count
                if frame_count not in ("", None)
                else onboarding.get("frameBudget", "auto")
            )
        elif "frameBudget" not in onboarding:
            # Frame target removed from onboarding UI; coverage is story-driven.
            onboarding["frameBudget"] = "auto"

        if payload.get("projectType") is not None:
            project_type = str(payload.get("projectType") or "").strip().lower().replace("-", "_")
            allowed_types = {"film", "music_video", "comic", "trailer"}
            if project_type not in allowed_types:
                project_type = "film"
            # Only film is production-ready; coerce disabled types to film.
            if project_type != "film":
                project_type = "film"
            onboarding["projectType"] = project_type
            # Map UI project type → pipeline tag used by graph/project node.
            pipeline_by_type = {
                "film": "story_upload",
                "music_video": "music_video",
                "comic": "comic",
                "trailer": "trailer",
            }
            onboarding["pipeline"] = pipeline_by_type.get(project_type, "story_upload")
        elif not onboarding.get("projectType"):
            onboarding["projectType"] = "film"
            if not onboarding.get("pipeline"):
                onboarding["pipeline"] = "story_upload"

        if payload.get("creativityLevel"):
            creativity = str(payload["creativityLevel"]).strip().lower()
            if creativity not in {"strict", "balanced", "creative", "unbounded"}:
                creativity = "balanced"
            from core.morpheuswire_contracts import creative_freedom_contract, default_dialogue_workflow

            freedom = creative_freedom_contract(creativity)
            onboarding["creativeFreedom"] = creativity
            onboarding["creativeFreedomPermission"] = freedom["permission"]
            onboarding["creativeFreedomFailureModes"] = freedom["failure_modes"]
            onboarding["dialoguePolicy"] = freedom["dialogue_policy"]
            onboarding["dialogueWorkflow"] = default_dialogue_workflow()

        from pipeline.graph.prompt_assembler import MEDIA_STYLE_PREFIX as _STYLE_PREFIX_TABLE

        if not onboarding.get("mediaStyle"):
            onboarding["mediaStyle"] = "live_clear"
        if not onboarding.get("mediaStylePrefix"):
            style_slug = onboarding["mediaStyle"]
            onboarding["mediaStylePrefix"] = _STYLE_PREFIX_TABLE.get(
                style_slug,
                _STYLE_PREFIX_TABLE.get("live_clear", ""),
            )

        if not onboarding.get("conceptSubmittedAt"):
            onboarding["conceptSubmittedAt"] = datetime.now(timezone.utc).isoformat()
        onboarding.pop("initialDescription", None)
        visual_reference_paths: list[Path] = []
        if "visualReferences" in payload:
            _refs, visual_reference_paths = apply_visual_references_to_onboarding(
                project_dir,
                onboarding,
                payload.get("visualReferences"),
                source="onboarding",
            )
        onboarding_path.write_text(json.dumps(onboarding, indent=2) + "\n", encoding="utf-8")
        rel_onboarding = onboarding_path.relative_to(project_dir)
        deps.mark_project_file_change(project_dir, rel_onboarding, source="ui_concept_update")
        await deps.sync_project_asset_if_needed(project_dir, rel_onboarding)
        for rel_visual_path in visual_reference_paths:
            deps.mark_project_file_change(project_dir, rel_visual_path, source="ui_concept_update")
            await deps.sync_project_asset_if_needed(project_dir, rel_visual_path)

        pitch_path = project_dir / "source_files" / "pitch.md"
        pitch_path.parent.mkdir(parents=True, exist_ok=True)
        source_text = payload.get("sourceText") or payload.get("synopsis") or ""
        if source_text:
            pitch_path.write_text(str(source_text).strip() + "\n", encoding="utf-8")
            rel_pitch = pitch_path.relative_to(project_dir)
            deps.mark_project_file_change(project_dir, rel_pitch, source="ui_concept_update")
            await deps.sync_project_asset_if_needed(project_dir, rel_pitch)

        persistence = deps.get_projects_persistence(deps.get_http_client())
        if persistence is not None:
            try:
                await persistence.ensure_project(project_dir, include_graph_snapshot=True)
            except Exception as exc:  # noqa: BLE001 - persistence mirror is advisory
                deps.log_exception(
                    "SupabasePersistence",
                    "concept_project_ensure_failed",
                    exc,
                    level=logging.WARNING,
                    project_id=project_dir.name,
                )

        try:
            await deps.ensure_pipeline_catchup(project_id)
        except Exception as exc:  # noqa: BLE001 - catch-up is advisory here
            deps.log_exception(
                "PipelineCatchup",
                "concept_update_catchup_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
            )
        return deps.creative_concept_payload(project_id)

    return router
