import asyncio
from datetime import datetime, timedelta, timezone

from persistence.grants import ACCESS_GRANTS_TABLE, Grants, is_grant_active, normalize_email
from supabase_persistence import SupabasePersistence, SupabaseSettings


def _client() -> SupabasePersistence:
    return SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="assets",
            export_bucket="exports",
            signed_url_ttl_seconds=3600,
        )
    )


def test_is_grant_active_filters_revoked_and_expired():
    now = datetime(2026, 1, 2, tzinfo=timezone.utc)
    assert is_grant_active({"expires_at": None}, now=now)
    assert not is_grant_active({"revoked_at": "2026-01-01T00:00:00Z"}, now=now)
    assert not is_grant_active({"expires_at": "2026-01-01T00:00:00Z"}, now=now)
    assert is_grant_active({"expires_at": "2026-01-03T00:00:00Z"}, now=now)


def test_fetch_access_grants_normalizes_email_and_filters_active():
    client = _client()
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    captured = []

    async def fake_select(table, *, filters, columns="*"):
        captured.append((table, filters, columns))
        return [
            {"email": "user@example.com", "expires_at": future},
            {"email": "user@example.com", "expires_at": past},
            {"email": "user@example.com", "revoked_at": future},
        ]

    client.select_rows = fake_select

    grants = asyncio.run(client.fetch_access_grants(" User@Example.COM "))

    assert isinstance(client, Grants)
    assert normalize_email(" User@Example.COM ") == "user@example.com"
    table, filters, _columns = captured[0]
    assert table == ACCESS_GRANTS_TABLE
    assert filters["email"] == "eq.user@example.com"
    assert len(grants) == 1


def test_upsert_access_grant_writes_expected_payload():
    client = _client()
    captured = []

    async def fake_upsert(table, payload, *, on_conflict):
        captured.append((table, payload, on_conflict))
        return [payload]

    client.upsert_rows = fake_upsert

    result = asyncio.run(
        client.upsert_access_grant(
            email="User@Example.COM",
            role="Member",
            permissions=["view_directory"],
            granted_by_email="Admin@Example.COM",
        )
    )

    table, payload, on_conflict = captured[0]
    assert table == ACCESS_GRANTS_TABLE
    assert on_conflict == "email,role"
    assert payload["email"] == "user@example.com"
    assert payload["role"] == "member"
    assert payload["granted_by_email"] == "admin@example.com"
    assert result == payload


def test_revoke_access_grant_patches_revoked_at():
    client = _client()
    calls = []

    class FakeResponse:
        def json(self):
            return [{"id": "grant_1"}]

    async def fake_request(method, path, **kwargs):
        calls.append((method, path, kwargs))
        return FakeResponse()

    client._request = fake_request

    result = asyncio.run(client.revoke_access_grant("grant_1", role="trial"))

    method, path, kwargs = calls[0]
    assert result == {"id": "grant_1"}
    assert method == "PATCH"
    assert path == f"/rest/v1/{ACCESS_GRANTS_TABLE}"
    assert kwargs["params"] == {"id": "eq.grant_1", "role": "eq.trial"}
    assert "revoked_at" in kwargs["json"]
