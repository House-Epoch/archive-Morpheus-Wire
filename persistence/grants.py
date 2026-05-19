from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from persistence.pipeline_reports import PipelineReports

ACCESS_GRANTS_TABLE = "access_grants"
TRIAL_INVITE_TOKENS_TABLE = "trial_invite_tokens"

ACCESS_GRANT_COLUMNS = (
    "id,email,role,permissions,expires_at,granted_by_email,note,"
    "revoked_at,created_at,updated_at"
)


def normalize_email(value: str | None) -> str:
    return str(value or "").strip().lower()


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def is_grant_active(grant: dict[str, Any], *, now: datetime | None = None) -> bool:
    if grant.get("revoked_at"):
        return False
    expires_at = _parse_datetime(grant.get("expires_at"))
    return expires_at is None or expires_at > (now or datetime.now(timezone.utc))


class Grants(PipelineReports):
    async def fetch_access_grants(self, email: str) -> list[dict[str, Any]]:
        normalized = normalize_email(email)
        if not normalized:
            return []
        grants = await self.select_rows(
            ACCESS_GRANTS_TABLE,
            filters={
                "email": f"eq.{normalized}",
                "revoked_at": "is.null",
                "order": "created_at.desc",
            },
            columns=ACCESS_GRANT_COLUMNS,
        )
        return [grant for grant in grants if is_grant_active(grant)]

    async def fetch_latest_expired_trial_grant(self, email: str) -> dict[str, Any] | None:
        normalized = normalize_email(email)
        if not normalized:
            return None
        grants = await self.select_rows(
            ACCESS_GRANTS_TABLE,
            filters={
                "email": f"eq.{normalized}",
                "role": "eq.trial",
                "revoked_at": "is.null",
                "order": "created_at.desc",
                "limit": "1",
            },
            columns=ACCESS_GRANT_COLUMNS,
        )
        if not grants:
            return None
        grant = grants[0]
        expires_at = _parse_datetime(grant.get("expires_at"))
        if expires_at and expires_at <= datetime.now(timezone.utc):
            return grant
        return None

    async def list_access_grants(
        self,
        *,
        role: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        filters: dict[str, str] = {
            "order": "created_at.desc",
            "limit": str(max(1, min(int(limit or 200), 500))),
            "offset": str(max(0, int(offset or 0))),
        }
        if role:
            filters["role"] = f"eq.{str(role).strip().lower()}"
        return await self.select_rows(
            ACCESS_GRANTS_TABLE,
            filters=filters,
            columns=ACCESS_GRANT_COLUMNS,
        )

    async def upsert_access_grant(
        self,
        *,
        email: str,
        role: str,
        permissions: list[str],
        expires_at: str | None = None,
        granted_by_email: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any] | None:
        normalized = normalize_email(email)
        role_clean = str(role or "").strip().lower()
        if not normalized or not role_clean:
            return None
        payload = {
            "email": normalized,
            "role": role_clean,
            "permissions": permissions,
            "expires_at": expires_at,
            "granted_by_email": normalize_email(granted_by_email) or None,
            "note": str(note or "").strip() or None,
            "revoked_at": None,
        }
        rows = await self.upsert_rows(
            ACCESS_GRANTS_TABLE,
            payload,
            on_conflict="email,role",
        )
        return rows[0] if rows else payload

    async def update_access_grant(
        self,
        grant_id: str,
        patch: dict[str, Any],
    ) -> dict[str, Any] | None:
        grant_id_clean = str(grant_id or "").strip()
        if not grant_id_clean or not patch:
            return None
        response = await self._request(
            "PATCH",
            f"/rest/v1/{ACCESS_GRANTS_TABLE}",
            params={"id": f"eq.{grant_id_clean}"},
            headers=self._headers({"Prefer": "return=representation"}),
            json=patch,
        )
        data = response.json()
        return data[0] if isinstance(data, list) and data else None

    async def revoke_access_grant(
        self,
        grant_id: str,
        *,
        role: str | None = None,
    ) -> dict[str, Any] | None:
        grant_id_clean = str(grant_id or "").strip()
        if not grant_id_clean:
            return None
        params = {"id": f"eq.{grant_id_clean}"}
        if role:
            params["role"] = f"eq.{str(role).strip().lower()}"
        response = await self._request(
            "PATCH",
            f"/rest/v1/{ACCESS_GRANTS_TABLE}",
            params=params,
            headers=self._headers({"Prefer": "return=representation"}),
            json={"revoked_at": datetime.now(timezone.utc).isoformat()},
        )
        data = response.json()
        return data[0] if isinstance(data, list) and data else None


__all__ = [
    "ACCESS_GRANTS_TABLE",
    "TRIAL_INVITE_TOKENS_TABLE",
    "ACCESS_GRANT_COLUMNS",
    "Grants",
    "is_grant_active",
    "normalize_email",
]
