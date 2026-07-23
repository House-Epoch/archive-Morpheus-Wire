from __future__ import annotations

import asyncio
from typing import Any

import web.gateway_app as gateway


def test_mirror_project_writes_solo_user_without_team(monkeypatch) -> None:
    """Solo users (no team membership) must still get a morpheuswire_projects row.

    Skipping them left graph-snapshot upserts failing with FK 409.
    """
    writes: list[dict[str, Any]] = []

    async def fake_select(table: str, params: dict[str, str] | None = None, **kwargs: Any):
        assert table == "morpheuswire_team_members"
        return []

    async def fake_write(
        method: str,
        table: str,
        *,
        body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        prefer: str | None = None,
    ):
        writes.append(
            {
                "method": method,
                "table": table,
                "body": body,
                "params": params,
                "prefer": prefer,
            }
        )
        return []

    monkeypatch.setattr(gateway, "supabase_rest_select", fake_select)
    monkeypatch.setattr(gateway, "supabase_rest_write", fake_write)

    asyncio.run(
        gateway._mirror_project_to_admin_console(
            owner_user_id="aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
            project_id="solo_film",
            ulid="01HXSOLO",
            name="Solo Film",
            status="onboarding",
        )
    )

    assert len(writes) == 1
    write = writes[0]
    assert write["method"] == "POST"
    assert write["table"] == "morpheuswire_projects"
    assert write["body"]["id"] == "solo_film"
    assert write["body"]["owner_user_id"] == "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
    assert write["body"]["storage_prefix"] == (
        "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee/solo_film"
    )
    assert "team_id" not in write["body"]


def test_mirror_project_stamps_team_when_present(monkeypatch) -> None:
    writes: list[dict[str, Any]] = []

    async def fake_select(table: str, params: dict[str, str] | None = None, **kwargs: Any):
        return [{"team_id": "team-1"}]

    async def fake_write(
        method: str,
        table: str,
        *,
        body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        prefer: str | None = None,
    ):
        writes.append({"body": body})
        return []

    monkeypatch.setattr(gateway, "supabase_rest_select", fake_select)
    monkeypatch.setattr(gateway, "supabase_rest_write", fake_write)

    asyncio.run(
        gateway._mirror_project_to_admin_console(
            owner_user_id="aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
            project_id="teamed_film",
            name="Teamed Film",
            status="ready",
        )
    )

    assert writes[0]["body"]["team_id"] == "team-1"
