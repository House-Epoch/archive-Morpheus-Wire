from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException


@dataclass(frozen=True)
class ImageRouteDependencies:
    project_dir: Callable[[], Path]
    tag_all_project_images: Callable[[Path], Any]


def create_image_router(deps: ImageRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.post("/api/images/tag-all")
    async def tag_all_images() -> dict[str, Any]:
        """Tag all existing cast/location/prop/mood images with entity name overlays."""
        try:
            tagged = deps.tag_all_project_images(deps.project_dir())
            return {"success": True, "tagged": tagged}
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    return router
