from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse

# Manifest builders + asset URL resolvers moved to web.demo_manifest_service
# per the B.4 follow-up of docs/CLEANUP_PLAN.md. This module retains the
# four route handlers + registration. Re-export everything gateway_app.py
# and tests pull off the gateway_public namespace.
from web.demo_manifest_service import (
    DEMO_CLIP_VIDEO_PREFIXES,
    DEMO_VIDEO_PREFIXES,
    FALLBACK_COVER_STATUSES,
    FEATURED_DEMO_SELECT,
    IMAGE_SUFFIXES,
    IMAGE_SUFFIX_ORDER,
    REMOTE_ASSET_PROFILE_SEPARATOR,
    VIDEO_SUFFIXES,
    VIDEO_SUFFIX_ORDER,
    GatewayPublicDependencies,
    _build_minimal_demo_manifest,
    _build_public_demo_manifest,
    _featured_walkthrough_config,
    _fetch_featured_demo_setting,
    _hydrate_selected_demo_scaffold,
    _safe_candidate_rel,
    _selected_demo_project_dir,
    _selected_demo_project_identity,
    _target_under_project,
    cover_override_path,
    cover_override_content_type,
    download_cover_override_storage,
    remote_asset_profile_key,
    serialize_public_news_post,
)


# Negative cache for the featured-demo hydration path. When a public request
# finds the configured project's artifacts missing, hydrating them (a full
# Storage re-download with force=True) can take 10s+ and then still fail —
# and without this guard every anonymous landing hit repeated that work,
# serializing 12s stalls onto the single web worker. Remember a recent miss
# so subsequent hits return a fast 404 instead of re-hydrating. Keyed by
# (owner_user_id, project_id); a successful hydrate is never cached because
# the local files are then present and the fast path serves them directly.
_HYDRATE_MISS_TTL_SECONDS = 300.0
# Even the first hydrate attempt is bounded — a stalled Storage download must
# never hold the request (and the shared event loop) open indefinitely.
_HYDRATE_TIMEOUT_SECONDS = 3.0
_hydrate_miss_until: dict[tuple[str, str], float] = {}


def _hydrate_recently_missed(identity: tuple[str, str] | None) -> bool:
    if identity is None:
        return False
    expiry = _hydrate_miss_until.get(identity)
    if expiry is None:
        return False
    if expiry <= time.monotonic():
        _hydrate_miss_until.pop(identity, None)
        return False
    return True


def _remember_hydrate_miss(identity: tuple[str, str] | None) -> None:
    if identity is not None:
        _hydrate_miss_until[identity] = time.monotonic() + _HYDRATE_MISS_TTL_SECONDS


def _demo_manifest_present(project_dir: Path) -> bool:
    return project_dir.exists() and (project_dir / "project_manifest.json").exists()


# Built-manifest cache. `_build_public_demo_manifest` re-signs ~40 Storage
# URLs (frames, cast, cover, clips) on every call — a 5s+ per-request cost
# that contends into multi-second tail latency on the single web worker.
# The response already advertises `Cache-Control: max-age=300`, and the
# signed URLs it embeds are valid ~1h, so caching the built payload in-process
# for 300s is safe and collapses repeat hits from seconds to microseconds.
# Keyed by the featured singleton (there is only ever one).
_MANIFEST_CACHE_TTL_SECONDS = 300.0
_MANIFEST_CACHE_KEY = "featured"
_manifest_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def _cached_featured_manifest() -> dict[str, Any] | None:
    entry = _manifest_cache.get(_MANIFEST_CACHE_KEY)
    if entry is None:
        return None
    expiry, payload = entry
    if expiry <= time.monotonic():
        _manifest_cache.pop(_MANIFEST_CACHE_KEY, None)
        return None
    return payload


def _store_featured_manifest(payload: dict[str, Any]) -> dict[str, Any]:
    _manifest_cache[_MANIFEST_CACHE_KEY] = (
        time.monotonic() + _MANIFEST_CACHE_TTL_SECONDS,
        payload,
    )
    return payload


async def public_featured_demo_project(
    *,
    deps: GatewayPublicDependencies,
) -> dict[str, Any]:
    cached = _cached_featured_manifest()
    if cached is not None:
        return cached

    setting = await _fetch_featured_demo_setting(deps)
    if not setting:
        raise HTTPException(status_code=404, detail="featured_demo_project_not_configured")

    project_dir = _selected_demo_project_dir(setting, deps)
    if project_dir is None:
        return _store_featured_manifest(_build_minimal_demo_manifest(setting))

    identity = _selected_demo_project_identity(setting)
    if not _demo_manifest_present(project_dir):
        # Skip the expensive re-download if this project's artifacts were
        # recently found missing — fail fast instead of stalling every hit.
        if _hydrate_recently_missed(identity):
            raise HTTPException(status_code=404, detail="featured_demo_project_artifacts_missing")
        try:
            await asyncio.wait_for(
                _hydrate_selected_demo_scaffold(setting, project_dir, deps),
                timeout=_HYDRATE_TIMEOUT_SECONDS,
            )
        except (asyncio.TimeoutError, TimeoutError):
            deps.gateway_log(
                logging.WARNING,
                "featured_demo_scaffold_hydrate_timeout",
                timeout_seconds=_HYDRATE_TIMEOUT_SECONDS,
            )
        if not _demo_manifest_present(project_dir):
            _remember_hydrate_miss(identity)
            raise HTTPException(status_code=404, detail="featured_demo_project_artifacts_missing")

    return _store_featured_manifest(
        await _build_public_demo_manifest(setting, project_dir, deps)
    )


# build_admin_demo_media_pool moved to web/featured_demo_service.py in Phase
# B.4 — admin_console.projects now imports from there so the boundary test
# no longer sees a route→route edge.


async def public_featured_demo_file(
    requested_path: str,
    *,
    deps: GatewayPublicDependencies,
) -> FileResponse:
    setting = await _fetch_featured_demo_setting(deps)
    if not setting:
        raise HTTPException(status_code=404, detail="featured_demo_project_not_configured")
    project_dir = _selected_demo_project_dir(setting, deps)
    if project_dir is None:
        raise HTTPException(status_code=404, detail="featured_demo_project_file_unavailable")

    rel = _safe_candidate_rel(requested_path)
    if rel is None:
        raise HTTPException(status_code=400, detail="invalid_demo_file_path")
    target = _target_under_project(project_dir, rel)
    if target is None:
        raise HTTPException(status_code=403, detail="invalid_demo_file_path")
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="demo_file_not_found")

    suffix = target.suffix.lower()
    if suffix not in IMAGE_SUFFIXES:
        is_demo_video = suffix in VIDEO_SUFFIXES and rel.startswith(DEMO_VIDEO_PREFIXES)
        is_silent_video = "silent" in target.name.lower()
        is_project_clip_video = suffix in VIDEO_SUFFIXES and rel.startswith(DEMO_CLIP_VIDEO_PREFIXES)
        if not ((is_demo_video and is_silent_video) or is_project_clip_video):
            raise HTTPException(status_code=403, detail="demo_file_type_not_allowed")
    # Demo assets are immutable for a given (project, file) — the URL changes
    # when the admin swaps the featured project. Without this header every
    # frame/clip was re-downloaded through the gateway on each navigation and
    # scroll (the manifest + cover routes already cache; this one didn't),
    # which is the main reason the public landing media reloaded so slowly.
    return FileResponse(
        target,
        headers={"Cache-Control": "public, max-age=3600, stale-while-revalidate=86400"},
    )


async def public_featured_demo_cover_override(filename: str) -> Response:
    """Serve a single admin-uploaded cover override image.

    Lives outside any project tree (under demo_overrides/) so the admin's
    cover-image choice never modifies the underlying project's assets.
    Filename validation is strict (alphanumeric + dot/dash/underscore only,
    no path separators) and the resolved path is reconfirmed to live under
    the overrides dir before serving.
    """
    target = cover_override_path(filename)
    if target is None:
        raise HTTPException(status_code=400, detail="invalid_cover_override_filename")
    if target.suffix.lower() not in IMAGE_SUFFIXES:
        raise HTTPException(status_code=403, detail="cover_override_type_not_allowed")
    headers = {"Cache-Control": "public, max-age=300, stale-while-revalidate=300"}
    if target.is_file():
        return FileResponse(target, headers=headers)
    stored = await download_cover_override_storage(filename)
    if stored is None:
        raise HTTPException(status_code=404, detail="cover_override_not_found")
    return Response(
        content=stored,
        media_type=cover_override_content_type(filename),
        headers=headers,
    )


async def public_news_more_posts(
    limit: int = 20,
    *,
    deps: GatewayPublicDependencies,
) -> dict[str, Any]:
    try:
        rows = await deps.supabase_rest_select(
            "news_posts",
            {
                "select": (
                    "id,title,slug,eyebrow,summary,blocks,cover_image_url,"
                    "featured,sort_order,published_at,created_at,updated_at"
                ),
                "status": "eq.published",
                "order": "featured.desc,sort_order.asc,published_at.desc,created_at.desc",
                "limit": str(max(1, min(int(limit or 20), 100))),
            },
        )
    except HTTPException as exc:
        deps.gateway_log(
            logging.WARNING,
            "news_posts_unavailable",
            status_code=exc.status_code,
            detail=str(exc.detail)[:200],
        )
        return {"posts": []}
    return {"posts": [serialize_public_news_post(row) for row in rows]}


def register_gateway_public_routes(
    app: FastAPI,
    deps_factory: Callable[[], GatewayPublicDependencies],
) -> None:
    @app.get("/api/news-more/posts")
    async def public_news_more_posts_route(limit: int = 20) -> dict[str, Any]:
        return await public_news_more_posts(limit, deps=deps_factory())

    @app.get("/api/demo/featured")
    async def public_featured_demo_project_route(response: Response) -> dict[str, Any]:
        response.headers["Cache-Control"] = "public, max-age=300, stale-while-revalidate=300"
        return await public_featured_demo_project(deps=deps_factory())

    @app.get("/api/demo/featured/file/{requested_path:path}")
    async def public_featured_demo_file_route(requested_path: str) -> FileResponse:
        return await public_featured_demo_file(requested_path, deps=deps_factory())

    @app.get("/api/demo/featured/override/cover/{filename}")
    async def public_featured_demo_cover_override_route(filename: str) -> Response:
        return await public_featured_demo_cover_override(filename)
