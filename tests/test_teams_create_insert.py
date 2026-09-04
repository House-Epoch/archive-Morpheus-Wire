"""Creating a team is an insert; a taken slug is a conflict, never a takeover.

2026-09-04 Production Audit, D-6: ``create_team`` upserted on the globally
unique ``slug``, so a second user creating "Studio" rewrote the existing
team's owner, name, tier and billing email and added themselves as owner.
"""
from __future__ import annotations

from typing import Any

import pytest

from persistence import teams as teams_persistence


class _Response:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def json(self) -> Any:
        return self._rows


class _Store(teams_persistence.Teams):
    def __init__(self, *, conflict: bool = False) -> None:  # noqa: D401 - no network client
        self.conflict = conflict
        self.posts: list[tuple[str, dict[str, Any]]] = []
        self.members: list[dict[str, Any]] = []
        self.upserts: list[Any] = []

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:  # type: ignore[override]
        return dict(extra or {})

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:  # type: ignore[override]
        self.posts.append((path, dict(kwargs.get("json") or {})))
        if self.conflict:
            raise RuntimeError("Supabase request failed: POST /rest/v1/morpheuswire_teams -> 409 duplicate key value violates unique constraint")
        body = dict(kwargs.get("json") or {})
        return _Response([{"id": "team-1", **body}])

    async def upsert_rows(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:  # type: ignore[override]
        self.upserts.append((args, kwargs))
        raise AssertionError("create_team must not upsert the team row")

    async def upsert_team_member(self, *, team_id: str, user_id: str, role: str) -> dict[str, Any]:  # type: ignore[override]
        self.members.append({"team_id": team_id, "user_id": user_id, "role": role})
        return self.members[-1]


async def test_create_team_inserts_and_adds_the_owner() -> None:
    store = _Store()

    team = await store.create_team(owner_user_id="user-a", name="Studio", slug="studio", tier="pro")

    assert team is not None and team["id"] == "team-1"
    assert store.upserts == []
    path, body = store.posts[0]
    assert path.endswith("/morpheuswire_teams")
    assert body["owner_user_id"] == "user-a"
    assert store.members == [{"team_id": "team-1", "user_id": "user-a", "role": "owner"}]


async def test_create_team_with_a_taken_slug_is_a_conflict_not_a_takeover() -> None:
    store = _Store(conflict=True)

    with pytest.raises(teams_persistence.TeamSlugTakenError):
        await store.create_team(owner_user_id="user-b", name="Studio", slug="studio")

    assert store.members == []
