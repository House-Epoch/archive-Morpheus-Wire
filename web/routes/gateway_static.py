from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response


@dataclass(frozen=True)
class GatewayStaticDependencies:
    frontend_dist: Path


# The SPA shell must always revalidate so a Railway rolling deploy's new
# bundle hashes are picked up on the next load. It already carries an etag,
# so `no-cache` costs a tiny conditional round-trip (304), not a full
# refetch.
_INDEX_CACHE_CONTROL = "no-cache"
# Vite emits content-hashed files under /assets/ (index-<hash>.js,
# vendor-<hash>.js, ...). The hash changes whenever the content changes, so
# a given URL's bytes never change — cache them for a year and skip the
# revalidation round-trip entirely. This is the single biggest win for
# back-and-forth navigation: without it the browser reconditionally fetched
# every chunk against a variable-latency backend on each reload.
_ASSET_CACHE_CONTROL = "public, max-age=31536000, immutable"
# Hashless static files (favicons, PWA icons, manifest, bundled demo media).
# Safe to cache briefly with revalidation.
_STATIC_CACHE_CONTROL = "public, max-age=3600, stale-while-revalidate=86400"


def _cache_control_for(url_path: str) -> str:
    if url_path == "index.html":
        return _INDEX_CACHE_CONTROL
    # Vite's hashed build output. `startswith` (not a substring match) so a
    # user route like "/assets-overview" can't accidentally get immutable
    # caching.
    if url_path.startswith("assets/"):
        return _ASSET_CACHE_CONTROL
    return _STATIC_CACHE_CONTROL


# API / infrastructure prefixes must never fall through to the SPA shell.
# Returning index.html for unknown /api/* paths makes stale clients and
# probes silently JSON-parse the HTML body (200) instead of a clear 404.
_API_PREFIXES = (
    "api/",
    "bridge/",
    "runtime/",
    "auth/",
    "internal/",
    "ws/",
    "admin/",
    "health",
    "healthz",
    "ready",
    "metrics",
)

# Client-side routes that live under an API prefix. Supabase email links
# (confirmation, recovery, invite) land on /auth/action and /auth/confirm —
# see apps/morpheus-studio/src/lib/authRoutes.ts and supabase/config.toml's
# additional_redirect_urls. These must render the SPA shell, not the
# /auth/* JSON 404, or every emailed auth link dead-ends on raw JSON.
_SPA_CLIENT_ROUTES = frozenset(
    {
        "auth/action",
        "auth/confirm",
    }
)


def _is_api_or_infra_path(full_path: str) -> bool:
    normalized = str(full_path or "").lstrip("/")
    if not normalized:
        return False
    lower = normalized.lower()
    if lower.rstrip("/") in _SPA_CLIENT_ROUTES:
        return False
    for prefix in _API_PREFIXES:
        if lower == prefix.rstrip("/") or lower.startswith(prefix):
            return True
    return False


async def frontend(
    full_path: str,
    *,
    deps: GatewayStaticDependencies,
) -> Response:
    if _is_api_or_infra_path(full_path):
        return JSONResponse(
            status_code=404,
            content={"detail": "Route not found", "path": f"/{str(full_path or '').lstrip('/')}"},
        )

    if not deps.frontend_dist.exists():
        return JSONResponse(
            status_code=503,
            content={"detail": "Frontend build not found. Build apps/morpheus-studio before starting the gateway."},
        )

    frontend_root = deps.frontend_dist.resolve()
    relative_path = full_path or "index.html"
    target = (frontend_root / relative_path).resolve()
    try:
        target.relative_to(frontend_root)
    except ValueError:
        target_is_safe = False
    else:
        target_is_safe = True
    if target_is_safe and target.exists() and target.is_file():
        return FileResponse(
            target,
            headers={"Cache-Control": _cache_control_for(relative_path)},
        )

    # SPA fallback: any unknown *page* path renders the client shell, which then
    # client-routes. This is index.html, so it must revalidate.
    index_path = deps.frontend_dist / "index.html"
    if index_path.exists():
        return FileResponse(
            index_path,
            headers={"Cache-Control": _INDEX_CACHE_CONTROL},
        )

    raise HTTPException(status_code=404, detail="Frontend entrypoint not found.")


def register_gateway_static_routes(
    app: FastAPI,
    deps_factory: Callable[[], GatewayStaticDependencies],
) -> None:
    @app.get("/{full_path:path}")
    async def frontend_route(full_path: str) -> Response:
        return await frontend(full_path, deps=deps_factory())
