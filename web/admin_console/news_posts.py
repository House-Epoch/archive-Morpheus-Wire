"""Admin Console News & More v2 post routes."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, TypedDict

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse

from web.admin_console.api import router
from web.admin_console.auth import _require_admin_viewer
from web.admin_console.content import _plain_text
from web.admin_console.postgrest import _ensure_team_member, _pgrest_service_get, _pgrest_write


class NewsPostBlock(TypedDict):
    type: str
    content: str
    attrs: dict[str, Any]


@router.get("/{team_id}/news-posts")
async def list_news_posts(
    team_id: str,
    request: Request,
    include_drafts: bool = Query(True),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """List v2 news posts with structured block content."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    params: dict[str, Any] = {
        "select": "id,title,slug,eyebrow,summary,blocks,cover_image_url,status,featured,sort_order,published_at,created_by_email,created_at,updated_at",
        "order": "featured.desc,sort_order.asc,published_at.desc,created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if not include_drafts:
        params["status"] = "eq.published"

    try:
        rows = await _pgrest_service_get("news_posts", params=params)
    except HTTPException:
        rows = []

    posts = []
    for row in rows:
        posts.append({
            "id": row.get("id"),
            "title": row.get("title") or "",
            "slug": row.get("slug") or "",
            "eyebrow": row.get("eyebrow") or "Update",
            "summary": row.get("summary") or "",
            "blocks": row.get("blocks") or [],
            "cover_image_url": row.get("cover_image_url"),
            "status": row.get("status") or "draft",
            "featured": bool(row.get("featured")),
            "sort_order": int(row.get("sort_order") or 100),
            "published_at": row.get("published_at"),
            "created_by_email": row.get("created_by_email"),
            "created_at": row.get("created_at"),
            "updated_at": row.get("updated_at"),
        })

    return JSONResponse({"posts": posts, "limit": limit, "offset": offset})


@router.post("/{team_id}/news-posts")
async def create_news_post(team_id: str, request: Request) -> JSONResponse:
    """Create a v2 news post with structured block content."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="body_must_be_object")

    title = _plain_text(body.get("title"), max_length=180)
    if not title:
        raise HTTPException(status_code=400, detail="title_required")

    slug = _plain_text(body.get("slug") or "", max_length=180)
    if not slug:
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:80]

    status = _plain_text(body.get("status") or "draft", max_length=20).lower()
    if status not in {"draft", "published", "scheduled", "archived"}:
        status = "draft"

    now_iso = datetime.now(timezone.utc).isoformat()
    payload = {
        "title": title,
        "slug": slug,
        "eyebrow": _plain_text(body.get("eyebrow") or "Update", max_length=80) or "Update",
        "summary": _plain_text(body.get("summary"), max_length=800),
        "blocks": body.get("blocks") or [],
        "cover_image_url": _plain_text(body.get("cover_image_url") or "", max_length=2000) or None,
        "status": status,
        "featured": bool(body.get("featured")),
        "sort_order": int(body.get("sort_order") or 100),
        "published_at": now_iso if status == "published" else body.get("published_at"),
        "created_by_user_id": viewer.get("user_id"),
        "created_by_email": viewer.get("email"),
    }

    rows = await _pgrest_write("POST", "news_posts", body=payload, prefer="return=representation")
    if not rows:
        raise HTTPException(status_code=500, detail="news_post_create_failed")
    result = rows[0] if isinstance(rows, list) else rows
    return JSONResponse({"post": result}, status_code=201)


@router.patch("/{team_id}/news-posts/{post_id}")
async def update_news_post(team_id: str, post_id: str, request: Request) -> JSONResponse:
    """Update a v2 news post."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:
        body = {}

    patch: dict[str, Any] = {}
    allowed = {"title", "slug", "eyebrow", "summary", "blocks", "cover_image_url", "status", "featured", "sort_order", "published_at"}
    for field in allowed:
        if field in (body or {}):
            if field in {"title", "slug", "eyebrow", "summary"}:
                patch[field] = _plain_text(body[field], max_length=800 if field == "summary" else 180)
            elif field == "blocks":
                patch[field] = body[field]
            elif field == "cover_image_url":
                patch[field] = _plain_text(body[field] or "", max_length=2000) or None
            elif field == "status":
                status = _plain_text(body[field], max_length=20).lower()
                patch[field] = status if status in {"draft", "published", "scheduled", "archived"} else "draft"
            elif field == "published_at":
                patch[field] = body[field] or None
            else:
                patch[field] = body[field]

    if not patch:
        raise HTTPException(status_code=400, detail="no_fields_to_update")

    if patch.get("status") == "published" and "published_at" not in patch:
        patch["published_at"] = datetime.now(timezone.utc).isoformat()

    rows = await _pgrest_write("PATCH", "news_posts", body=patch, params={"id": f"eq.{post_id}"})
    if not rows:
        raise HTTPException(status_code=404, detail="post_not_found")
    return JSONResponse({"post": rows[0] if isinstance(rows, list) else rows})


@router.delete("/{team_id}/news-posts/{post_id}")
async def delete_news_post(team_id: str, post_id: str, request: Request) -> JSONResponse:
    """Delete a v2 news post."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    rows = await _pgrest_write("DELETE", "news_posts", params={"id": f"eq.{post_id}"})
    return JSONResponse({"ok": True, "deleted": bool(rows)})

