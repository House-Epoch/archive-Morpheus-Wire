import asyncio

from persistence.alpha import (
    ALPHA_FEEDBACK_TABLE,
    BETA_SIGNUPS_TABLE,
    CONTACT_REQUESTS_TABLE,
    Alpha,
    normalize_public_email,
    normalize_request_status,
)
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


def test_alpha_normalizers_clean_public_values():
    assert normalize_public_email(" User@Example.COM ") == "user@example.com"
    assert normalize_request_status("Resolved") == "resolved"
    assert normalize_request_status("invalid") == "new"


def test_whitelist_access_state_uses_access_grants():
    client = _client()

    async def fake_fetch_access_grants(email):
        assert email == "user@example.com"
        return [{"role": "member", "permissions": ["view_directory"]}]

    client.fetch_access_grants = fake_fetch_access_grants

    state = asyncio.run(client.whitelist_access_state(" User@Example.COM "))

    assert isinstance(client, Alpha)
    assert state["whitelisted"] is True
    assert state["role"] == "member"
    assert state["permissions"] == ["view_directory"]
    assert state["locked_reason"] is None


def test_create_contact_request_upserts_expected_payload():
    client = _client()
    captured = []

    async def fake_upsert(table, payload, *, on_conflict):
        captured.append((table, payload, on_conflict))
        return [{**payload, "id": "contact_1"}]

    client.upsert_rows = fake_upsert

    result = asyncio.run(
        client.create_contact_request(
            email=" Visitor@Example.COM ",
            name="Visitor",
            company="Studio",
            message="Please contact me",
            viewer_role="producer",
            status="unknown",
        )
    )

    table, payload, on_conflict = captured[0]
    assert result["id"] == "contact_1"
    assert table == CONTACT_REQUESTS_TABLE
    assert on_conflict == "id"
    assert payload["requester_email"] == "visitor@example.com"
    assert payload["message"] == "Please contact me"
    assert payload["status"] == "new"


def test_create_beta_signup_upserts_expected_payload():
    client = _client()
    captured = []

    async def fake_upsert(table, payload, *, on_conflict):
        captured.append((table, payload, on_conflict))
        return [payload]

    client.upsert_rows = fake_upsert

    result = asyncio.run(
        client.create_beta_signup(
            email=" Beta@Example.COM ",
            name="Beta User",
            interest="Testing",
            source_role="writer",
        )
    )

    table, payload, on_conflict = captured[0]
    assert result == payload
    assert table == BETA_SIGNUPS_TABLE
    assert on_conflict == "id"
    assert payload["requester_email"] == "beta@example.com"
    assert payload["interest"] == "Testing"
    assert payload["source_role"] == "writer"


def test_list_contact_requests_builds_filters():
    client = _client()
    captured = []

    async def fake_select(table, *, filters, columns="*"):
        captured.append((table, filters, columns))
        return [{"id": "contact_1"}]

    client.select_rows = fake_select

    rows = asyncio.run(client.list_contact_requests(status="reviewed", limit=5, offset=2))

    table, filters, _columns = captured[0]
    assert rows == [{"id": "contact_1"}]
    assert table == CONTACT_REQUESTS_TABLE
    assert filters["status"] == "eq.reviewed"
    assert filters["limit"] == "5"
    assert filters["offset"] == "2"


def test_create_and_resolve_alpha_feedback():
    client = _client()
    upserts = []
    patches = []

    class FakeResponse:
        def json(self):
            return [{"id": "feedback_1", "resolved_by": "user_1"}]

    async def fake_upsert(table, payload, *, on_conflict):
        upserts.append((table, payload, on_conflict))
        return [{**payload, "id": "feedback_1"}]

    async def fake_request(method, path, **kwargs):
        patches.append((method, path, kwargs))
        return FakeResponse()

    client.upsert_rows = fake_upsert
    client._request = fake_request

    created = asyncio.run(
        client.create_alpha_feedback(
            note="Something is off",
            user_id="user_1",
            user_email=" Tester@Example.COM ",
            project_id="project_1",
            severity="urgent",
        )
    )
    resolved = asyncio.run(
        client.resolve_alpha_feedback(
            "feedback_1",
            resolved_by="user_1",
            resolved_note="tracked",
        )
    )

    table, payload, on_conflict = upserts[0]
    method, path, kwargs = patches[0]
    assert created["id"] == "feedback_1"
    assert resolved == {"id": "feedback_1", "resolved_by": "user_1"}
    assert table == ALPHA_FEEDBACK_TABLE
    assert on_conflict == "id"
    assert payload["user_email"] == "tester@example.com"
    assert payload["severity"] == "suggestion"
    assert method == "PATCH"
    assert path == f"/rest/v1/{ALPHA_FEEDBACK_TABLE}"
    assert kwargs["params"] == {"id": "eq.feedback_1"}
    assert kwargs["json"]["resolved_by"] == "user_1"
    assert kwargs["json"]["resolved_note"] == "tracked"
