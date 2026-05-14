from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from fastapi import FastAPI, HTTPException


@dataclass(frozen=True)
class GatewayPublicDependencies:
    supabase_rest_select: Callable[..., Awaitable[list[dict[str, Any]]]]
    gateway_log: Callable[..., None]


def serialize_public_news_more_post(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row.get("id"),
        "title": row.get("title") or "",
        "eyebrow": row.get("eyebrow") or "Update",
        "summary": row.get("summary") or "",
        "body_html": row.get("body_html") or "",
        "code_block": row.get("code_block") or "",
        "code_language": row.get("code_language") or "html",
        "featured": bool(row.get("featured")),
        "sort_order": int(row.get("sort_order") or 100),
        "published_at": row.get("published_at"),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }


async def public_news_more_posts(
    limit: int = 20,
    *,
    deps: GatewayPublicDependencies,
) -> dict[str, Any]:
    try:
        rows = await deps.supabase_rest_select(
            "news_more_posts",
            {
                "select": (
                    "id,title,eyebrow,summary,body_html,code_block,code_language,"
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
            "news_more_posts_unavailable",
            status_code=exc.status_code,
            detail=str(exc.detail)[:200],
        )
        return {"posts": []}
    return {"posts": [serialize_public_news_more_post(row) for row in rows]}


def register_gateway_public_routes(
    app: FastAPI,
    deps_factory: Callable[[], GatewayPublicDependencies],
) -> None:
    @app.get("/api/news-more/posts")
    async def public_news_more_posts_route(limit: int = 20) -> dict[str, Any]:
        return await public_news_more_posts(limit, deps=deps_factory())
