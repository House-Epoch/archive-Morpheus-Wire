from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from alpha_gating.routes.feedback import AlphaFeedbackRouteDependencies, register_alpha_feedback_routes


def _client_for(
    *,
    user: dict[str, Any],
    grants: list[dict[str, Any]] | None = None,
    writes: list[tuple[str, str, dict[str, Any]]] | None = None,
    selects: list[tuple[str, dict[str, str]]] | None = None,
) -> TestClient:
    app = FastAPI()
    writes = writes if writes is not None else []
    selects = selects if selects is not None else []

    async def require_authenticated_user(_request: Request) -> dict[str, Any]:
        return user

    async def supabase_rest_write(method: str, table: str, **kwargs: Any) -> list[dict[str, Any]]:
        writes.append((method, table, kwargs))
        return [{"id": "feedback-a", **kwargs["body"]}]

    async def supabase_rest_select(table: str, *, params: dict[str, str]) -> list[dict[str, Any]]:
        selects.append((table, params))
        return [{"id": "feedback-a"}]

    async def fetch_access_grants(_email: str) -> list[dict[str, Any]]:
        return grants or []

    deps = AlphaFeedbackRouteDependencies(
        require_authenticated_user=require_authenticated_user,
        supabase_rest_write=supabase_rest_write,
        supabase_rest_select=supabase_rest_select,
        normalize_email=lambda email: (email or "").strip().lower(),
        super_admin_emails={"owner@example.com"},
        fetch_access_grants=fetch_access_grants,
    )
    register_alpha_feedback_routes(app, lambda: deps)
    return TestClient(app)


def test_submit_alpha_feedback_writes_row() -> None:
    writes: list[tuple[str, str, dict[str, Any]]] = []
    client = _client_for(user={"id": "user-a", "email": "user@example.com"}, writes=writes)

    response = client.post(
        "/api/feedback/alpha",
        json={
            "note": "  broken frame button  ",
            "severity": "BUG",
            "project_id": "project-a",
            "surface": "timeline",
            "metadata": {"frame": "f_001"},
        },
    )

    assert response.status_code == 200
    assert response.json()["feedback"]["severity"] == "bug"
    assert writes == [
        (
            "POST",
            "alpha_feedback",
            {
                "body": {
                    "user_id": "user-a",
                    "user_email": "user@example.com",
                    "project_id": "project-a",
                    "surface": "timeline",
                    "severity": "bug",
                    "note": "broken frame button",
                    "metadata": {"frame": "f_001"},
                },
                "prefer": "return=representation",
            },
        )
    ]


def test_list_alpha_feedback_requires_staff_role() -> None:
    client = _client_for(user={"id": "user-a", "email": "user@example.com"})

    response = client.get("/api/feedback/alpha")

    assert response.status_code == 403
    assert response.json()["detail"] == "staff_only"


def test_list_alpha_feedback_accepts_admin_grant() -> None:
    selects: list[tuple[str, dict[str, str]]] = []
    client = _client_for(
        user={"id": "user-a", "email": "user@example.com"},
        grants=[{"role": "admin"}],
        selects=selects,
    )

    response = client.get("/api/feedback/alpha", params={"project_id": "project-a", "limit": 500})

    assert response.status_code == 200
    assert response.json() == {"feedback": [{"id": "feedback-a"}]}
    assert selects[0][0] == "alpha_feedback"
    assert selects[0][1]["project_id"] == "eq.project-a"
    assert selects[0][1]["limit"] == "200"
    assert selects[0][1]["resolved_at"] == "is.null"


def test_list_alpha_feedback_accepts_admin_role_in_later_grant() -> None:
    selects: list[tuple[str, dict[str, str]]] = []
    client = _client_for(
        user={"id": "user-a", "email": "user@example.com"},
        grants=[{"role": "locked"}, {"role": "admin"}],
        selects=selects,
    )

    response = client.get("/api/feedback/alpha")

    assert response.status_code == 200
    assert selects[0][0] == "alpha_feedback"
