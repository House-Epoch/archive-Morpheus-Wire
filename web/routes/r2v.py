from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter


@dataclass(frozen=True)
class R2VRouteDependencies:
    assert_project: Callable[[str], Path]
    downsample_many: Callable[..., list[Any]]
    sync_project_asset_if_needed: Callable[[Path, str | Path], Awaitable[dict[str, Any] | None]]


def create_r2v_router(deps: R2VRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.post("/api/projects/{project_id}/r2v/downsample")
    async def post_r2v_downsample(project_id: str) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)

        composed = project_dir / "frames" / "composed"
        cast_composites = project_dir / "cast" / "composites"

        composed_out = project_dir / "frames" / "composed_video_input"
        cast_out = project_dir / "cast" / "composites_video_input"

        composed_sources = sorted(composed.glob("*.png")) + sorted(composed.glob("*.jpg"))
        cast_sources = sorted(cast_composites.glob("*.png")) + sorted(cast_composites.glob("*.jpg"))

        composed_results = deps.downsample_many(composed_sources, composed_out, letterbox=False)
        cast_results = deps.downsample_many(cast_sources, cast_out, letterbox=True)

        applied = 0
        for result in composed_results + cast_results:
            if result.applied:
                applied += 1
                try:
                    await deps.sync_project_asset_if_needed(
                        project_dir,
                        result.dest.relative_to(project_dir).as_posix(),
                    )
                except Exception as exc:  # noqa: BLE001 - best-effort asset mirror
                    logging.getLogger("R2VDownsample").warning(
                        "Sync failed for %s: %s",
                        result.dest,
                        exc,
                        extra={"event": "r2v_downsample_sync_failed", "project_id": project_id},
                    )

        return {
            "applied": applied,
            "composed": [result.to_dict() for result in composed_results],
            "cast": [result.to_dict() for result in cast_results],
            "summary": (
                f"Downsampled {applied} asset"
                f"{'s' if applied != 1 else ''} for r2v video generation."
            ),
        }

    return router
