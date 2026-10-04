from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from web.auth_middleware import SupabaseAuthTransientError
from web.routes.gateway_auth import GatewayAuthDependencies, register_gateway_auth_routes


def _client_for(
    *,
    enabled: bool = True,
    grants: list[dict[str, Any]] | None = None,
    select_rows: list[list[dict[str, Any]]] | None = None,
    write_rows: list[list[dict[str, Any]]] | None = None,
    fetch_user: dict[str, Any] | Exception | None = None,
    viewer: dict[str, Any] | None = None,
    has_account: bool = True,
    super_admin_emails: set[str] | None = None,
    calls: dict[str, Any] | None = None,
    local_user: dict[str, Any] | None = None,
    profile: dict[str, Any] | Exception | None = None,
) -> TestClient:
    app = FastAPI()
    calls = calls if calls is not None else {}
    calls.setdefault("selects", [])
    calls.setdefault("writes", [])
    calls.setdefault("account_lookups", [])
    calls.setdefault("logs", [])
    select_rows = select_rows if select_rows is not None else []
    write_rows = write_rows if write_rows is not None else []

    async def supabase_rest_select(table: str, params: dict[str, str]) -> list[dict[str, Any]]:
        calls["selects"].append((table, params))
        return select_rows.pop(0) if select_rows else []

    async def supabase_rest_write(method: str, table: str, **kwargs: Any) -> list[dict[str, Any]]:
        calls["writes"].append((method, table, kwargs))
        return write_rows.pop(0) if write_rows else []

    async def supabase_admin_has_user(email: str) -> bool:
        calls["account_lookups"].append(email)
        return has_account

    async def fetch_access_grants(_email: str) -> list[dict[str, Any]]:
        return grants or []

    async def fetch_supabase_user(_token: str | None) -> dict[str, Any] | None:
        if isinstance(fetch_user, Exception):
            raise fetch_user
        return fetch_user if isinstance(fetch_user, dict) else None

    async def resolve_viewer_from_email(_email: str) -> dict[str, Any]:
        return viewer or {"allowed": True}

    async def fetch_consent_status(_user_id: str, _email: str) -> dict[str, Any]:
        return {"satisfied": True, "enforced": True, "outstanding": []}

    async def fetch_profile(user_id: str) -> dict[str, Any]:
        calls["profile_user_id"] = user_id
        if isinstance(profile, Exception):
            raise profile
        return profile or {"user_id": user_id, "display_name": ""}

    deps = GatewayAuthDependencies(
        auth_enabled=lambda: enabled,
        supabase_url="https://supabase.test",
        supabase_anon_key="anon-key",
        support_email="support@example.com",
        super_admin_emails=super_admin_emails or set(),
        normalize_email=lambda email: (email or "").strip().lower(),
        supabase_rest_select=supabase_rest_select,
        supabase_rest_write=supabase_rest_write,
        supabase_admin_has_user=supabase_admin_has_user,
        fetch_access_grants=fetch_access_grants,
        is_grant_active=lambda _grant: True,
        parse_datetime=lambda _value: None,
        now_utc=lambda: datetime(2026, 5, 14, tzinfo=timezone.utc),
        build_locked_viewer=lambda *args, **kwargs: {"allowed": False, **kwargs},
        bearer_token_from_request=lambda request: request.headers.get("authorization", "").replace("Bearer ", "") or None,
        fetch_supabase_user=fetch_supabase_user,
        resolve_viewer_from_email=resolve_viewer_from_email,
        fetch_consent_status=fetch_consent_status,
        gateway_log=lambda *args, **kwargs: calls["logs"].append((args, kwargs)),
        local_dev_user=lambda _request: local_user,
        build_self_serve_viewer=lambda email: {
            "email": email,
            "role": "basic",
            "effectiveRole": "basic",
            "allowed": True,
        },
        fetch_profile=fetch_profile if profile is not None else None,
    )
    register_gateway_auth_routes(app, lambda: deps)
    return TestClient(app)


def test_auth_config_route_returns_public_supabase_config() -> None:
    client = _client_for()

    response = client.get("/auth/config")

    assert response.status_code == 200
    assert response.json() == {
        "authEnabled": True,
        "localDevAuth": False,
        "supabaseUrl": "https://supabase.test",
        "supabaseAnonKey": "anon-key",
        "supportEmail": "support@example.com",
    }


def test_local_dev_config_and_bootstrap_do_not_call_supabase() -> None:
    calls: dict[str, Any] = {}
    client = _client_for(
        calls=calls,
        fetch_user=AssertionError("Supabase must not be called"),
        local_user={"id": "00000000-0000-4000-8000-000000000001", "email": "local-dev@localhost"},
    )

    config = client.get("/auth/config")
    bootstrap = client.get("/auth/bootstrap", headers={"Authorization": "Bearer local-dev"})

    assert config.status_code == 200
    assert config.json()["localDevAuth"] is True
    assert bootstrap.status_code == 200
    assert bootstrap.json()["authenticated"] is True
    assert bootstrap.json()["viewer"]["allowed"] is True
    assert bootstrap.json()["consent"]["enforced"] is False


def test_auth_lookup_route_uses_grants_and_alias_path() -> None:
    calls: dict[str, Any] = {}
    client = _client_for(
        grants=[{"role": "admin", "expires_at": "2026-05-15T00:00:00+00:00"}],
        calls=calls,
    )

    response = client.get("/api/auth/email-status", params={"email": " User@Example.com "})

    assert response.status_code == 200
    assert response.json() == {
        "email": "user@example.com",
        "hasGrant": True,
        "hasAccount": True,
        "role": "admin",
        "grantExpiresAt": "2026-05-15T00:00:00+00:00",
        "recommendedFlow": "sign_in",
    }
    assert calls["account_lookups"] == ["user@example.com"]


def test_auth_lookup_sends_a_brand_new_email_to_signup_not_a_waitlist() -> None:
    """Signup is open: no grant is a new customer, not a rejection."""
    calls: dict[str, Any] = {}
    client = _client_for(grants=[], has_account=False, calls=calls)

    response = client.get("/auth/lookup", params={"email": "newcomer@example.com"})

    assert response.status_code == 200
    assert response.json() == {
        "email": "newcomer@example.com",
        "hasGrant": False,
        "hasAccount": False,
        "role": None,
        "grantExpiresAt": None,
        "recommendedFlow": "sign_up",
    }
    # The account probe must run even without a grant — it is what decides
    # between the sign-in and create-account forms.
    assert calls["account_lookups"] == ["newcomer@example.com"]


def test_auth_lookup_returns_sign_in_for_an_ungranted_email_that_already_signed_up() -> None:
    client = _client_for(grants=[], has_account=True)

    payload = client.get("/auth/lookup", params={"email": "returning@example.com"}).json()

    assert payload["hasGrant"] is False
    assert payload["recommendedFlow"] == "sign_in"


def test_trial_invite_redeem_updates_token_and_reports_account_status() -> None:
    calls: dict[str, Any] = {}
    client = _client_for(
        select_rows=[
            [{"id": "invite-a", "access_grant_id": "grant-a", "email": "user@example.com"}],
            [{"id": "grant-a", "role": "trial", "expires_at": "2026-05-15T00:00:00+00:00"}],
        ],
        write_rows=[[{"id": "invite-a"}]],
        has_account=False,
        calls=calls,
    )

    response = client.post(
        "/auth/trial-invite/redeem",
        json={"email": "User@Example.com", "token": "token-a"},
    )

    assert response.status_code == 200
    assert response.json()["hasAccount"] is False
    assert response.json()["grantExpiresAt"] == "2026-05-15T00:00:00+00:00"
    assert calls["selects"][0][0] == "trial_invite_tokens"
    assert calls["selects"][1] == (
        "access_grants",
        {
            "select": "id,email,role,permissions,expires_at,granted_by_email,note,revoked_at,created_at",
            "id": "eq.grant-a",
            "email": "eq.user@example.com",
            "role": "eq.trial",
            "revoked_at": "is.null",
            "limit": "1",
        },
    )
    assert calls["writes"][0][0:2] == ("PATCH", "trial_invite_tokens")
    assert calls["account_lookups"] == ["user@example.com"]


def test_auth_bootstrap_returns_authenticated_viewer() -> None:
    client = _client_for(fetch_user={"email": "user@example.com"}, viewer={"allowed": True, "role": "admin"})

    response = client.get("/auth/bootstrap", headers={"authorization": "Bearer token-a"})

    assert response.status_code == 200
    assert response.json() == {
        "authenticated": True,
        "viewer": {"allowed": True, "role": "admin"},
        "consent": {"satisfied": True, "enforced": True, "outstanding": []},
        "supportEmail": "support@example.com",
    }


def test_auth_bootstrap_surfaces_transient_auth_as_retryable_503() -> None:
    client = _client_for(fetch_user=SupabaseAuthTransientError("timeout"))

    response = client.get("/auth/bootstrap", headers={"authorization": "Bearer token-a"})

    assert response.status_code == 503
    assert response.headers["retry-after"] == "2"


def test_bootstrap_keeps_authenticated_identity_when_profile_read_fails(monkeypatch) -> None:
    async def no_grant(_user_id: str) -> None:
        return None

    monkeypatch.setattr("core.economy.grant_signup_bonus", no_grant)
    calls: dict[str, Any] = {}
    client = _client_for(
        fetch_user={"id": "owner-a", "email": "user@example.com"},
        profile=HTTPException(status_code=503, detail="private upstream evidence"),
        calls=calls,
    )

    response = client.get("/auth/bootstrap", headers={"authorization": "Bearer token-a"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["authenticated"] is True
    assert payload["userId"] == "owner-a"
    assert payload["profileStatus"] == "unavailable"
    assert "profile" not in payload
    assert calls["profile_user_id"] == "owner-a"
    assert "private upstream evidence" not in str(calls["logs"])


def test_bootstrap_reads_profile_by_authenticated_id(monkeypatch) -> None:
    async def no_grant(_user_id: str) -> None:
        return None

    monkeypatch.setattr("core.economy.grant_signup_bonus", no_grant)
    calls: dict[str, Any] = {}
    client = _client_for(
        fetch_user={"id": "owner-b", "email": "user@example.com"},
        profile={"user_id": "owner-b", "display_name": "Saved name"},
        calls=calls,
    )

    payload = client.get("/auth/bootstrap", headers={"authorization": "Bearer token-b"}).json()

    assert payload["userId"] == "owner-b"
    assert payload["profileStatus"] == "available"
    assert payload["profile"]["display_name"] == "Saved name"
    assert calls["profile_user_id"] == "owner-b"
