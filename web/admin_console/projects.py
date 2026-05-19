"""Team Console project directory admin routes."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse

from web.admin_console.api import router
from web.admin_console.auth import _require_admin_viewer
from web.admin_console.postgrest import _ensure_team_member, _pgrest_service_get, _pgrest_write


@router.get("/{team_id}/admin/projects")
async def list_admin_projects(
    team_id: str,
    request: Request,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """List projects visible to team members for admin curation."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    rows = await _pgrest_service_get(
        "projects",
        params={
            "select": "id,slug,title,tagline,summary,cover_path,owner_email,project_kind,demo_token,featured_rank,status,created_at,updated_at",
            "order": "featured_rank.asc,created_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        },
    )
    return JSONResponse({"projects": rows, "limit": limit, "offset": offset})


@router.get("/{team_id}/admin/all-projects")
async def list_all_platform_projects(
    team_id: str,
    request: Request,
    limit: int = Query(500, ge=1, le=2000),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """Every pipeline project on the platform."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    rows = await _pgrest_service_get(
        "user_projects",
        params={
            "select": (
                "id,name,description,owner_user_id,owner_email,"
                "status,progress,current_gate,cover_image_url,"
                "created_at,updated_at"
            ),
            "order": "updated_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        },
    )
    return JSONResponse({"projects": rows, "limit": limit, "offset": offset})


@router.patch("/{team_id}/admin/projects/{project_id}")
async def update_admin_project(
    team_id: str,
    project_id: str,
    request: Request,
) -> JSONResponse:
    """Update project metadata."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}

    allowed_fields = {"title", "tagline", "summary", "featured_rank", "status", "project_kind"}
    patch: dict[str, Any] = {}
    for field in allowed_fields:
        if field in (body or {}):
            patch[field] = body[field]

    if not patch:
        raise HTTPException(status_code=400, detail="no_fields_to_update")

    rows = await _pgrest_write(
        "PATCH",
        "projects",
        body=patch,
        params={"id": f"eq.{project_id}"},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="project_not_found")
    result = rows[0] if isinstance(rows, list) else rows
    return JSONResponse({"project": result})

