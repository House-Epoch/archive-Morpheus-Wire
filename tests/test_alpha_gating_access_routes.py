from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from alpha_gating.routes.access import AlphaAccessRouteDependencies, register_alpha_access_routes


def _client_for(calls: list[tuple[str, str, dict[str, Any]]], logs: list[tuple[Any, ...]]) -> TestClient:
    app = FastAPI()

    async def supabase_rest_write(method: str, table: str, **kwargs: Any) -> list[dict[str, Any]]:
        calls.append((method, table, kwargs))
        return []

    deps = AlphaAccessRouteDependencies(
        supabase_rest_write=supabase_rest_write,
        gateway_log=lambda *args, **_kwargs: logs.append(args),
    )
    register_alpha_access_routes(app, lambda: deps)
    return TestClient(app)


def test_beta_access_request_writes_signup_row() -> None:
    calls: list[tuple[str, str, dict[str, Any]]] = []
    logs: list[tuple[Any, ...]] = []
    client = _client_for(calls, logs)

    response = client.post(
        "/api/access/request-beta",
        json={
            "email": "  USER@Example.com ",
            "name": "Nik",
            "company": "House Epoch",
            "interest": "Testing",
            "source_role": "creator",
        },
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert calls == [
        (
            "POST",
            "beta_signups",
            {
                "body": {
                    "requester_email": "user@example.com",
                    "name": "Nik",
                    "company": "House Epoch",
                    "interest": "Testing",
                    "source_role": "creator",
                    "status": "new",
                },
                "prefer": "return=minimal",
            },
        )
    ]
    assert logs == []


def test_contact_request_requires_message() -> None:
    calls: list[tuple[str, str, dict[str, Any]]] = []
    logs: list[tuple[Any, ...]] = []
    client = _client_for(calls, logs)

    response = client.post(
        "/api/access/contact",
        json={"email": "user@example.com", "message": "   "},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Message required."
    assert calls == []


def test_contact_request_persistence_failure_still_returns_ok() -> None:
    app = FastAPI()
    logs: list[tuple[Any, ...]] = []

    async def failing_write(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        raise HTTPException(status_code=503, detail="db_down")

    deps = AlphaAccessRouteDependencies(
        supabase_rest_write=failing_write,
        gateway_log=lambda *args, **_kwargs: logs.append(args),
    )
    register_alpha_access_routes(app, lambda: deps)

    response = TestClient(app).post(
        "/api/access/contact",
        json={"email": "user@example.com", "message": "hello"},
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert logs[0][1] == "contact_request_persist_failed"
