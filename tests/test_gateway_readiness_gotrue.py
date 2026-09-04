"""/ready is only green when a browser could actually sign in.

Until 2026-09-04 it probed PostgREST with the service key and nothing else,
so a rotated anon key passed the non-empty startup guard, kept /ready at 200,
and every sign-in failed with "Invalid API key" (Production Audit, S-7).
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.gateway_health import GatewayHealthDependencies, register_gateway_health_routes


class _Response:
    def __init__(self, status_code: int) -> None:
        self.status_code = status_code


class _Client:
    def __init__(self, statuses: dict[str, int]) -> None:
        self.statuses = statuses
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def get(self, url: str, **kwargs: Any) -> _Response:
        self.calls.append((url, kwargs))
        for needle, status in self.statuses.items():
            if needle in url:
                if isinstance(status, Exception):
                    raise status
                return _Response(status)
        raise AssertionError(f"unexpected probe {url}")


def _client_for(statuses: dict[str, Any]) -> tuple[TestClient, _Client]:
    http = _Client(statuses)
    deps = GatewayHealthDependencies(
        version_commit="abc",
        version_built_at="2026-09-04T00:00:00+00:00",
        api_version="1",
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-key",
        supabase_anon_key="anon-key",
        get_http_client=lambda: http,  # type: ignore[return-value]
        gateway_log=lambda *_a, **_k: None,
        runtime_running_count=lambda: 0,
        runtime_current_project_id=lambda: None,
        logger=logging.getLogger("test"),
    )
    app = FastAPI()
    register_gateway_health_routes(app, lambda: deps)
    return TestClient(app), http


def test_ready_is_healthy_when_postgrest_and_gotrue_both_answer() -> None:
    client, http = _client_for({"/rest/v1/": 200, "/auth/v1/settings": 200})

    response = client.get("/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["supabaseStatus"] == "ok"
    assert body["authStatus"] == "ok"
    assert body["readinessState"] == "healthy"
    gotrue_call = next(call for call in http.calls if "/auth/v1/settings" in call[0])
    assert gotrue_call[1]["headers"] == {"apikey": "anon-key"}


def test_ready_degrades_when_the_anon_key_is_rejected_even_though_postgrest_is_fine() -> None:
    client, _http = _client_for({"/rest/v1/": 200, "/auth/v1/settings": 401})

    response = client.get("/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["ok"] is False
    assert body["degraded"] == ["auth"]
    assert body["authStatus"] == "error:401"
    assert body["readinessState"] == "degraded"


def test_ready_reports_both_when_gotrue_is_unreachable() -> None:
    client, _http = _client_for({"/rest/v1/": 503, "/auth/v1/settings": ConnectionError("dns")})

    response = client.get("/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["degraded"] == ["supabase", "auth"]
    assert body["authStatus"].startswith("unreachable:")


def test_ready_without_an_anon_key_is_initializing_not_healthy() -> None:
    http = _Client({"/rest/v1/": 200})
    deps = GatewayHealthDependencies(
        version_commit="abc",
        version_built_at="",
        api_version="1",
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-key",
        get_http_client=lambda: http,  # type: ignore[return-value]
        gateway_log=lambda *_a, **_k: None,
        runtime_running_count=lambda: 0,
        runtime_current_project_id=lambda: None,
        logger=logging.getLogger("test"),
    )
    app = FastAPI()
    register_gateway_health_routes(app, lambda: deps)

    response = TestClient(app).get("/ready")

    assert response.status_code == 503
    assert response.json()["authStatus"] == "initializing"
    assert response.json()["readinessState"] == "initializing"
