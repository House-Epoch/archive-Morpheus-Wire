from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from persistence.assets import Assets
from persistence.grants import normalize_email

CONTACT_REQUESTS_TABLE = "contact_requests"
BETA_SIGNUPS_TABLE = "beta_signups"
ALPHA_FEEDBACK_TABLE = "alpha_feedback"

CONTACT_REQUEST_COLUMNS = "id,requester_email,name,company,message,viewer_role,status,created_at"
BETA_SIGNUP_COLUMNS = "id,requester_email,name,company,interest,source_role,status,created_at"
ALPHA_FEEDBACK_COLUMNS = (
    "id,user_email,user_id,project_id,surface,severity,note,resolved_at,resolved_by,"
    "resolved_note,metadata,created_at,updated_at"
)

REQUEST_STATUSES = frozenset({"new", "open", "reviewed", "resolved", "archived"})
ALPHA_FEEDBACK_SEVERITIES = frozenset({"info", "suggestion", "bug", "blocker"})


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean_limit(value: int, *, default: int = 100, maximum: int = 500) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return min(max(1, parsed), maximum)


def _clean_offset(value: int) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def normalize_public_email(value: str) -> str:
    return normalize_email(value)


def normalize_request_status(value: str | None, *, default: str = "new") -> str:
    status = str(value or default).strip().lower()
    return status if status in REQUEST_STATUSES else default


def normalize_alpha_feedback_severity(value: str | None) -> str:
    severity = str(value or "suggestion").strip().lower()
    return severity if severity in ALPHA_FEEDBACK_SEVERITIES else "suggestion"


class Whitelist(Assets):
    async def is_email_whitelisted(self, email: str) -> bool:
        return bool(await self.fetch_access_grants(email))

    async def whitelist_access_state(self, email: str) -> dict[str, Any]:
        normalized = normalize_public_email(email)
        if not normalized:
            return {
                "email": "",
                "whitelisted": False,
                "role": "locked",
                "permissions": [],
                "locked_reason": "awaiting_whitelist",
            }
        grants = await self.fetch_access_grants(normalized)
        primary = grants[0] if grants else {}
        role = str(primary.get("role") or "locked")
        permissions = primary.get("permissions") if isinstance(primary.get("permissions"), list) else []
        return {
            "email": normalized,
            "whitelisted": bool(grants),
            "role": role,
            "permissions": permissions,
            "grants": grants,
            "locked_reason": None if grants else "awaiting_whitelist",
        }


class ContactRequests(Whitelist):
    async def create_contact_request(
        self,
        *,
        email: str,
        message: str,
        name: str | None = None,
        company: str | None = None,
        viewer_role: str | None = None,
        status: str = "new",
    ) -> dict[str, Any] | None:
        email_clean = normalize_public_email(email)
        message_clean = str(message or "").strip()
        if not email_clean or not message_clean:
            return None
        row = {
            "requester_email": email_clean,
            "name": str(name or "").strip() or None,
            "company": str(company or "").strip() or None,
            "message": message_clean,
            "viewer_role": str(viewer_role or "").strip() or None,
            "status": normalize_request_status(status),
        }
        rows = await self.upsert_rows(CONTACT_REQUESTS_TABLE, row, on_conflict="id")
        return rows[0] if rows else row

    async def list_contact_requests(
        self,
        *,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        filters: dict[str, str] = {
            "order": "created_at.desc",
            "limit": str(_clean_limit(limit)),
            "offset": str(_clean_offset(offset)),
        }
        if status:
            filters["status"] = f"eq.{normalize_request_status(status)}"
        return await self.select_rows(
            CONTACT_REQUESTS_TABLE,
            filters=filters,
            columns=CONTACT_REQUEST_COLUMNS,
        )

    async def update_contact_request_status(
        self,
        request_id: str,
        status: str = "reviewed",
    ) -> dict[str, Any] | None:
        request_id_clean = str(request_id or "").strip()
        if not request_id_clean:
            return None
        response = await self._request(
            "PATCH",
            f"/rest/v1/{CONTACT_REQUESTS_TABLE}",
            params={"id": f"eq.{request_id_clean}"},
            headers=self._headers({"Prefer": "return=representation"}),
            json={"status": normalize_request_status(status, default="reviewed")},
        )
        data = response.json()
        return data[0] if isinstance(data, list) and data else None


class BetaSignups(ContactRequests):
    async def create_beta_signup(
        self,
        *,
        email: str,
        name: str | None = None,
        company: str | None = None,
        interest: str | None = None,
        source_role: str | None = None,
        status: str = "new",
    ) -> dict[str, Any] | None:
        email_clean = normalize_public_email(email)
        if not email_clean:
            return None
        row = {
            "requester_email": email_clean,
            "name": str(name or "").strip() or None,
            "company": str(company or "").strip() or None,
            "interest": str(interest or "").strip() or None,
            "source_role": str(source_role or "").strip() or None,
            "status": normalize_request_status(status),
        }
        rows = await self.upsert_rows(BETA_SIGNUPS_TABLE, row, on_conflict="id")
        return rows[0] if rows else row

    async def list_beta_signups(
        self,
        *,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        filters: dict[str, str] = {
            "order": "created_at.desc",
            "limit": str(_clean_limit(limit)),
            "offset": str(_clean_offset(offset)),
        }
        if status:
            filters["status"] = f"eq.{normalize_request_status(status)}"
        return await self.select_rows(
            BETA_SIGNUPS_TABLE,
            filters=filters,
            columns=BETA_SIGNUP_COLUMNS,
        )

    async def update_beta_signup_status(
        self,
        request_id: str,
        status: str = "reviewed",
    ) -> dict[str, Any] | None:
        request_id_clean = str(request_id or "").strip()
        if not request_id_clean:
            return None
        response = await self._request(
            "PATCH",
            f"/rest/v1/{BETA_SIGNUPS_TABLE}",
            params={"id": f"eq.{request_id_clean}"},
            headers=self._headers({"Prefer": "return=representation"}),
            json={"status": normalize_request_status(status, default="reviewed")},
        )
        data = response.json()
        return data[0] if isinstance(data, list) and data else None


class AlphaFeedback(BetaSignups):
    async def create_alpha_feedback(
        self,
        *,
        note: str,
        user_id: str | None = None,
        user_email: str | None = None,
        project_id: str | None = None,
        surface: str | None = None,
        severity: str = "suggestion",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        note_clean = str(note or "").strip()
        if not note_clean:
            return None
        row = {
            "user_id": str(user_id or "").strip() or None,
            "user_email": normalize_public_email(user_email or "") or None,
            "project_id": str(project_id or "").strip() or None,
            "surface": str(surface or "").strip()[:120] or None,
            "severity": normalize_alpha_feedback_severity(severity),
            "note": note_clean,
            "metadata": metadata if isinstance(metadata, dict) else {},
        }
        rows = await self.upsert_rows(ALPHA_FEEDBACK_TABLE, row, on_conflict="id")
        return rows[0] if rows else row

    async def list_alpha_feedback(
        self,
        *,
        project_id: str | None = None,
        only_open: bool = True,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        filters: dict[str, str] = {
            "order": "created_at.desc",
            "limit": str(_clean_limit(limit, default=50, maximum=200)),
        }
        if project_id:
            filters["project_id"] = f"eq.{str(project_id).strip()}"
        if only_open:
            filters["resolved_at"] = "is.null"
        return await self.select_rows(
            ALPHA_FEEDBACK_TABLE,
            filters=filters,
            columns=ALPHA_FEEDBACK_COLUMNS,
        )

    async def resolve_alpha_feedback(
        self,
        feedback_id: str,
        *,
        resolved_by: str | None = None,
        resolved_note: str | None = None,
        reopen: bool = False,
    ) -> dict[str, Any] | None:
        feedback_id_clean = str(feedback_id or "").strip()
        if not feedback_id_clean:
            return None
        if reopen:
            patch: dict[str, Any] = {
                "resolved_at": None,
                "resolved_by": None,
                "resolved_note": None,
            }
        else:
            patch = {
                "resolved_at": _utc_now(),
                "resolved_by": str(resolved_by or "").strip() or None,
            }
            if resolved_note is not None:
                patch["resolved_note"] = str(resolved_note).strip() or None
        response = await self._request(
            "PATCH",
            f"/rest/v1/{ALPHA_FEEDBACK_TABLE}",
            params={"id": f"eq.{feedback_id_clean}"},
            headers=self._headers({"Prefer": "return=representation"}),
            json=patch,
        )
        data = response.json()
        return data[0] if isinstance(data, list) and data else None


class Alpha(AlphaFeedback):
    pass


__all__ = [
    "ALPHA_FEEDBACK_COLUMNS",
    "ALPHA_FEEDBACK_SEVERITIES",
    "ALPHA_FEEDBACK_TABLE",
    "BETA_SIGNUP_COLUMNS",
    "BETA_SIGNUPS_TABLE",
    "CONTACT_REQUEST_COLUMNS",
    "CONTACT_REQUESTS_TABLE",
    "REQUEST_STATUSES",
    "Alpha",
    "AlphaFeedback",
    "BetaSignups",
    "ContactRequests",
    "Whitelist",
    "normalize_alpha_feedback_severity",
    "normalize_public_email",
    "normalize_request_status",
]
