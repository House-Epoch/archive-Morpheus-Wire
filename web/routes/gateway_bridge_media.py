from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from media.paths import indexed_asset_kind_for_media_kind, relative_media_path_candidates


@dataclass(frozen=True)
class GatewayBridgeMediaDependencies:
    require_authenticated_user: Callable[[Request], Awaitable[dict[str, Any]]]
    resolve_authorized_project_dir: Callable[[str, str], Awaitable[Path]]
    get_assets_persistence: Callable[[Any], Any]
    media_mirror: Any
    current_correlation_id: Callable[[], str | None]
    gateway_log: Callable[..., None]
    # Optional observer credential resolver (share-token → ShareAccess). Media
    # signing is a pure read, so a valid view-only link may use it without a
    # bearer. None disables observer access.
    resolve_share_access: Callable[[Request, str], Awaitable[Any | None]] | None = None


# Per-project asset index cache.
#
# Signing is per media FILE, and the studio asks for every visible asset as
# soon as a workspace opens. Each call previously did its own
# get_asset_by_rel_path round trip, so opening a project with ~1000 assets
# fired hundreds of concurrent single-row queries against
# morpheuswire_project_assets. Measured live on railway-dev 2026-07-24:
# 326 lookups for one project open, which drained the 100-connection Supabase
# pool and turned into 500s on unrelated endpoints (/api/economy/*).
#
# One paged read per project per TTL, shared by every signing request, with
# single-flight so a cold cache cannot stampede either.
_ASSET_INDEX_TTL_SECONDS = 20.0
_asset_index_cache: dict[str, tuple[float, dict[str, dict[str, Any]]]] = {}
_asset_index_locks: dict[str, asyncio.Lock] = {}


def _normalized_rel_path(value: str) -> str:
    return Path(value).as_posix().lstrip("./")


def reset_asset_index_cache() -> None:
    """Drop the cached per-project asset index (tests)."""
    _asset_index_cache.clear()
    _asset_index_locks.clear()


async def _project_asset_index(persistence: Any, project_id: str) -> dict[str, dict[str, Any]]:
    """logical_path -> asset row for `project_id`, cached briefly."""
    cached = _asset_index_cache.get(project_id)
    now = asyncio.get_running_loop().time()
    if cached is not None and now < cached[0]:
        return cached[1]

    lock = _asset_index_locks.setdefault(project_id, asyncio.Lock())
    async with lock:
        cached = _asset_index_cache.get(project_id)
        now = asyncio.get_running_loop().time()
        if cached is not None and now < cached[0]:
            return cached[1]
        rows = await persistence.list_project_assets(project_id)
        index = {
            _normalized_rel_path(str(row.get("logical_path") or "")): row
            for row in rows
            if row.get("logical_path")
        }
        _asset_index_cache[project_id] = (now + _ASSET_INDEX_TTL_SECONDS, index)
        if len(_asset_index_cache) > 50:
            # Bounded: drop the coldest entries rather than grow unbounded.
            for key in sorted(_asset_index_cache, key=lambda k: _asset_index_cache[k][0])[:10]:
                _asset_index_cache.pop(key, None)
                _asset_index_locks.pop(key, None)
        return index


class BridgeMediaSignedUrlBatchItem(BaseModel):
    kind: str
    filename: str
    ttl: int = 3600
    width: int | None = None
    height: int | None = None
    resize: str | None = None
    quality: int | None = None
    format: str | None = None


class BridgeMediaSignedUrlBatchRequest(BaseModel):
    items: list[BridgeMediaSignedUrlBatchItem] = Field(default_factory=list, max_length=80)


async def bridge_media_signed_url(
    project_id: str,
    request: Request,
    *,
    kind: str,
    filename: str,
    ttl: int = 3600,
    width: int | None = None,
    height: int | None = None,
    resize: str | None = None,
    quality: int | None = None,
    format: str | None = None,
    deps: GatewayBridgeMediaDependencies,
) -> dict[str, Any]:
    """Issue a Supabase Storage signed URL for one media object in this project."""
    share_access = (
        await deps.resolve_share_access(request, project_id)
        if deps.resolve_share_access is not None
        else None
    )
    if share_access is not None:
        owner_user_id = str(share_access.owner_user_id)
    else:
        user = await deps.require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
    project_dir = await deps.resolve_authorized_project_dir(owner_user_id, project_id)

    kind_norm = (kind or "").strip().lower()
    if kind_norm not in {"covers", "cast", "locations", "props", "frames", "clips", "exports", "misc"}:
        raise HTTPException(status_code=400, detail=f"Unsupported media kind: {kind}")
    safe_filename = Path(filename).name
    if not safe_filename:
        raise HTTPException(status_code=400, detail="Filename is required.")

    ttl_seconds = max(60, min(int(ttl or 3600), 24 * 3600))
    transform_kwargs: dict[str, Any] = {
        "width": width,
        "height": height,
        "resize": resize,
        "quality": quality,
        "output_format": format,
    }

    # DB-first branch: cast / locations / props / frames / covers / clips / exports
    # are stored in morpheuswire_project_assets + project-assets bucket, not user-media.
    # 'misc' has no indexed project-asset kind and falls through to user-media.
    indexed_asset_kind = indexed_asset_kind_for_media_kind(kind_norm)
    indexed_candidates = relative_media_path_candidates(kind_norm, safe_filename)
    if indexed_asset_kind and indexed_candidates:
        persistence = deps.get_assets_persistence(None)
        if persistence is not None:
            row = None
            try:
                index = await _project_asset_index(persistence, project_id)
            except Exception as exc:
                deps.gateway_log(
                    logging.WARNING,
                    "media_signed_url_db_lookup_failed",
                    project_id=project_id,
                    kind=kind_norm,
                    candidate=",".join(indexed_candidates[:3]),
                    error=str(exc)[:300],
                )
                index = None
            if index is not None:
                for candidate in indexed_candidates:
                    row = index.get(_normalized_rel_path(candidate))
                    if row:
                        break
            if row and row.get("storage_bucket") and row.get("storage_object_path"):
                try:
                    signed = await persistence.create_signed_url(
                        row["storage_bucket"],
                        row["storage_object_path"],
                        expires_in=ttl_seconds,
                        response_content_type=str(row.get("content_type") or "") or None,
                    )
                    return {
                        "url": signed,
                        "signedUrl": signed,
                        "object_key": row["storage_object_path"],
                        "objectKey": row["storage_object_path"],
                        "bucket": row["storage_bucket"],
                        "ttlSeconds": ttl_seconds,
                    }
                except Exception as exc:
                    cid = deps.current_correlation_id()
                    deps.gateway_log(
                        logging.ERROR,
                        "media_signed_url_db_sign_failed",
                        project_id=project_id,
                        kind=kind_norm,
                        filename=safe_filename,
                        logical_path=row.get("logical_path"),
                        error=str(exc)[:500],
                        correlation_id=cid,
                    )
                    raise HTTPException(
                        status_code=502,
                        detail="Media sign failed.",
                        headers={"x-correlation-id": cid},
                    )
            # A DB miss for generated project media is usually an indexing race:
            # the UI can ask for a cover/frame as soon as phase progress moves,
            # while the worker is still uploading or upserting the asset row.
            # Return a pending payload so the client can keep its local fallback
            # without recording a false warning/error in pipeline_events.
            deps.gateway_log(
                logging.INFO,
                "media_signed_url_db_pending",
                project_id=project_id,
                kind=kind_norm,
                filename=safe_filename,
                candidates=indexed_candidates,
            )
            return {
                "url": None,
                "signedUrl": None,
                "object_key": None,
                "objectKey": None,
                "bucket": None,
                "ttlSeconds": ttl_seconds,
                "pending": True,
            }

    object_key = deps.media_mirror.object_path(owner_user_id, project_id, kind_norm, safe_filename)
    local_path = deps.media_mirror.local_media_path(project_dir, kind_norm, safe_filename)
    try:
        result = await deps.media_mirror.create_signed_url(
            object_key,
            ttl_seconds=ttl_seconds,
            **transform_kwargs,
        )
    except deps.media_mirror.MediaMirrorUnavailable:
        raise HTTPException(status_code=503, detail="Media storage is not configured.")
    except httpx.HTTPStatusError as exc:
        status_code = exc.response.status_code if exc.response is not None else None
        if not (
            status_code in {400, 404}
            and local_path is not None
            and local_path.exists()
            and local_path.is_file()
        ):
            if local_path is not None and not local_path.exists():
                deps.gateway_log(
                    logging.WARNING,
                    "media_signed_url_missing",
                    owner_user_id=owner_user_id,
                    project_id=project_id,
                    kind=kind_norm,
                    filename=safe_filename,
                    storage_status=status_code,
                )
                raise HTTPException(status_code=404, detail="Media asset not found.")
            cid = deps.current_correlation_id()
            deps.gateway_log(
                logging.ERROR,
                "media_signed_url_failed",
                owner_user_id=owner_user_id,
                project_id=project_id,
                kind=kind_norm,
                filename=safe_filename,
                storage_status=status_code,
                error=str(exc)[:500],
                correlation_id=cid,
            )
            raise HTTPException(
                status_code=502,
                detail="Storage sign failed.",
                headers={"x-correlation-id": cid},
            )
        try:
            await deps.media_mirror.upload_media_file(
                owner_user_id,
                project_id,
                kind_norm,
                local_path,
                filename=safe_filename,
            )
            result = await deps.media_mirror.create_signed_url(
                object_key,
                ttl_seconds=ttl_seconds,
                **transform_kwargs,
            )
            deps.gateway_log(
                logging.INFO,
                "media_signed_url_backfilled",
                owner_user_id=owner_user_id,
                project_id=project_id,
                kind=kind_norm,
                filename=safe_filename,
            )
        except deps.media_mirror.MediaMirrorUnavailable:
            raise HTTPException(status_code=503, detail="Media storage is not configured.")
        except httpx.HTTPStatusError as retry_exc:
            cid = deps.current_correlation_id()
            deps.gateway_log(
                logging.ERROR,
                "media_signed_url_backfill_failed",
                owner_user_id=owner_user_id,
                project_id=project_id,
                kind=kind_norm,
                filename=safe_filename,
                storage_status=retry_exc.response.status_code if retry_exc.response is not None else None,
                error=str(retry_exc)[:500],
                correlation_id=cid,
            )
            raise HTTPException(
                status_code=502,
                detail="Storage sign failed.",
                headers={"x-correlation-id": cid},
            )
        except Exception as backfill_exc:
            cid = deps.current_correlation_id()
            deps.gateway_log(
                logging.ERROR,
                "media_signed_url_backfill_failed",
                owner_user_id=owner_user_id,
                project_id=project_id,
                kind=kind_norm,
                filename=safe_filename,
                error_type=type(backfill_exc).__name__,
                error=str(backfill_exc)[:500],
                correlation_id=cid,
            )
            raise HTTPException(
                status_code=502,
                detail="Storage backfill failed.",
                headers={"x-correlation-id": cid},
            )
    return result


async def bridge_media_signed_url_batch(
    project_id: str,
    request: Request,
    payload: BridgeMediaSignedUrlBatchRequest,
    *,
    deps: GatewayBridgeMediaDependencies,
) -> dict[str, Any]:
    """Issue signed URLs for multiple media objects in one browser request."""
    items = payload.items[:80]
    if not items:
        return {"items": []}

    share_access = (
        await deps.resolve_share_access(request, project_id)
        if deps.resolve_share_access is not None
        else None
    )
    if share_access is not None:
        user = {"id": str(share_access.owner_user_id)}
    else:
        user = await deps.require_authenticated_user(request)
    resolved_project_dir = await deps.resolve_authorized_project_dir(str(user.get("id") or ""), project_id)

    async def _one(index: int, item: BridgeMediaSignedUrlBatchItem) -> dict[str, Any]:
        item_deps = GatewayBridgeMediaDependencies(
            require_authenticated_user=lambda _request: _return_user(user),
            resolve_authorized_project_dir=lambda _owner_user_id, _project_id: _return_path(resolved_project_dir),
            get_assets_persistence=deps.get_assets_persistence,
            media_mirror=deps.media_mirror,
            current_correlation_id=deps.current_correlation_id,
            gateway_log=deps.gateway_log,
        )
        try:
            result = await bridge_media_signed_url(
                project_id,
                request,
                kind=item.kind,
                filename=item.filename,
                ttl=item.ttl,
                width=item.width,
                height=item.height,
                resize=item.resize,
                quality=item.quality,
                format=item.format,
                deps=item_deps,
            )
            return {"index": index, "ok": True, **result}
        except HTTPException as exc:
            return {
                "index": index,
                "ok": False,
                "status": exc.status_code,
                "detail": exc.detail,
            }

    results = await asyncio.gather(*(_one(index, item) for index, item in enumerate(items)))
    # #region agent log
    try:
        import json as _dbg_json
        from pathlib import Path as _DbgPath
        _pending = sum(1 for row in results if isinstance(row, dict) and row.get("pending"))
        _ok = sum(1 for row in results if isinstance(row, dict) and row.get("ok") and row.get("url"))
        _fail = sum(1 for row in results if isinstance(row, dict) and not row.get("ok"))
        _DbgPath(__file__).resolve().parents[2].joinpath("debug-8af2c3.log").open("a", encoding="utf-8").write(_dbg_json.dumps({"sessionId":"8af2c3","hypothesisId":"H5","location":"web/routes/gateway_bridge_media.py:batch","message":"signed url batch result","data":{"project_id":project_id,"requested":len(items),"ok":_ok,"pending":_pending,"fail":_fail},"timestamp":int(__import__("time").time()*1000),"runId":"pre-fix"})+"\n")
    except Exception:
        pass
    # #endregion
    return {"items": results}


async def _return_user(user: dict[str, Any]) -> dict[str, Any]:
    return user


async def _return_path(path: Path) -> Path:
    return path


def register_gateway_bridge_media_routes(
    app: FastAPI,
    deps_factory: Callable[[], GatewayBridgeMediaDependencies],
) -> None:
    @app.get("/bridge/projects/{project_id}/media/signed-url")
    async def bridge_media_signed_url_route(
        project_id: str,
        request: Request,
        kind: str,
        filename: str,
        ttl: int = 3600,
        width: int | None = None,
        height: int | None = None,
        resize: str | None = None,
        quality: int | None = None,
        format: str | None = None,
    ) -> dict[str, Any]:
        return await bridge_media_signed_url(
            project_id,
            request,
            kind=kind,
            filename=filename,
            ttl=ttl,
            width=width,
            height=height,
            resize=resize,
            quality=quality,
            format=format,
            deps=deps_factory(),
        )

    @app.post("/bridge/projects/{project_id}/media/signed-urls")
    async def bridge_media_signed_url_batch_route(
        project_id: str,
        request: Request,
        payload: BridgeMediaSignedUrlBatchRequest,
    ) -> dict[str, Any]:
        return await bridge_media_signed_url_batch(
            project_id,
            request,
            payload,
            deps=deps_factory(),
        )
