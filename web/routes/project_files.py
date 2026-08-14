from __future__ import annotations

import asyncio
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query


@dataclass(frozen=True)
class ProjectFileRouteDependencies:
    ensure_default_project_dir: Callable[[], Awaitable[Path]]
    assert_project: Callable[[str], Path]
    set_project_context: Callable[[Path], Any]
    reset_project_context: Callable[[Any], None]
    project_file_response: Callable[[Path, str], Awaitable[Any]]
    get_assets_persistence: Callable[[Any], Any | None]
    get_http_client: Callable[[], Any]
    should_persist_rel_path: Callable[[str], bool]
    thumbnail_response: Callable[..., Any]


def create_project_file_router(deps: ProjectFileRouteDependencies) -> APIRouter:
    router = APIRouter()
    # Pillow decode/resize/WebP encode is synchronous CPU work. Calling it
    # inline from an async route blocked the entire web event loop when a cold
    # workspace requested dozens of thumbnails at once (live: successful
    # cold renders averaged 16s while unrelated requests queued behind them).
    # Keep a small per-process work pool and run the blocking portion in
    # threads. The browser can queue more requests, but only this many source
    # downloads/renders contend for CPU and memory at once.
    try:
        thumbnail_concurrency = max(
            1,
            min(8, int(os.getenv("THUMBNAIL_RENDER_CONCURRENCY", "4"))),
        )
    except (TypeError, ValueError):
        thumbnail_concurrency = 4
    thumbnail_work_slots = asyncio.Semaphore(thumbnail_concurrency)

    async def thumbnail_for_project(
        project_dir: Path,
        requested_path: str,
        *,
        width: int | None,
        height: int | None,
        fit: str,
        fmt: str,
        quality: int | None,
    ) -> Any:
        async with thumbnail_work_slots:
            normalized = Path(requested_path).as_posix().lstrip("./")
            local_target = (project_dir / normalized).resolve()
            target = local_target
            persistence = deps.get_assets_persistence(deps.get_http_client())
            if (
                not target.exists()
                and persistence is not None
                and deps.should_persist_rel_path(normalized)
            ):
                try:
                    target = await persistence.mirror_remote_asset_to_cache(project_dir, normalized)
                except FileNotFoundError:
                    pass
            thumbnail_root = (
                project_dir
                if target == local_target
                else project_dir / ".cache" / "supabase_mirror"
            )
            return await asyncio.to_thread(
                deps.thumbnail_response,
                thumbnail_root,
                normalized,
                width=width,
                height=height,
                fit=fit,
                fmt=fmt,
                quality=quality,
            )

    @router.get("/api/project/file/{requested_path:path}")
    async def get_project_file(requested_path: str) -> Any:
        project_dir = await deps.ensure_default_project_dir()
        token = deps.set_project_context(project_dir)
        try:
            return await deps.project_file_response(project_dir, requested_path)
        finally:
            deps.reset_project_context(token)

    @router.get("/api/project/thumbnail/{requested_path:path}")
    async def get_project_thumbnail(
        requested_path: str,
        w: int | None = Query(default=None),
        h: int | None = Query(default=None),
        fit: str = Query(default="inside"),
        format: str = Query(default="webp"),
        q: int | None = Query(default=None),
    ) -> Any:
        project_dir = await deps.ensure_default_project_dir()
        token = deps.set_project_context(project_dir)
        try:
            return await thumbnail_for_project(
                project_dir,
                requested_path,
                width=w,
                height=h,
                fit=fit,
                fmt=format,
                quality=q,
            )
        finally:
            deps.reset_project_context(token)

    @router.get("/api/projects/{project_id}/file/{requested_path:path}")
    async def get_project_scoped_file(project_id: str, requested_path: str) -> Any:
        project_dir = deps.assert_project(project_id)
        return await deps.project_file_response(project_dir, requested_path)

    @router.get("/api/projects/{project_id}/thumbnail/{requested_path:path}")
    async def get_project_scoped_thumbnail(
        project_id: str,
        requested_path: str,
        w: int | None = Query(default=None),
        h: int | None = Query(default=None),
        fit: str = Query(default="inside"),
        format: str = Query(default="webp"),
        q: int | None = Query(default=None),
    ) -> Any:
        project_dir = deps.assert_project(project_id)
        return await thumbnail_for_project(
            project_dir,
            requested_path,
            width=w,
            height=h,
            fit=fit,
            fmt=format,
            quality=q,
        )

    return router
