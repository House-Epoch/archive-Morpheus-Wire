"""Observer share links for workspace projects.

Two route families live here:

* Owner management (authenticated, ``/bridge/projects/{id}/share-links``):
  mint a view-only link (the visible token is returned exactly once; only its
  SHA-256 hash is stored), list existing links, and revoke one.

* Public resolution (unauthenticated, ``/share/projects/{token}``): the token
  in the URL is the capability — no bearer required — so a recipient can open
  the shared project without an account. ``GET`` returns lightweight project
  metadata; ``POST .../select`` rehydrates the project and spawns its runtime,
  mirroring the owner select flow. Revoked or expired links return 410. A
  lightweight per-IP rate limit guards against token scanning (same posture as
  ``web.routes.gateway_diagnostics``).

Read-only enforcement for the runtime itself lives in ``web.proxy`` /
``web.ws``, which accept a validated share token as an observer credential for
GET/HEAD/OPTIONS requests only.
"""

from __future__ import annotations

import logging
import os
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable

from fastapi import FastAPI, HTTPException, Request, WebSocket
from pydantic import BaseModel, Field

from web.admin_console.content import _request_origin
from web.project_share_links import (
    SHARE_LINK_SELECT_COLUMNS,
    SHARE_LINKS_TABLE,
    ShareAccess,
    hash_share_token,
    new_share_token,
    share_link_is_expired,
    share_link_public_payload,
    share_token_from_request,
)


@dataclass(frozen=True)
class GatewayShareLinkDependencies:
    require_authenticated_user: Callable[[Request], Awaitable[dict[str, Any]]]
    resolve_authorized_project_dir: Callable[[str, str], Awaitable[Path]]
    fetch_user_project_row: Callable[[str, str], Awaitable[dict[str, Any] | None]]
    project_summary_from_row: Callable[[dict[str, Any]], dict[str, Any]]
    ensure_project_workspace_ready: Callable[[str, Path, str], Awaitable[None]]
    supabase_rest_select: Callable[..., Awaitable[list[dict[str, Any]]]]
    supabase_rest_write: Callable[..., Awaitable[list[dict[str, Any]]]]
    now_utc: Callable[[], datetime]
    gateway_log: Callable[..., None]


# Owners can hold at most this many active links per project. Keeps the
# management list bounded without limiting real use (each link is
# independently revocable).
MAX_ACTIVE_LINKS_PER_PROJECT = 10


def _share_rpm() -> int:
    try:
        return max(1, int(os.getenv("MORPHEUSWIRE_SHARE_RPM", "60") or 60))
    except (TypeError, ValueError):
        return 60


# Per-IP sliding-window request log for the public routes. In-process and
# per-replica — sufficient for token-scan abuse prevention.
_RATE_WINDOW_SECONDS = 60.0
_rate_log: dict[str, deque[float]] = defaultdict(deque)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _enforce_rate_limit(request: Request) -> None:
    ip = _client_ip(request)
    now = time.monotonic()
    bucket = _rate_log[ip]
    cutoff = now - _RATE_WINDOW_SECONDS
    while bucket and bucket[0] < cutoff:
        bucket.popleft()
    if len(bucket) >= _share_rpm():
        raise HTTPException(
            status_code=429,
            detail="rate_limited",
            headers={"Retry-After": str(int(_RATE_WINDOW_SECONDS))},
        )
    bucket.append(now)


async def _fetch_share_link_by_token(
    token: str,
    *,
    deps: GatewayShareLinkDependencies,
    cache_ttl: float = 0,
) -> dict[str, Any] | None:
    rows = await deps.supabase_rest_select(
        SHARE_LINKS_TABLE,
        {
            "select": SHARE_LINK_SELECT_COLUMNS,
            "token_hash": f"eq.{hash_share_token(token)}",
            "limit": "1",
        },
        cache_ttl=cache_ttl,
    )
    return rows[0] if rows else None


def _validated_share_row(row: dict[str, Any] | None, *, deps: GatewayShareLinkDependencies) -> dict[str, Any]:
    if row is None:
        raise HTTPException(status_code=404, detail="share_link_not_found")
    if str(row.get("status") or "") == "revoked":
        raise HTTPException(status_code=410, detail="share_link_revoked")
    if share_link_is_expired(row, now=deps.now_utc()):
        raise HTTPException(status_code=410, detail="share_link_expired")
    return row


async def resolve_share_access(
    request: Request | WebSocket,
    project_id: str,
    *,
    deps: GatewayShareLinkDependencies,
) -> ShareAccess | None:
    """Resolve an observer credential from a share token on the request.

    Returns None when no token is present (caller falls back to bearer auth).
    Raises 401/410 when a token is present but unknown, revoked, or expired,
    and 404 when it targets a different project — a stale or wrong token must
    not silently degrade to the bearer path with a confusing error.
    """
    token = share_token_from_request(request)
    if not token:
        return None
    # Short cache so the polling workspace GETs (5s cadence) and media bursts
    # don't hammer Postgrest; revocations through this replica invalidate the
    # table cache immediately via supabase_rest_write.
    row = await _fetch_share_link_by_token(token, deps=deps, cache_ttl=15)
    if row is None:
        raise HTTPException(status_code=401, detail="share_link_invalid")
    row = _validated_share_row(row, deps=deps)
    if str(row.get("project_id") or "") != project_id:
        raise HTTPException(status_code=404, detail="Project not found.")
    return ShareAccess(
        link_id=str(row.get("id") or ""),
        project_id=str(row.get("project_id") or ""),
        owner_user_id=str(row.get("owner_user_id") or ""),
    )


class ShareLinkCreateRequest(BaseModel):
    # Optional lifetime; omitted/0 means the link lives until revoked.
    expires_in_days: int | None = Field(default=None, ge=1, le=365)


def _observer_project_payload(summary: dict[str, Any]) -> dict[str, Any]:
    """Project metadata safe to hand an anonymous observer.

    Cover URLs are dropped: they resolve through owner-authenticated bridge
    routes the observer cannot call, and the workspace renders without them.
    """
    return {
        "id": summary.get("id"),
        "name": summary.get("name"),
        "description": summary.get("description") or "",
        "status": summary.get("status"),
        "progress": summary.get("progress"),
        "createdAt": summary.get("createdAt"),
        "updatedAt": summary.get("updatedAt"),
        "creativityLevel": summary.get("creativityLevel"),
        "projectScope": summary.get("projectScope") or "film",
        "projectScopes": summary.get("projectScopes") or [summary.get("projectScope") or "film"],
        "beatBudget": summary.get("beatBudget") or "auto",
        "generationMode": summary.get("generationMode"),
        "coverSummary": summary.get("coverSummary"),
    }


async def create_project_share_link(
    project_id: str,
    payload: ShareLinkCreateRequest,
    request: Request,
    *,
    deps: GatewayShareLinkDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    await deps.resolve_authorized_project_dir(owner_user_id, project_id)

    existing = await deps.supabase_rest_select(
        SHARE_LINKS_TABLE,
        {
            "select": "id,status,expires_at",
            "project_id": f"eq.{project_id}",
            "status": "eq.active",
        },
    )
    now = deps.now_utc()
    active = [row for row in existing if not share_link_is_expired(row, now=now)]
    if len(active) >= MAX_ACTIVE_LINKS_PER_PROJECT:
        raise HTTPException(
            status_code=409,
            detail=(
                f"This project already has {MAX_ACTIVE_LINKS_PER_PROJECT} active view links. "
                "Revoke one before creating another."
            ),
        )

    token = new_share_token()
    expires_at = (
        (now + timedelta(days=payload.expires_in_days)).isoformat()
        if payload.expires_in_days
        else None
    )
    rows = await deps.supabase_rest_write(
        "POST",
        SHARE_LINKS_TABLE,
        body={
            "project_id": project_id,
            "owner_user_id": owner_user_id,
            "token_hash": hash_share_token(token),
            "status": "active",
            "expires_at": expires_at,
        },
    )
    row = rows[0] if rows else {}
    deps.gateway_log(
        logging.INFO,
        "project_share_link_created",
        project_id=project_id,
        owner_user_id=owner_user_id,
        link_id=row.get("id"),
        expires_at=expires_at,
    )
    return {
        **share_link_public_payload(row),
        # The only moment the visible token/URL exists — it is never stored.
        "token": token,
        "url": f"{_request_origin(request)}/?share={token}",
    }


async def list_project_share_links(
    project_id: str,
    request: Request,
    *,
    deps: GatewayShareLinkDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    await deps.resolve_authorized_project_dir(owner_user_id, project_id)

    rows = await deps.supabase_rest_select(
        SHARE_LINKS_TABLE,
        {
            "select": SHARE_LINK_SELECT_COLUMNS,
            "project_id": f"eq.{project_id}",
            "order": "created_at.desc",
        },
    )
    now = deps.now_utc()
    items = []
    for row in rows:
        payload = share_link_public_payload(row)
        if payload["status"] == "active" and share_link_is_expired(row, now=now):
            payload["status"] = "expired"
        items.append(payload)
    return {"items": items}


async def revoke_project_share_link(
    project_id: str,
    link_id: str,
    request: Request,
    *,
    deps: GatewayShareLinkDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    await deps.resolve_authorized_project_dir(owner_user_id, project_id)

    rows = await deps.supabase_rest_write(
        "PATCH",
        SHARE_LINKS_TABLE,
        params={
            "id": f"eq.{link_id}",
            "project_id": f"eq.{project_id}",
            "owner_user_id": f"eq.{owner_user_id}",
        },
        body={
            "status": "revoked",
            "revoked_at": deps.now_utc().isoformat(),
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="share_link_not_found")
    deps.gateway_log(
        logging.INFO,
        "project_share_link_revoked",
        project_id=project_id,
        owner_user_id=owner_user_id,
        link_id=link_id,
    )
    return share_link_public_payload(rows[0])


async def fetch_shared_project(
    token: str,
    request: Request,
    *,
    deps: GatewayShareLinkDependencies,
) -> dict[str, Any]:
    _enforce_rate_limit(request)
    row = _validated_share_row(await _fetch_share_link_by_token(token, deps=deps), deps=deps)
    project_row = await deps.fetch_user_project_row(
        str(row.get("owner_user_id") or ""),
        str(row.get("project_id") or ""),
    )
    if project_row is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return {
        "projectId": row.get("project_id"),
        "project": _observer_project_payload(deps.project_summary_from_row(project_row)),
    }


async def select_shared_project(
    token: str,
    request: Request,
    *,
    deps: GatewayShareLinkDependencies,
) -> dict[str, Any]:
    """Observer counterpart of bridge_select_project: rehydrate artifacts and
    spawn the runtime for the shared project, keyed by token instead of owner
    bearer. Never touches last_opened bookkeeping — observers aren't opens."""
    _enforce_rate_limit(request)
    row = _validated_share_row(await _fetch_share_link_by_token(token, deps=deps), deps=deps)
    owner_user_id = str(row.get("owner_user_id") or "")
    project_id = str(row.get("project_id") or "")

    project_row = await deps.fetch_user_project_row(owner_user_id, project_id)
    if project_row is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    project_dir = await deps.resolve_authorized_project_dir(owner_user_id, project_id)
    await deps.ensure_project_workspace_ready(project_id, project_dir, owner_user_id)

    # Only count a view once the link has passed status/expiry checks and the
    # project actually resolved.
    try:
        await deps.supabase_rest_write(
            "PATCH",
            SHARE_LINKS_TABLE,
            params={"id": f"eq.{row.get('id')}"},
            body={
                "view_count": int(row.get("view_count") or 0) + 1,
                "last_viewed_at": deps.now_utc().isoformat(),
            },
            prefer="return=minimal",
        )
    except HTTPException:
        deps.gateway_log(
            logging.WARNING,
            "share_link_view_count_bump_failed",
            link_id=row.get("id"),
            project_id=project_id,
        )

    deps.gateway_log(
        logging.INFO,
        "project_share_link_opened",
        project_id=project_id,
        link_id=row.get("id"),
    )
    return {
        "projectId": project_id,
        "apiBaseUrl": f"/runtime/{project_id}",
        "project": _observer_project_payload(deps.project_summary_from_row(project_row)),
    }


def register_gateway_share_link_routes(
    app: FastAPI,
    dependencies_factory: Callable[[], GatewayShareLinkDependencies],
) -> None:
    @app.post("/bridge/projects/{project_id}/share-links")
    async def create_project_share_link_route(
        project_id: str,
        request: Request,
        payload: ShareLinkCreateRequest = ShareLinkCreateRequest(),
    ) -> dict[str, Any]:
        return await create_project_share_link(
            project_id, payload, request, deps=dependencies_factory(),
        )

    @app.get("/bridge/projects/{project_id}/share-links")
    async def list_project_share_links_route(
        project_id: str,
        request: Request,
    ) -> dict[str, Any]:
        return await list_project_share_links(project_id, request, deps=dependencies_factory())

    @app.delete("/bridge/projects/{project_id}/share-links/{link_id}")
    async def revoke_project_share_link_route(
        project_id: str,
        link_id: str,
        request: Request,
    ) -> dict[str, Any]:
        return await revoke_project_share_link(
            project_id, link_id, request, deps=dependencies_factory(),
        )

    @app.get("/share/projects/{token}")
    async def fetch_shared_project_route(token: str, request: Request) -> dict[str, Any]:
        return await fetch_shared_project(token, request, deps=dependencies_factory())

    @app.post("/share/projects/{token}/select")
    async def select_shared_project_route(token: str, request: Request) -> dict[str, Any]:
        return await select_shared_project(token, request, deps=dependencies_factory())
