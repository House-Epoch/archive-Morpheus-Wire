"""Pure helpers for project observer share links.

No router lives here so the module can be imported both by the authenticated
owner-management endpoints and by the public, unauthenticated resolution route
(``web.routes.gateway_share_links``) plus the runtime proxies
(``web.proxy`` / ``web.ws``) without circular imports.

The flow:
  * a project owner clicks "Share" on a project card and mints a signed
    view-only token (only its SHA-256 hash is stored);
  * the recipient opens ``/?share=<token>`` — the studio resolves the token via
    the public ``/share/projects/{token}`` endpoints and boots the workspace in
    observer mode;
  * every subsequent runtime request carries the token (``X-Share-Token``
    header, or ``share_token`` query param for media/WebSocket URLs) and the
    gateway proxies grant strictly read-only access to the owner's project.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from fastapi import Request, WebSocket

PROJECT_SHARE_TOKEN_PREFIX = "mwview_"
SHARE_TOKEN_HEADER = "x-share-token"
SHARE_TOKEN_QUERY_PARAM = "share_token"
SHARE_LINKS_TABLE = "morpheuswire_project_share_links"

# Columns returned to the owner-management UI. token_hash is deliberately
# excluded — the visible token exists only in the create response.
SHARE_LINK_SELECT_COLUMNS = (
    "id,project_id,owner_user_id,status,view_count,last_viewed_at,"
    "expires_at,revoked_at,created_at"
)

OBSERVER_READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


@dataclass(frozen=True)
class ShareAccess:
    """A validated observer credential for one project."""

    link_id: str
    project_id: str
    owner_user_id: str


def new_share_token() -> str:
    return f"{PROJECT_SHARE_TOKEN_PREFIX}{secrets.token_urlsafe(24)}"


def hash_share_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def share_token_from_request(request: Request | WebSocket) -> str | None:
    """Extract a share token from the header or query param, if present.

    Defensive getattr access: some internal callers (and tests) pass bare
    placeholder objects where a request would go — treat those as tokenless.
    """
    headers = getattr(request, "headers", None)
    if headers is not None:
        header = headers.get(SHARE_TOKEN_HEADER)
        if header and header.strip():
            return header.strip()
    query_params = getattr(request, "query_params", None)
    if query_params is not None:
        query = query_params.get(SHARE_TOKEN_QUERY_PARAM)
        if query and query.strip():
            return query.strip()
    return None


def share_link_is_expired(row: dict[str, Any], *, now: datetime | None = None) -> bool:
    expires_at = row.get("expires_at")
    if not expires_at:
        return False
    try:
        expiry = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
    except ValueError:
        return False
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    return expiry < (now or datetime.now(timezone.utc))


def share_link_is_usable(row: dict[str, Any], *, now: datetime | None = None) -> bool:
    return str(row.get("status") or "") == "active" and not share_link_is_expired(row, now=now)


def observer_method_allowed(method: str) -> bool:
    return (method or "").upper() in OBSERVER_READ_METHODS


def share_link_public_payload(row: dict[str, Any]) -> dict[str, Any]:
    """Owner-facing metadata for one link (never includes the token hash)."""
    return {
        "id": row.get("id"),
        "projectId": row.get("project_id"),
        "status": row.get("status"),
        "viewCount": int(row.get("view_count") or 0),
        "lastViewedAt": row.get("last_viewed_at"),
        "expiresAt": row.get("expires_at"),
        "revokedAt": row.get("revoked_at"),
        "createdAt": row.get("created_at"),
    }
