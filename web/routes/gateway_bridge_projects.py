from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable

from fastapi import FastAPI, HTTPException, Request


@dataclass(frozen=True)
class GatewayBridgeProjectDependencies:
    require_authenticated_user: Callable[[Request], Awaitable[dict[str, Any]]]
    resolve_authorized_project_dir: Callable[[str, str], Awaitable[Path]]
    fetch_user_projects_rows: Callable[[str], Awaitable[list[dict[str, Any]]]]
    user_project_dir: Callable[[str, str], Path]
    hydrate_project_assets_for_replica: Callable[..., Awaitable[None]]
    build_project_summary_scoped: Callable[..., dict[str, Any]]
    touch_user_project_row: Callable[..., Awaitable[None]]
    current_gate_for_status: Callable[[str], str | None]
    get_projects_persistence: Callable[[Any], Any]
    http_client: Any
    gateway_log: Callable[..., None]


def summary_from_row(
    row: dict[str, Any],
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """Synthesize a project summary when on-disk artifacts are unavailable."""
    summary = row.get("manifest_summary") or {}
    project_id = str(row.get("id") or "")
    cover_image_url = row.get("cover_image_url")
    if not cover_image_url and project_id:
        cover_image_url = f"/bridge/projects/{project_id}/cover?v=remote"
    manifest_summary = summary if isinstance(summary, dict) else {}
    return {
        "id": project_id or row.get("id"),
        "name": row.get("name") or row.get("id"),
        "description": (
            manifest_summary.get("description")
            or manifest_summary.get("worldDescription")
            or row.get("description")
            or ""
        ),
        "status": row.get("status") or "onboarding",
        "createdAt": row.get("created_at"),
        "updatedAt": row.get("updated_at"),
        "creativityLevel": (row.get("concept") or {}).get("creativeFreedom") or "balanced",
        "generationMode": "assisted",
        "progress": int(row.get("progress") or 0),
        "currentGate": row.get("current_gate") or deps.current_gate_for_status(str(row.get("status") or "")),
        "coverImageUrl": cover_image_url,
        "coverSummary": manifest_summary.get("coverSummary"),
    }


async def bridge_list_projects(
    request: Request,
    *,
    limit: int = 20,
    offset: int = 0,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """List only the authenticated user's projects, paginated."""
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    limit = max(1, min(int(limit), 100))
    offset = max(0, int(offset))

    try:
        all_rows = await deps.fetch_user_projects_rows(owner_user_id)
    except HTTPException as exc:
        deps.gateway_log(
            logging.WARNING,
            "bridge_list_projects_cloud_lookup_failed",
            owner_user_id=owner_user_id,
            status_code=exc.status_code,
            error=str(exc.detail),
        )
        raise

    total = len(all_rows)
    page_rows = all_rows[offset : offset + limit]

    hydrate_targets = [
        (str(row.get("id") or ""), deps.user_project_dir(owner_user_id, str(row.get("id") or "")))
        for row in page_rows
        if row.get("id")
    ]
    if hydrate_targets:
        await asyncio.gather(
            *(
                deps.hydrate_project_assets_for_replica(
                    project_id,
                    owner_user_id,
                    project_dir,
                    force=False,
                )
                for project_id, project_dir in hydrate_targets
            ),
            return_exceptions=True,
        )

    summaries: list[dict[str, Any]] = []
    for row in page_rows:
        project_id = str(row.get("id") or "")
        if not project_id:
            continue
        project_dir = deps.user_project_dir(owner_user_id, project_id)
        if project_dir.exists() and project_dir.is_dir():
            try:
                summary = deps.build_project_summary_scoped(
                    owner_user_id,
                    project_id,
                    user_project_row=row,
                )
            except HTTPException:
                summary = summary_from_row(row, deps=deps)
        else:
            summary = summary_from_row(row, deps=deps)
        summaries.append(summary)
        if project_dir.exists() and project_dir.is_dir():
            try:
                await deps.touch_user_project_row(
                    owner_user_id,
                    project_id,
                    description=str(summary.get("description") or ""),
                    status=str(summary.get("status") or "onboarding"),
                    progress=int(summary.get("progress") or 0),
                    current_gate=summary.get("currentGate"),
                    manifest_summary={
                        **((row.get("manifest_summary") or {}) if isinstance(row.get("manifest_summary"), dict) else {}),
                        "description": str(summary.get("description") or ""),
                        "coverSummary": summary.get("coverSummary"),
                    },
                )
            except Exception as exc:
                deps.gateway_log(
                    logging.WARNING,
                    "user_project_checkpoint_summary_patch_failed",
                    project_id=project_id,
                    error=str(exc)[:300],
                )

    next_offset = offset + limit if offset + limit < total else None
    return {
        "items": summaries,
        "total": total,
        "limit": limit,
        "offset": offset,
        "nextOffset": next_offset,
    }


async def bridge_update_project(
    project_id: str,
    request: Request,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """Patch display fields on a project the caller owns."""
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    await deps.resolve_authorized_project_dir(owner_user_id, project_id)

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Body must be JSON")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Body must be a JSON object")

    allowed = {"name"}
    patch = {key: value for key, value in body.items() if key in allowed and isinstance(value, str) and value.strip()}
    if not patch:
        raise HTTPException(status_code=400, detail=f"No allowed fields in payload (allowed: {sorted(allowed)})")

    persistence = deps.get_projects_persistence(deps.http_client)
    if persistence is None:
        raise HTTPException(status_code=503, detail="Supabase persistence not configured")

    try:
        await persistence.update_project_listing_fields(project_id, patch)
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "bridge_project_update_failed",
            project_id=project_id,
            owner_user_id=owner_user_id,
            error=str(exc)[:200],
        )
        raise HTTPException(status_code=502, detail=f"Persistence update failed: {exc}")

    deps.gateway_log(
        logging.INFO,
        "bridge_project_updated",
        project_id=project_id,
        owner_user_id=owner_user_id,
        patched=list(patch.keys()),
    )
    return {"updated": project_id, "patch": patch}


def register_gateway_bridge_project_routes(
    app: FastAPI,
    deps_factory: Callable[[], GatewayBridgeProjectDependencies],
) -> None:
    @app.get("/bridge/projects")
    async def bridge_list_projects_route(
        request: Request,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        return await bridge_list_projects(
            request,
            limit=limit,
            offset=offset,
            deps=deps_factory(),
        )

    @app.patch("/bridge/projects/{project_id}")
    async def bridge_update_project_route(project_id: str, request: Request) -> dict[str, Any]:
        return await bridge_update_project(project_id, request, deps=deps_factory())
