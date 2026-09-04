from __future__ import annotations

import logging
import re
from typing import Any

from persistence.grants import Grants
from persistence.projects import MORPHEUSWIRE_PROJECTS_TABLE, USER_PROJECTS_TABLE

MORPHEUSWIRE_TEAMS_TABLE = "morpheuswire_teams"
MORPHEUSWIRE_TEAM_MEMBERS_TABLE = "morpheuswire_team_members"

TEAM_COLUMNS = "id,slug,name,tier,owner_user_id,billing_email,metadata,created_at,updated_at"
TEAM_MEMBER_COLUMNS = "team_id,user_id,role,created_at,updated_at"
TEAM_ROLES = frozenset({"owner", "admin", "member", "viewer"})
LOGGER = logging.getLogger(__name__)


def stable_team_slug(value: str, *, fallback: str = "team") -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower())
    normalized = re.sub(r"-+", "-", normalized).strip("-")
    return normalized or fallback


def normalize_team_role(value: str | None) -> str:
    role = str(value or "member").strip().lower()
    return role if role in TEAM_ROLES else "member"


class TeamSlugTakenError(RuntimeError):
    """The requested team slug already belongs to another team."""


class Teams(Grants):
    async def fetch_team(self, team_id: str) -> dict[str, Any] | None:
        team_id_clean = str(team_id or "").strip()
        if not team_id_clean:
            return None
        rows = await self.select_rows(
            MORPHEUSWIRE_TEAMS_TABLE,
            filters={"id": f"eq.{team_id_clean}", "limit": "1"},
            columns=TEAM_COLUMNS,
        )
        return rows[0] if rows else None

    async def list_teams(self, *, owner_user_id: str | None = None) -> list[dict[str, Any]]:
        filters: dict[str, str] = {"order": "created_at.asc"}
        owner_clean = str(owner_user_id or "").strip()
        if owner_clean:
            filters["owner_user_id"] = f"eq.{owner_clean}"
        return await self.select_rows(
            MORPHEUSWIRE_TEAMS_TABLE,
            filters=filters,
            columns=TEAM_COLUMNS,
        )

    async def create_team(
        self,
        *,
        owner_user_id: str,
        name: str,
        slug: str | None = None,
        tier: str = "free",
        billing_email: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        owner_clean = str(owner_user_id or "").strip()
        name_clean = str(name or "").strip()
        if not owner_clean or not name_clean:
            return None
        tier_clean = str(tier or "free").strip().lower()
        if tier_clean not in {"free", "pro", "team", "enterprise"}:
            tier_clean = "free"
        team_payload = {
            "slug": stable_team_slug(slug or name_clean, fallback=f"team-{owner_clean[:8]}"),
            "name": name_clean,
            "tier": tier_clean,
            "owner_user_id": owner_clean,
            "billing_email": str(billing_email or "").strip() or None,
            "metadata": metadata or {},
        }
        # A plain insert. This used to be an upsert on the globally unique
        # ``slug``: a second user creating "Studio" rewrote the existing
        # team's owner, name, tier and billing email and then added
        # themselves as owner (2026-09-04 Production Audit, D-6). A taken
        # slug is now a conflict the caller reports, never a takeover.
        try:
            response = await self._request(
                "POST",
                f"/rest/v1/{MORPHEUSWIRE_TEAMS_TABLE}",
                headers=self._headers({"Prefer": "return=representation"}),
                json=team_payload,
            )
        except RuntimeError as exc:
            detail = str(exc)
            if "409" in detail or "23505" in detail or "duplicate key" in detail.lower():
                raise TeamSlugTakenError(
                    f"team slug already exists: {team_payload['slug']}"
                ) from exc
            raise
        data = response.json()
        rows = data if isinstance(data, list) else [data]
        team = rows[0] if rows else team_payload
        team_id = str(team.get("id") or "").strip()
        if team_id:
            try:
                await self.upsert_team_member(
                    team_id=team_id,
                    user_id=owner_clean,
                    role="owner",
                )
            except RuntimeError as exc:
                LOGGER.warning("team_ownership_insert_failed team=%s err=%s", team_id, exc)
        return team

    async def update_team(self, team_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        team_id_clean = str(team_id or "").strip()
        if not team_id_clean or not patch:
            return None
        response = await self._request(
            "PATCH",
            f"/rest/v1/{MORPHEUSWIRE_TEAMS_TABLE}",
            params={"id": f"eq.{team_id_clean}"},
            headers=self._headers({"Prefer": "return=representation"}),
            json=patch,
        )
        data = response.json()
        return data[0] if isinstance(data, list) and data else None

    async def upsert_team_member(
        self,
        *,
        team_id: str,
        user_id: str,
        role: str = "member",
    ) -> dict[str, Any] | None:
        team_id_clean = str(team_id or "").strip()
        user_id_clean = str(user_id or "").strip()
        if not team_id_clean or not user_id_clean:
            return None
        payload = {
            "team_id": team_id_clean,
            "user_id": user_id_clean,
            "role": normalize_team_role(role),
        }
        rows = await self.upsert_rows(
            MORPHEUSWIRE_TEAM_MEMBERS_TABLE,
            payload,
            on_conflict="team_id,user_id",
        )
        return rows[0] if rows else payload

    async def fetch_team_member(self, *, team_id: str, user_id: str) -> dict[str, Any] | None:
        team_id_clean = str(team_id or "").strip()
        user_id_clean = str(user_id or "").strip()
        if not team_id_clean or not user_id_clean:
            return None
        rows = await self.select_rows(
            MORPHEUSWIRE_TEAM_MEMBERS_TABLE,
            filters={
                "team_id": f"eq.{team_id_clean}",
                "user_id": f"eq.{user_id_clean}",
                "limit": "1",
            },
            columns=TEAM_MEMBER_COLUMNS,
        )
        return rows[0] if rows else None

    async def list_team_members(self, team_id: str) -> list[dict[str, Any]]:
        team_id_clean = str(team_id or "").strip()
        if not team_id_clean:
            return []
        return await self.select_rows(
            MORPHEUSWIRE_TEAM_MEMBERS_TABLE,
            filters={"team_id": f"eq.{team_id_clean}", "order": "created_at.asc"},
            columns=TEAM_MEMBER_COLUMNS,
        )

    async def owner_team_id_for_user(self, user_id: str) -> str | None:
        user_id_clean = str(user_id or "").strip()
        if not user_id_clean:
            return None
        rows = await self.select_rows(
            MORPHEUSWIRE_TEAM_MEMBERS_TABLE,
            filters={
                "user_id": f"eq.{user_id_clean}",
                "limit": "1",
            },
            columns="team_id",
        )
        if not rows:
            return None
        return str(rows[0].get("team_id") or "").strip() or None

    async def team_id_for_project(self, project_id: str) -> str | None:
        project_id_clean = str(project_id or "").strip()
        if not project_id_clean:
            return None

        for table in (MORPHEUSWIRE_PROJECTS_TABLE, USER_PROJECTS_TABLE):
            try:
                rows = await self.select_rows(
                    table,
                    filters={"id": f"eq.{project_id_clean}", "limit": "1"},
                    columns="team_id",
                )
            except Exception:
                rows = []
            if rows:
                team_id = str(rows[0].get("team_id") or "").strip()
                if team_id:
                    return team_id

        try:
            owner_rows = await self.select_rows(
                USER_PROJECTS_TABLE,
                filters={"id": f"eq.{project_id_clean}", "limit": "1"},
                columns="owner_user_id",
            )
        except Exception:
            owner_rows = []
        owner_user_id = str((owner_rows[0] if owner_rows else {}).get("owner_user_id") or "").strip()
        if not owner_user_id:
            return None
        return await self.owner_team_id_for_user(owner_user_id)

    async def attach_project_to_team(self, *, team_id: str, project_id: str) -> dict[str, Any] | None:
        team_id_clean = str(team_id or "").strip()
        project_id_clean = str(project_id or "").strip()
        if not team_id_clean or not project_id_clean:
            return None
        rows = await self.upsert_rows(
            MORPHEUSWIRE_PROJECTS_TABLE,
            {"id": project_id_clean, "team_id": team_id_clean},
            on_conflict="id",
        )
        return rows[0] if rows else None


__all__ = [
    "MORPHEUSWIRE_TEAMS_TABLE",
    "MORPHEUSWIRE_TEAM_MEMBERS_TABLE",
    "TEAM_COLUMNS",
    "TEAM_MEMBER_COLUMNS",
    "TEAM_ROLES",
    "Teams",
    "normalize_team_role",
    "stable_team_slug",
]
