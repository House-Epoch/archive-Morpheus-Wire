from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import Response
from fastapi.testclient import TestClient
from starlette.requests import ClientDisconnect

from web.proxy import (
    RuntimeProxyContext,
    _claim_runtime_request,
    _release_runtime_request,
    proxy_runtime_http,
    register_runtime_proxy_routes,
)


class _FakeHttpClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        self.calls.append({"method": method, "url": url, **kwargs})
        return httpx.Response(
            201,
            content=b"created",
            headers={
                "content-type": "text/plain",
                "connection": "keep-alive",
                "x-upstream": "yes",
            },
        )


class _TimeoutHttpClient:
    async def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        request = httpx.Request(method, url)
        raise httpx.ReadTimeout("runtime stalled", request=request)


def test_runtime_proxy_route_forwards_auth_context_and_strips_hop_headers(tmp_path: Path) -> None:
    app = FastAPI()
    fake_client = _FakeHttpClient()
    lease_calls: list[dict[str, Any]] = []

    async def require_authenticated_user(_request: Request) -> dict[str, str]:
        return {"id": "user-a", "email": "user@example.com"}

    async def resolve_authorized_project_dir(owner_user_id: str, project_id: str) -> Path:
        assert owner_user_id == "user-a"
        assert project_id == "project-a"
        return tmp_path

    async def ensure_runtime_backend(project_id: str, project_dir: Path, **kwargs: Any) -> int:
        assert project_id == "project-a"
        assert project_dir == tmp_path
        assert kwargs == {"owner_user_id": "user-a"}
        return 4321

    def upsert_write_lease(*args: Any, **kwargs: Any) -> None:
        lease_calls.append({"args": args, "kwargs": kwargs})
        return None

    context = RuntimeProxyContext(
        require_authenticated_user=require_authenticated_user,
        session_id_from_request=lambda request: request.headers.get("x-morpheuswire-session-id", ""),
        implicit_session_id=lambda user_id: f"implicit-{user_id}",
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        ensure_runtime_backend=ensure_runtime_backend,
        get_http_client=lambda: fake_client,  # type: ignore[return-value]
        current_correlation_id=lambda: "cid-1",
        runtime_workspace_request=lambda _project_id, _target_path, _method: False,
        runtime_mutation_request=lambda method: method in {"POST", "PATCH", "PUT", "DELETE"},
        upsert_write_lease=upsert_write_lease,
        writer_lease_conflict_response=lambda *_args: Response(status_code=409),
        write_lease_headers=lambda _project_id, _user_id, _session_id: {"x-lease": "owned"},
        gateway_log=lambda *_args, **_kwargs: None,
        hop_by_hop_headers={"connection", "content-length", "host"},
    )
    register_runtime_proxy_routes(app, lambda: context)

    response = TestClient(app).post(
        "/runtime/project-a/api/projects/project-a/frames?mode=test",
        content=b"payload",
        headers={
            "connection": "close",
            "host": "client.example",
            "accept-encoding": "gzip, deflate, br, zstd",
            "x-morpheuswire-session-id": "session-a",
        },
    )

    assert response.status_code == 201
    assert response.content == b"created"
    assert response.headers["x-upstream"] == "yes"
    assert response.headers["x-lease"] == "owned"
    assert "keep-alive" not in response.headers.get("connection", "")
    assert len(fake_client.calls) == 1
    call = fake_client.calls[0]
    assert call["method"] == "POST"
    assert call["url"] == "http://127.0.0.1:4321/api/projects/project-a/frames?mode=test"
    assert call["content"] == b"payload"
    assert call["timeout"] is None
    forwarded = call["headers"]
    # Auth context is injected and the inbound session id is forwarded upstream.
    assert forwarded["X-Morpheuswire-User-Id"] == "user-a"
    assert forwarded["X-Morpheuswire-User-Email"] == "user@example.com"
    assert forwarded["X-Morpheuswire-Session-Id"] == "session-a"
    assert forwarded["x-morpheuswire-session-id"] == "session-a"
    assert forwarded["x-correlation-id"] == "cid-1"
    # Hop-by-hop headers are stripped. (accept-encoding is intentionally not
    # asserted: its value depends on which optional codecs — brotli/zstd — httpx
    # can decode in the running env, which is irrelevant to proxy behavior.)
    lowercased = {key.lower() for key in forwarded}
    assert "connection" not in lowercased
    assert "host" not in lowercased
    assert "content-length" not in lowercased
    assert lease_calls == [
        {
            "args": ("project-a", "user-a", "user@example.com", "session-a"),
            "kwargs": {"claim_if_missing": True, "renew": True},
        }
    ]


def test_runtime_proxy_treats_client_disconnect_as_terminal_client_outcome(
    tmp_path: Path,
) -> None:
    fake_client = _FakeHttpClient()
    backend_calls: list[str] = []
    lease_calls: list[str] = []
    log_calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    class _DisconnectedRequest:
        method = "POST"
        headers: dict[str, str] = {}
        url = SimpleNamespace(query="")

        async def body(self) -> bytes:
            raise ClientDisconnect()

    async def require_authenticated_user(_request: Request) -> dict[str, str]:
        return {"id": "user-a", "email": "user@example.com"}

    async def resolve_authorized_project_dir(_owner_user_id: str, _project_id: str) -> Path:
        return tmp_path

    async def ensure_runtime_backend(*_args: Any, **_kwargs: Any) -> int:
        backend_calls.append("called")
        return 4321

    context = RuntimeProxyContext(
        require_authenticated_user=require_authenticated_user,
        session_id_from_request=lambda _request: "session-a",
        implicit_session_id=lambda user_id: f"implicit-{user_id}",
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        ensure_runtime_backend=ensure_runtime_backend,
        get_http_client=lambda: fake_client,  # type: ignore[return-value]
        current_correlation_id=lambda: "cid-disconnect",
        runtime_workspace_request=lambda *_args: False,
        runtime_mutation_request=lambda _method: True,
        upsert_write_lease=lambda *_args, **_kwargs: lease_calls.append("called"),
        writer_lease_conflict_response=lambda *_args: Response(status_code=409),
        write_lease_headers=lambda *_args: {},
        gateway_log=lambda *args, **kwargs: log_calls.append((args, kwargs)),
        hop_by_hop_headers=set(),
    )

    response = asyncio.run(
        proxy_runtime_http(
            "project-a",
            "api/projects/project-a/chat/focus",
            _DisconnectedRequest(),  # type: ignore[arg-type]
            context=context,
        )
    )

    assert response.status_code == 499
    assert response.headers["x-correlation-id"] == "cid-disconnect"
    assert backend_calls == []
    assert lease_calls == []
    assert fake_client.calls == []
    assert log_calls == [
        (
            (logging.INFO, "proxy_runtime_http_client_disconnected"),
            {
                "project_id": "project-a",
                "target_path": "api/projects/project-a/chat/focus",
                "method": "POST",
                "correlation_id": "cid-disconnect",
            },
        )
    ]


def test_runtime_proxy_defers_chat_focus_when_sidecar_is_cold(tmp_path: Path) -> None:
    backend_calls: list[str] = []
    fake_client = _FakeHttpClient()

    async def require_authenticated_user(_request: Request) -> dict[str, str]:
        return {"id": "user-a", "email": "user@example.com"}

    async def resolve_authorized_project_dir(_owner_user_id: str, _project_id: str) -> Path:
        return tmp_path

    async def ensure_runtime_backend(*_args: Any, **_kwargs: Any) -> int:
        backend_calls.append("called")
        return 4321

    context = RuntimeProxyContext(
        require_authenticated_user=require_authenticated_user,
        session_id_from_request=lambda _request: "session-a",
        implicit_session_id=lambda user_id: f"implicit-{user_id}",
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        ensure_runtime_backend=ensure_runtime_backend,
        get_http_client=lambda: fake_client,  # type: ignore[return-value]
        current_correlation_id=lambda: "cid-focus",
        runtime_workspace_request=lambda *_args: False,
        runtime_mutation_request=lambda _method: True,
        upsert_write_lease=lambda *_args, **_kwargs: None,
        writer_lease_conflict_response=lambda *_args: Response(status_code=409),
        write_lease_headers=lambda *_args: {},
        gateway_log=lambda *_args, **_kwargs: None,
        hop_by_hop_headers=set(),
        running_runtime_port=lambda _project_id: None,
    )

    class _FocusRequest:
        method = "POST"
        headers: dict[str, str] = {}
        url = SimpleNamespace(query="")

        async def body(self) -> bytes:
            return b'{"focus":null}'

    response = asyncio.run(
        proxy_runtime_http(
            "project-a",
            "api/projects/project-a/chat/focus",
            _FocusRequest(),  # type: ignore[arg-type]
            context=context,
        )
    )

    assert response.status_code == 202
    assert response.body.replace(b" ", b"") == b'{"ok":true,"deferred":true}'
    assert backend_calls == []
    assert fake_client.calls == []


def test_runtime_proxy_bounds_control_reads_and_recycles_stalled_backend(tmp_path: Path) -> None:
    recycled: list[str] = []
    log_calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    async def require_authenticated_user(_request: Request) -> dict[str, str]:
        return {"id": "user-a", "email": "user@example.com"}

    async def resolve_authorized_project_dir(_owner_user_id: str, _project_id: str) -> Path:
        return tmp_path

    async def ensure_runtime_backend(*_args: Any, **_kwargs: Any) -> int:
        return 4321

    async def stop_runtime_backend(project_id: str) -> None:
        recycled.append(project_id)

    context = RuntimeProxyContext(
        require_authenticated_user=require_authenticated_user,
        session_id_from_request=lambda _request: "session-a",
        implicit_session_id=lambda user_id: f"implicit-{user_id}",
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        ensure_runtime_backend=ensure_runtime_backend,
        get_http_client=lambda: _TimeoutHttpClient(),  # type: ignore[return-value]
        current_correlation_id=lambda: "cid-timeout",
        runtime_workspace_request=lambda _project_id, path, method: (
            method == "GET" and path.endswith("/workspace")
        ),
        runtime_mutation_request=lambda _method: False,
        upsert_write_lease=lambda *_args, **_kwargs: None,
        writer_lease_conflict_response=lambda *_args: Response(status_code=409),
        write_lease_headers=lambda *_args: {},
        gateway_log=lambda *args, **kwargs: log_calls.append((args, kwargs)),
        hop_by_hop_headers=set(),
        stop_runtime_backend=stop_runtime_backend,
        control_read_timeout_seconds=0.01,
    )
    app = FastAPI()
    register_runtime_proxy_routes(app, lambda: context)

    response = TestClient(app).get("/runtime/project-a/api/projects/project-a/workspace")

    assert response.status_code == 504
    assert response.json()["detail"] == (
        "Project runtime stopped responding and was restarted. Try again."
    )
    assert response.headers["retry-after"] == "1"
    assert recycled == ["project-a"]
    assert any(args == (logging.WARNING, "proxy_runtime_http_upstream_timeout") for args, _ in log_calls)


def test_runtime_proxy_does_not_recycle_backend_under_concurrent_download(
    tmp_path: Path,
) -> None:
    """A timed-out workspace poll must not kill a film export using the runtime."""
    recycled: list[str] = []
    log_calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    async def require_authenticated_user(_request: Request) -> dict[str, str]:
        return {"id": "user-a", "email": "user@example.com"}

    async def resolve_authorized_project_dir(_owner_user_id: str, _project_id: str) -> Path:
        return tmp_path

    async def ensure_runtime_backend(*_args: Any, **_kwargs: Any) -> int:
        return 4321

    async def stop_runtime_backend(project_id: str) -> None:
        recycled.append(project_id)

    context = RuntimeProxyContext(
        require_authenticated_user=require_authenticated_user,
        session_id_from_request=lambda _request: "session-a",
        implicit_session_id=lambda user_id: f"implicit-{user_id}",
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        ensure_runtime_backend=ensure_runtime_backend,
        get_http_client=lambda: _TimeoutHttpClient(),  # type: ignore[return-value]
        current_correlation_id=lambda: "cid-busy-timeout",
        runtime_workspace_request=lambda _project_id, path, method: (
            method == "GET" and path.endswith("/workspace")
        ),
        runtime_mutation_request=lambda _method: False,
        upsert_write_lease=lambda *_args, **_kwargs: None,
        writer_lease_conflict_response=lambda *_args: Response(status_code=409),
        write_lease_headers=lambda *_args: {},
        gateway_log=lambda *args, **kwargs: log_calls.append((args, kwargs)),
        hop_by_hop_headers=set(),
        stop_runtime_backend=stop_runtime_backend,
        control_read_timeout_seconds=0.01,
    )
    app = FastAPI()
    register_runtime_proxy_routes(app, lambda: context)

    # Represents the already-running export request. The workspace request
    # below is the second in-flight request for the same shared sidecar.
    _claim_runtime_request("project-a")
    try:
        response = TestClient(app).get(
            "/runtime/project-a/api/projects/project-a/workspace"
        )
    finally:
        _release_runtime_request("project-a")

    assert response.status_code == 504
    assert response.json()["detail"] == "Project runtime is busy. Try again."
    assert recycled == []
    assert any(
        args == (logging.INFO, "proxy_runtime_timeout_recycle_deferred")
        and kwargs["in_flight"] == 2
        for args, kwargs in log_calls
    )
