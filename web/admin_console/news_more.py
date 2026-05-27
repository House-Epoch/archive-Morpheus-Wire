"""Admin Console legacy News & More publishing routes."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse

from web.admin_console.api import router
from web.admin_console.auth import _require_admin_viewer
from web.admin_console.content import _news_more_payload_from_body, _serialize_news_more_post
from web.admin_console.postgrest import _ensure_team_member, _pgrest_service_get, _pgrest_write


@router.get("/{team_id}/news-more-posts")
async def list_news_more_posts(
    team_id: str,
    request: Request,
    include_drafts: bool = Query(True),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """List News & More posts for the Admin Console composer."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    params: dict[str, Any] = {
        "select": (
            "id,title,eyebrow,summary,body_html,code_block,code_language,status,"
            "featured,sort_order,published_at,created_by_email,created_at,updated_at"
        ),
        "order": "featured.desc,sort_order.asc,published_at.desc,created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if not include_drafts:
        params["status"] = "eq.published"

    rows = await _pgrest_service_get("news_more_posts", params=params)
    posts = [_serialize_news_more_post(row) for row in (rows if isinstance(rows, list) else [])]
    return JSONResponse({"posts": posts, "limit": limit, "offset": offset})


@router.post("/{team_id}/news-more-posts")
async def create_news_more_post(team_id: str, request: Request) -> JSONResponse:
    """Publish a News & More post with optional rich embedded HTML/CSS."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="body_must_be_object")

    payload = _news_more_payload_from_body(body, viewer)
    rows = await _pgrest_write(
        "POST",
        "news_more_posts",
        body=payload,
        prefer="return=representation",
    )
    if not rows:
        raise HTTPException(status_code=500, detail="news_post_create_returned_no_rows")
    result = rows[0] if isinstance(rows, list) else rows
    return JSONResponse({"post": _serialize_news_more_post(result)}, status_code=201)

