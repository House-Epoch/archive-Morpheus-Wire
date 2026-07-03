from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from web.routes.gateway_bridge_leases import (
    GatewayBridgeLeaseDependencies,
    register_gateway_bridge_lease_routes,
)


def test_claim_write_lease_forces_claim_and_returns_payload() -> None:
    app = FastAPI()
    calls: dict[str, Any] = {"resolved": [], "upserts": [], "logs": []}

    async def require_authenticated_user(_request: Request) -> dict[str, Any]:
        return {"id": "user-a", "email": "user@example.com"}

    async def resolve_authorized_project_dir(owner_user_id: str, project_id: str) -> None:
        calls["resolved"].append((owner_user_id, project_id))

    def upsert_write_lease(*args: Any, **kwargs: Any) -> object:
        calls["upserts"].append((args, kwargs))
        return object()

    deps = GatewayBridgeLeaseDependencies(
        require_authenticated_user=require_authenticated_user,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        session_id_from_request=lambda request: request.headers.get("x-morpheuswire-session-id", ""),
        implicit_session_id=lambda user_id: f"user:{user_id}",
        upsert_write_lease=upsert_write_lease,
        write_lease_payload=lambda project_id, user_id, session_id: {
            "projectId": project_id,
            "holderUserId": user_id,
            "holderSessionId": session_id,
        },
        gateway_log=lambda *args, **kwargs: calls["logs"].append((args, kwargs)),
    )
    register_gateway_bridge_lease_routes(app, lambda: deps)

    response = TestClient(app).post(
        "/bridge/projects/project-a/lease/claim",
        headers={"x-morpheuswire-session-id": "session-a"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "lease": {
            "projectId": "project-a",
            "holderUserId": "user-a",
            "holderSessionId": "session-a",
        },
        "ok": True,
    }
    assert calls["resolved"] == [("user-a", "project-a")]
    assert calls["upserts"] == [
        (
            ("project-a", "user-a", "user@example.com", "session-a"),
            {"force": True, "claim_if_missing": True, "renew": True},
        )
    ]
    assert calls["logs"][0][0][1] == "writer_lease_claimed"
