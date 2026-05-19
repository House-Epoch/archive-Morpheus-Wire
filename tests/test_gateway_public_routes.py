from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from web.routes.gateway_public import GatewayPublicDependencies, register_gateway_public_routes


def _client_for(
    *,
    rows: list[dict[str, Any]] | None = None,
    fail_status: int | None = None,
    calls: dict[str, Any] | None = None,
) -> TestClient:
    app = FastAPI()
    calls = calls if calls is not None else {"selects": [], "logs": []}

    async def supabase_rest_select(table: str, params: dict[str, str]) -> list[dict[str, Any]]:
        calls["selects"].append((table, params))
        if fail_status is not None:
            raise HTTPException(status_code=fail_status, detail="not migrated")
        return rows or []

    deps = GatewayPublicDependencies(
        supabase_rest_select=supabase_rest_select,
        gateway_log=lambda *args, **kwargs: calls["logs"].append((args, kwargs)),
    )
    register_gateway_public_routes(app, lambda: deps)
    return TestClient(app)


def test_public_news_more_posts_serializes_published_rows() -> None:
    calls: dict[str, Any] = {"selects": [], "logs": []}
    client = _client_for(
        rows=[
            {
                "id": "post-a",
                "title": "Launch",
                "summary": "Shipped",
                "featured": 1,
                "sort_order": "3",
            }
        ],
        calls=calls,
    )

    response = client.get("/api/news-more/posts", params={"limit": 500})

    assert response.status_code == 200
    assert response.json() == {
        "posts": [
            {
                "id": "post-a",
                "title": "Launch",
                "eyebrow": "Update",
                "summary": "Shipped",
                "body_html": "",
                "code_block": "",
                "code_language": "html",
                "featured": True,
                "sort_order": 3,
                "published_at": None,
                "created_at": None,
                "updated_at": None,
            }
        ]
    }
    assert calls["selects"] == [
        (
            "news_more_posts",
            {
                "select": "id,title,eyebrow,summary,body_html,code_block,code_language,featured,sort_order,published_at,created_at,updated_at",
                "status": "eq.published",
                "order": "featured.desc,sort_order.asc,published_at.desc,created_at.desc",
                "limit": "100",
            },
        )
    ]


def test_public_news_more_posts_falls_back_when_table_unavailable() -> None:
    calls: dict[str, Any] = {"selects": [], "logs": []}
    client = _client_for(fail_status=503, calls=calls)

    response = client.get("/api/news-more/posts")

    assert response.status_code == 200
    assert response.json() == {"posts": []}
    assert calls["logs"][0][0][1] == "news_more_posts_unavailable"
