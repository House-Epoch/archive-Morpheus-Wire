from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile


@dataclass(frozen=True)
class CoverRouteDependencies:
    assert_project: Callable[[str], Path]
    save_cover_upload_as_png: Callable[[Path, bytes], Path]
    record_cover_upload_meta: Callable[[Path], None]
    sync_project_asset_if_needed: Callable[[Path, str | Path], Awaitable[dict[str, Any] | None]]
    project_file_url: Callable[[str | Path | None], str | None]


def create_cover_router(deps: CoverRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.post("/api/projects/{project_id}/cover")
    async def post_project_cover_upload(
        project_id: str,
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        if file.content_type and not file.content_type.startswith("image/"):
            raise HTTPException(
                status_code=400,
                detail=f"Cover must be an image, got {file.content_type}",
            )
        data = await file.read()
        target = deps.save_cover_upload_as_png(project_dir, data)
        deps.record_cover_upload_meta(project_dir)
        asset_row = await deps.sync_project_asset_if_needed(
            project_dir,
            "reports/project_cover.png",
        )
        await deps.sync_project_asset_if_needed(project_dir, "reports/project_cover_summary.md")
        await deps.sync_project_asset_if_needed(project_dir, "reports/project_cover_meta.json")
        await deps.sync_project_asset_if_needed(project_dir, "project_manifest.json")
        return {
            "applied": True,
            "path": "reports/project_cover.png",
            "imageUrl": deps.project_file_url(
                target.relative_to(project_dir).as_posix()
            ),
            "storageObjectPath": (asset_row or {}).get("storage_object_path"),
            "bytes": target.stat().st_size,
        }

    return router
