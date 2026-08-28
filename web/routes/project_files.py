from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import RedirectResponse

from web.sidecar_project_files import (
    THUMBNAIL_FORMAT_MAP,
    THUMBNAIL_SUPPORTED_SUFFIXES,
    sanitize_thumbnail_dimension,
)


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
        normalized = Path(requested_path).as_posix().lstrip("./")
        local_target = (project_dir / normalized).resolve()
        if not str(local_target).startswith(str(project_dir.resolve())):
            raise HTTPException(status_code=403, detail="Requested path escapes project root")
        target = local_target
        persistence = deps.get_assets_persistence(deps.get_http_client())
        get_asset = getattr(persistence, "get_asset_by_rel_path", None)
        if get_asset is not None and Path(normalized).suffix.lower() in THUMBNAIL_SUPPORTED_SUFFIXES:
            asset_row = await get_asset(project_dir.name, normalized)
            if asset_row is not None:
                bucket = str(asset_row.get("storage_bucket") or "").strip()
                object_path = str(asset_row.get("storage_object_path") or "").strip()
                normalized_fit = str(fit or "cover").strip().lower()
                normalized_fmt = str(fmt or "webp").strip().lower()
                if normalized_fit not in {"cover", "contain", "inside"}:
                    raise HTTPException(status_code=400, detail="Unsupported thumbnail fit mode")
                if normalized_fmt not in THUMBNAIL_FORMAT_MAP:
                    raise HTTPException(status_code=400, detail="Unsupported thumbnail format")
                if bucket and object_path:
                    signed_url = await persistence.create_signed_url(
                        bucket,
                        object_path,
                        width=sanitize_thumbnail_dimension(width, 640),
                        height=sanitize_thumbnail_dimension(height, 360),
                        resize="contain" if normalized_fit == "inside" else normalized_fit,
                        quality=84 if quality is None else max(50, min(95, int(quality))),
                        output_format=normalized_fmt,
                    )
                    return RedirectResponse(
                        signed_url,
                        status_code=307,
                        headers={"Cache-Control": "private, max-age=300"},
                    )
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
        return deps.thumbnail_response(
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
        fit: str = Query(default="cover"),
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
        fit: str = Query(default="cover"),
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
