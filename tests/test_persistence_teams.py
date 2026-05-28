import asyncio

from persistence.projects import MORPHEUSWIRE_PROJECTS_TABLE, USER_PROJECTS_TABLE
from persistence.teams import (
    MORPHEUSWIRE_TEAM_MEMBERS_TABLE,
    MORPHEUSWIRE_TEAMS_TABLE,
    TEAM_MEMBER_COLUMNS,
    Teams,
    normalize_team_role,
    stable_team_slug,
)
from persistence import SupabasePersistence, SupabaseSettings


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


def test_stable_team_slug_normalizes_human_names():
    assert stable_team_slug("  The Studio Team!! ") == "the-studio-team"
    assert stable_team_slug("!!!", fallback="team-user123") == "team-user123"
    assert normalize_team_role("Owner") == "owner"
    assert normalize_team_role("operator") == "member"


def test_create_team_upserts_team_and_owner_membership():
    client = _client()
    calls = []

    async def fake_upsert(table, payload, *, on_conflict):
        calls.append((table, payload, on_conflict))
        if table == MORPHEUSWIRE_TEAMS_TABLE:
            return [{**payload, "id": "team_1"}]
        return [payload]

    client.upsert_rows = fake_upsert

    result = asyncio.run(
        client.create_team(
            owner_user_id="user_123456789",
            name="The Studio Team",
            tier="Operator",
            billing_email=" billing@example.com ",
        )
    )

    assert isinstance(client, Teams)
    assert result["id"] == "team_1"
    team_table, team_payload, team_conflict = calls[0]
    member_table, member_payload, member_conflict = calls[1]
    assert team_table == MORPHEUSWIRE_TEAMS_TABLE
    assert team_conflict == "slug"
    assert team_payload["slug"] == "the-studio-team"
    assert team_payload["tier"] == "free"
    assert team_payload["billing_email"] == "billing@example.com"
    assert member_table == MORPHEUSWIRE_TEAM_MEMBERS_TABLE
    assert member_conflict == "team_id,user_id"
    assert member_payload == {"team_id": "team_1", "user_id": "user_123456789", "role": "owner"}


def test_fetch_team_member_builds_membership_filters():
    client = _client()
    captured = []

    async def fake_select(table, *, filters, columns="*"):
        captured.append((table, filters, columns))
        return [{"team_id": "team_1", "user_id": "user_1", "role": "admin"}]

    client.select_rows = fake_select

    result = asyncio.run(client.fetch_team_member(team_id="team_1", user_id="user_1"))

    table, filters, columns = captured[0]
    assert result["role"] == "admin"
    assert table == MORPHEUSWIRE_TEAM_MEMBERS_TABLE
    assert filters == {"team_id": "eq.team_1", "user_id": "eq.user_1", "limit": "1"}
    assert columns == TEAM_MEMBER_COLUMNS


def test_owner_team_id_for_user_reads_membership_team_id():
    client = _client()
    captured = []

    async def fake_select(table, *, filters, columns="*"):
        captured.append((table, filters, columns))
        return [{"team_id": "team_1"}]

    client.select_rows = fake_select

    result = asyncio.run(client.owner_team_id_for_user("user_1"))

    table, filters, columns = captured[0]
    assert result == "team_1"
    assert table == MORPHEUSWIRE_TEAM_MEMBERS_TABLE
    assert filters == {"user_id": "eq.user_1", "limit": "1"}
    assert columns == "team_id"


def test_team_id_for_project_falls_back_to_owner_membership():
    client = _client()
    calls = []

    async def fake_select(table, *, filters, columns="*"):
        calls.append((table, filters, columns))
        if table == MORPHEUSWIRE_PROJECTS_TABLE and columns == "team_id":
            return []
        if table == USER_PROJECTS_TABLE and columns == "team_id":
            return [{"team_id": None}]
        if table == USER_PROJECTS_TABLE and columns == "owner_user_id":
            return [{"owner_user_id": "user_1"}]
        if table == MORPHEUSWIRE_TEAM_MEMBERS_TABLE:
            return [{"team_id": "team_1"}]
        return []

    client.select_rows = fake_select

    result = asyncio.run(client.team_id_for_project("project_1"))

    assert result == "team_1"
    assert calls[-1] == (
        MORPHEUSWIRE_TEAM_MEMBERS_TABLE,
        {"user_id": "eq.user_1", "limit": "1"},
        "team_id",
    )


def test_attach_project_to_team_upserts_morpheuswire_project_team_id():
    client = _client()
    captured = []

    async def fake_upsert(table, payload, *, on_conflict):
        captured.append((table, payload, on_conflict))
        return [payload]

    client.upsert_rows = fake_upsert

    result = asyncio.run(client.attach_project_to_team(team_id="team_1", project_id="project_1"))

    table, payload, on_conflict = captured[0]
    assert result == {"id": "project_1", "team_id": "team_1"}
    assert table == MORPHEUSWIRE_PROJECTS_TABLE
    assert payload == {"id": "project_1", "team_id": "team_1"}
    assert on_conflict == "id"
