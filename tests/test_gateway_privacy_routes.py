from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from web.routes.gateway_privacy import (
    CONSENT_VERSION,
    REQUIRED_CONSENT_DOCUMENTS,
    PrivacyRouteDependencies,
    register_privacy_routes,
)


def _client_for(
    *,
    user: dict[str, Any] | None = None,
    select_handler: Callable[[str, dict[str, str]], list[dict[str, Any]]] | None = None,
    calls: dict[str, Any] | None = None,
) -> TestClient:
    app = FastAPI()
    calls = calls if calls is not None else {}
    calls.setdefault("selects", [])
    calls.setdefault("writes", [])
    calls.setdefault("deleted_users", [])
    resolved_user = user if user is not None else {"id": "uid-123", "email": "user@example.com"}

    async def require_authenticated_user(_request: Request) -> dict[str, Any]:
        return resolved_user

    async def supabase_rest_select(table: str, params: dict[str, str]) -> list[dict[str, Any]]:
        calls["selects"].append((table, params))
        return select_handler(table, params) if select_handler else []

    async def supabase_rest_write(method: str, table: str, **kwargs: Any) -> list[dict[str, Any]]:
        calls["writes"].append((method, table, kwargs))
        return []

    async def delete_auth_user(user_id: str) -> None:
        calls["deleted_users"].append(user_id)

    deps = PrivacyRouteDependencies(
        require_authenticated_user=require_authenticated_user,
        supabase_rest_write=supabase_rest_write,
        supabase_rest_select=supabase_rest_select,
        delete_auth_user=delete_auth_user,
        normalize_email=lambda email: (email or "").strip().lower(),
        now_utc=lambda: datetime(2026, 5, 25, tzinfo=timezone.utc),
        gateway_log=lambda *args, **kwargs: None,
    )
    register_privacy_routes(app, lambda: deps)
    return TestClient(app)


def test_consent_status_lists_outstanding_when_no_records() -> None:
    client = _client_for()

    response = client.get("/api/account/consent")

    assert response.status_code == 200
    body = response.json()
    assert body["satisfied"] is False
    assert body["enforced"] is True
    assert set(body["outstanding"]) == set(REQUIRED_CONSENT_DOCUMENTS)


def test_record_consent_accept_all_writes_rows_and_satisfies() -> None:
    accepted_rows = [
        {"document_type": doc_type, "document_version": CONSENT_VERSION}
        for doc_type in REQUIRED_CONSENT_DOCUMENTS
    ]
    calls: dict[str, Any] = {}
    client = _client_for(
        select_handler=lambda table, params: accepted_rows if table == "user_consents" else [],
        calls=calls,
    )

    response = client.post("/api/account/consent", json={"accept_all": True})

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert set(body["recorded"]) == set(REQUIRED_CONSENT_DOCUMENTS)
    assert body["consent"]["satisfied"] is True
    # One batched insert into user_consents with a row per required document.
    write_method, write_table, write_kwargs = calls["writes"][0]
    assert (write_method, write_table) == ("POST", "user_consents")
    assert len(write_kwargs["body"]) == len(REQUIRED_CONSENT_DOCUMENTS)
    assert write_kwargs["body"][0]["user_id"] == "uid-123"
    assert write_kwargs["body"][0]["document_version"] == CONSENT_VERSION


def test_legal_document_served_and_unknown_is_404() -> None:
    client = _client_for()

    ok = client.get("/api/legal/terms-of-service")
    assert ok.status_code == 200
    assert "Terms of Service" in ok.json()["markdown"]
    assert ok.json()["doc"] == "terms-of-service"

    missing = client.get("/api/legal/not-a-real-doc")
    assert missing.status_code == 404


def test_export_collects_user_records_with_download_header() -> None:
    def handler(table: str, _params: dict[str, str]) -> list[dict[str, Any]]:
        if table == "beta_signups":
            return [{"id": "b1", "requester_email": "user@example.com"}]
        return []

    client = _client_for(select_handler=handler)

    response = client.get("/api/account/export")

    assert response.status_code == 200
    assert "attachment" in response.headers.get("content-disposition", "")
    body = response.json()
    assert body["user"]["email"] == "user@example.com"
    assert body["records"]["beta_signups"][0]["id"] == "b1"


def test_delete_account_pseudonymizes_deletes_and_removes_login() -> None:
    calls: dict[str, Any] = {}
    client = _client_for(calls=calls)

    response = client.request("DELETE", "/api/account")

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True and body["deleted"] is True

    writes = calls["writes"]
    # Audit log is pseudonymized (PATCH), never deleted.
    audit = [w for w in writes if w[1] == "screenwire_admin_audit_log"]
    assert audit and audit[0][0] == "PATCH"
    assert audit[0][2]["body"]["actor_email"] == "redacted@account-deleted.invalid"
    # Owned projects are deleted explicitly before the login is removed.
    assert any(w[0] == "DELETE" and w[1] == "screenwire_projects" for w in writes)
    assert any(w[0] == "DELETE" and w[1] == "beta_signups" for w in writes)
    # The auth identity is deleted last.
    assert calls["deleted_users"] == ["uid-123"]
