from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import HTTPException

from web.auth_middleware import (
    AuthMiddlewareDependencies,
    access_token_from_request,
    bearer_token_from_request,
    fetch_supabase_user,
    require_authenticated_user,
    supabase_admin_has_user,
)


class _RequestStub:
    def __init__(
        self,
        *,
        headers: dict[str, str] | None = None,
        query_params: dict[str, str] | None = None,
        method: str = "GET",
        path: str = "/bridge/projects/p1/cover",
    ) -> None:
        self.headers = headers or {}
        self.query_params = query_params or {}
        self.state = SimpleNamespace()
        self.method = method
        self.url = SimpleNamespace(path=path)


class _FakeHttpClient:
    def __init__(self, responses: list[httpx.Response]) -> None:
        self.responses = responses
        self.calls: list[dict[str, Any]] = []

    async def get(self, url: str, **kwargs: Any) -> httpx.Response:
        self.calls.append({"url": url, **kwargs})
        if not self.responses:
            raise AssertionError("No fake response queued.")
        return self.responses.pop(0)


def _deps(
    client: _FakeHttpClient,
    *,
    enabled: bool = True,
    logs: list[tuple[tuple[Any, ...], dict[str, Any]]] | None = None,
) -> AuthMiddlewareDependencies:
    logs = logs if logs is not None else []
    return AuthMiddlewareDependencies(
        auth_enabled=lambda: enabled,
        supabase_url="https://supabase.test",
        supabase_anon_key="anon-key",
        supabase_service_role_key="service-key",
        get_http_client=lambda: client,  # type: ignore[return-value]
        normalize_email=lambda email: (email or "").strip().lower(),
        gateway_log=lambda *args, **kwargs: logs.append((args, kwargs)),
        retry_delay_seconds=0,
    )


def test_bearer_token_prefers_authorization_header_and_supports_query_fallback() -> None:
    header_request = _RequestStub(
        headers={"authorization": "Bearer header-token"},
        query_params={"access_token": "query-token"},
    )
    query_request = _RequestStub(query_params={"access_token": " query-token "})

    assert bearer_token_from_request(header_request) == "header-token"
    assert access_token_from_request(query_request) == "query-token"


def test_query_token_is_only_read_for_media_style_gets() -> None:
    # The Studio stamps ?access_token= onto image, file and archive URLs
    # because those elements cannot send a header. Anything else must not
    # authenticate from the query string (2026-09-04 audit, A-2).
    for path in (
        "/bridge/projects/p1/cover",
        "/api/projects/p1/file/frames/f1.png",
        "/runtime/p1/api/projects/p1/thumbnail/f1.png",
        "/share/token123/select",
    ):
        assert access_token_from_request(_RequestStub(query_params={"access_token": "t"}, path=path)) == "t"

    for method, path in (
        ("GET", "/api/profile"),
        ("GET", "/auth/bootstrap"),
        ("GET", "/api/team/t1/financials/export.xlsx"),
        ("POST", "/bridge/projects/p1/cover"),
        ("DELETE", "/bridge/projects/p1"),
    ):
        stub = _RequestStub(query_params={"access_token": "t"}, method=method, path=path)
        assert access_token_from_request(stub) is None, (method, path)
    # The header still wins everywhere.
    stub = _RequestStub(headers={"authorization": "Bearer h"}, method="POST", path="/api/profile")
    assert bearer_token_from_request(stub) == "h"


def test_bearer_token_supports_websocket_subprotocol_without_url_credential() -> None:
    websocket_request = _RequestStub(
        headers={
            "sec-websocket-protocol": (
                "morpheuswire-v1, morpheuswire-bearer.websocket-token"
            )
        }
    )

    assert bearer_token_from_request(websocket_request) == "websocket-token"


def test_fetch_supabase_user_returns_user_payload() -> None:
    client = _FakeHttpClient([httpx.Response(200, json={"id": "user-a", "email": "u@example.com"})])

    user = asyncio.run(fetch_supabase_user("access-token", deps=_deps(client)))

    assert user == {"id": "user-a", "email": "u@example.com"}
    assert client.calls == [
        {
            "url": "https://supabase.test/auth/v1/user",
            "headers": {"apikey": "anon-key", "Authorization": "Bearer access-token"},
            "timeout": 10.0,
        }
    ]


def test_require_authenticated_user_caches_user_on_request_state() -> None:
    client = _FakeHttpClient([httpx.Response(200, json={"id": "user-a"})])
    request = _RequestStub(headers={"authorization": "Bearer access-token"})
    deps = _deps(client)

    first_user = asyncio.run(require_authenticated_user(request, deps=deps))
    second_user = asyncio.run(require_authenticated_user(request, deps=deps))

    assert first_user == {"id": "user-a"}
    assert second_user == {"id": "user-a"}
    assert len(client.calls) == 1


def test_require_authenticated_user_surfaces_transient_auth_as_retryable_503() -> None:
    logs: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    client = _FakeHttpClient(
        [
            httpx.Response(500, text="upstream down"),
            httpx.Response(500, text="upstream down"),
            httpx.Response(500, text="upstream down"),
        ]
    )
    request = _RequestStub(headers={"authorization": "Bearer access-token"})

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(require_authenticated_user(request, deps=_deps(client, logs=logs)))

    assert exc_info.value.status_code == 503
    assert exc_info.value.headers == {"Retry-After": "2"}
    assert logs[0][0][1] == "supabase_auth_transient"


def test_supabase_admin_has_user_matches_exact_email() -> None:
    client = _FakeHttpClient(
        [
            httpx.Response(
                200,
                json={"users": [{"email": "other@example.com"}, {"email": "target@example.com"}]},
            )
        ]
    )

    exists = asyncio.run(supabase_admin_has_user(" Target@Example.com ", deps=_deps(client)))

    assert exists is True
    assert client.calls[0]["url"] == "https://supabase.test/auth/v1/admin/users"
    assert client.calls[0]["headers"] == {
        "apikey": "service-key",
        "Authorization": "Bearer service-key",
    }
    assert client.calls[0]["params"] == {"page": "1", "per_page": "1000", "filter": "target@example.com"}
    assert len(client.calls) == 1


def test_supabase_admin_has_user_walks_pages_only_when_the_filtered_page_is_full() -> None:
    full_page = {"users": [{"email": f"user{i}@example.com"} for i in range(1000)]}
    client = _FakeHttpClient(
        [
            httpx.Response(200, json=full_page),  # filtered page, no match, full
            httpx.Response(200, json=full_page),  # unfiltered page 1
            httpx.Response(200, json={"users": [{"email": "target@example.com"}]}),  # page 2
        ]
    )

    exists = asyncio.run(supabase_admin_has_user("target@example.com", deps=_deps(client)))

    assert exists is True
    assert [c["params"] for c in client.calls] == [
        {"page": "1", "per_page": "1000", "filter": "target@example.com"},
        {"page": "1", "per_page": "1000"},
        {"page": "2", "per_page": "1000"},
    ]


def test_supabase_admin_has_user_stops_after_a_short_filtered_page() -> None:
    client = _FakeHttpClient([httpx.Response(200, json={"users": [{"email": "someone.else@example.com"}]})])

    exists = asyncio.run(supabase_admin_has_user("target@example.com", deps=_deps(client)))

    assert exists is False
    assert len(client.calls) == 1
