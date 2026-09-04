from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from web.routes.gateway_privacy import (
    CONSENT_VERSION,
    IMPROVEMENT_POLICY_VERSION,
    REQUIRED_CONSENT_DOCUMENTS,
    PrivacyRouteDependencies,
    register_privacy_routes,
)


def _client_for(
    *,
    user: dict[str, Any] | None = None,
    select_handler: Callable[[str, dict[str, str]], list[dict[str, Any]]] | None = None,
    write_handler: Callable[[str, str, dict[str, Any]], Any] | None = None,
    calls: dict[str, Any] | None = None,
) -> TestClient:
    app = FastAPI()
    calls = calls if calls is not None else {}
    calls.setdefault("selects", [])
    calls.setdefault("writes", [])
    calls.setdefault("deleted_users", [])
    calls.setdefault("improvement_events", [])
    resolved_user = user if user is not None else {"id": "uid-123", "email": "user@example.com"}

    async def require_authenticated_user(_request: Request) -> dict[str, Any]:
        return resolved_user

    async def supabase_rest_select(table: str, params: dict[str, str]) -> list[dict[str, Any]]:
        calls["selects"].append((table, params))
        selected = select_handler(table, params) if select_handler else []
        if selected:
            return selected
        if table == "morpheuswire_improvement_consent_events":
            events = list(calls["improvement_events"])
            if "request_id" in params:
                expected = params["request_id"].removeprefix("eq.")
                events = [row for row in events if row.get("request_id") == expected]
            return list(reversed(events))[: int(params.get("limit") or "100")]
        return []

    async def supabase_rest_write(method: str, table: str, **kwargs: Any) -> list[dict[str, Any]]:
        calls["writes"].append((method, table, kwargs))
        if write_handler is not None:
            write_handler(method, table, kwargs)
        if method == "POST" and table == "rpc/morpheuswire_set_improvement_consent":
            body = kwargs.get("body") or {}
            event = {
                "id": f"consent-{len(calls['improvement_events']) + 1}",
                "user_id": body.get("p_user_id"),
                "enabled": body.get("p_enabled"),
                "policy_version": body.get("p_policy_version"),
                "source": body.get("p_source"),
                "request_id": body.get("p_request_id"),
                "occurred_at": "2026-05-25T00:00:00+00:00",
                "created_at": "2026-05-25T00:00:00+00:00",
            }
            calls["improvement_events"].append(event)
            return [event]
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
    audit = [w for w in writes if w[1] == "morpheuswire_admin_audit_log"]
    assert audit and audit[0][0] == "PATCH"
    assert audit[0][2]["body"]["actor_email"] == "redacted@account-deleted.invalid"
    # Owned projects are deleted explicitly before the login is removed.
    assert any(w[0] == "DELETE" and w[1] == "morpheuswire_projects" for w in writes)
    assert any(w[0] == "DELETE" and w[1] == "beta_signups" for w in writes)
    # Every table the route touches carries the current (post-rename) name.
    # Migration 20260527110000 renamed screenwire_* to morpheuswire_*; the
    # route kept the old names for months and every write 404'd
    # (2026-09-04 Production Audit, D-2).
    assert not [w for w in writes if w[1].startswith("screenwire_")]
    assert body["warnings"] == []
    # The auth identity is deleted last.
    assert calls["deleted_users"] == ["uid-123"]


def test_delete_account_keeps_the_login_when_a_data_delete_fails() -> None:
    calls: dict[str, Any] = {}

    def failing_write(_method: str, table: str, _kwargs: dict[str, Any]) -> None:
        if table == "morpheuswire_pipeline_jobs":
            raise RuntimeError("Upstream persistence error.")

    client = _client_for(calls=calls, write_handler=failing_write)

    response = client.request("DELETE", "/api/account")

    # A failed purge step must never be followed by deleting the login: once
    # the auth user is gone there is no identity left to retry against.
    assert response.status_code == 503
    assert response.headers.get("retry-after") == "60"
    assert calls["deleted_users"] == []
    assert "login" in response.json()["detail"].lower()
    # The remaining purge steps still ran (the abort is decided at the end).
    assert any(w[0] == "DELETE" and w[1] == "beta_signups" for w in calls["writes"])


def test_export_reports_tables_it_could_not_read() -> None:
    def handler(table: str, _params: dict[str, str]) -> list[dict[str, Any]]:
        if table == "morpheuswire_usage_jobs":
            raise RuntimeError("Upstream persistence error.")
        return []

    client = _client_for(select_handler=handler)

    response = client.get("/api/account/export")

    assert response.status_code == 200
    body = response.json()
    assert body["complete"] is False
    assert body["incomplete_tables"] == ["morpheuswire_usage_jobs"]


def test_improvement_preference_is_off_and_ineligible_by_default() -> None:
    client = _client_for()

    response = client.get("/api/account/privacy-preferences")

    assert response.status_code == 200
    assert response.json() == {
        "policyVersion": IMPROVEMENT_POLICY_VERSION,
        "eligible": False,
        "submitDataForImprovement": False,
        "consentEventId": None,
        "source": None,
        "updatedAt": None,
        "retentionDays": 7,
    }


def test_improvement_opt_in_requires_active_beta_grant() -> None:
    client = _client_for()

    response = client.put(
        "/api/account/privacy-preferences",
        headers={"Idempotency-Key": "privacy-1"},
        json={"submit_data_for_improvement": True},
    )

    assert response.status_code == 403


def test_improvement_preference_rejects_string_boolean() -> None:
    client = _client_for()

    response = client.put(
        "/api/account/privacy-preferences",
        headers={"Idempotency-Key": "privacy-2"},
        json={"submit_data_for_improvement": "false"},
    )

    assert response.status_code == 422


def test_beta_user_can_opt_in_and_event_is_append_only() -> None:
    calls: dict[str, Any] = {}

    def handler(table: str, params: dict[str, str]) -> list[dict[str, Any]]:
        if table == "access_grants":
            return [{"role": "beta_user", "expires_at": None, "revoked_at": None}]
        return []

    client = _client_for(select_handler=handler, calls=calls)
    response = client.put(
        "/api/account/privacy-preferences",
        headers={"Idempotency-Key": "privacy-3"},
        json={
            "submit_data_for_improvement": True,
            "policy_version": IMPROVEMENT_POLICY_VERSION,
            "source": "profile",
        },
    )

    assert response.status_code == 200
    assert response.json()["privacyPreferences"]["submitDataForImprovement"] is True
    consent_rpc = next(
        item for item in calls["writes"]
        if item[0] == "POST" and item[1] == "rpc/morpheuswire_set_improvement_consent"
    )
    assert consent_rpc[2]["body"]["p_enabled"] is True
    assert consent_rpc[2]["body"]["p_request_id"] == "privacy-3"


def test_improvement_idempotency_key_cannot_change_meaning() -> None:
    calls: dict[str, Any] = {
        "improvement_events": [
            {
                "id": "consent-1",
                "enabled": True,
                "policy_version": IMPROVEMENT_POLICY_VERSION,
                "source": "profile",
                "request_id": "privacy-reused",
                "occurred_at": "2026-05-25T00:00:00+00:00",
            }
        ]
    }

    def handler(table: str, _params: dict[str, str]) -> list[dict[str, Any]]:
        if table == "access_grants":
            return [{"role": "beta_user", "expires_at": None, "revoked_at": None}]
        return []

    client = _client_for(select_handler=handler, calls=calls)
    response = client.put(
        "/api/account/privacy-preferences",
        headers={"Idempotency-Key": "privacy-reused"},
        json={"submit_data_for_improvement": False, "source": "profile"},
    )

    assert response.status_code == 409
    assert not any(
        write[1] == "rpc/morpheuswire_set_improvement_consent"
        for write in calls["writes"]
    )
