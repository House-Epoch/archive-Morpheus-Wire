"""Gateway write-lease helpers for project runtime mutation protection."""

from __future__ import annotations

import os
import random
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from fastapi import Request, WebSocket
from fastapi.responses import JSONResponse


MORPHEUSWIRE_SESSION_ID_HEADER = "x-morpheuswire-session-id"
WRITE_LEASE_TTL_SECONDS = max(
    15.0,
    float(os.getenv("MORPHEUSWIRE_WRITE_LEASE_TTL_SECONDS", "60") or 60.0),
)
# Jitter range added to each lease renewal to prevent thundering herd when
# multiple blocked writers retry simultaneously on expiry.
WRITE_LEASE_JITTER_MAX_SECONDS = float(
    os.getenv("MORPHEUSWIRE_WRITE_LEASE_JITTER_MAX_SECONDS", "5") or 5.0
)
WRITE_LEASE_MAX_SIZE = 500


@dataclass(slots=True)
class WriteLeaseState:
    project_id: str
    owner_user_id: str
    owner_email: str
    session_id: str
    claimed_at: str
    renewed_at: str
    expires_at: str
    expires_monotonic: float

    def is_owned_by(self, user_id: str, session_id: str) -> bool:
        if self.session_id and session_id:
            return self.session_id == session_id
        return bool(self.owner_user_id and user_id and self.owner_user_id == user_id)


_write_leases: dict[str, WriteLeaseState] = {}
# G-M7: resource-scoped leases (scene:{id}, beat:{id}, frame:{id})
_resource_leases: dict[str, WriteLeaseState] = {}


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _isoformat_from_timestamp(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()


def session_id_from_request(request: Request | WebSocket) -> str:
    try:
        headers = request.headers
    except AttributeError:
        return ""
    raw = str(
        headers.get(MORPHEUSWIRE_SESSION_ID_HEADER)
        or headers.get("x-client-session-id")
        or ""
    ).strip()
    if not raw:
        return ""
    return re.sub(r"[^A-Za-z0-9._:-]", "", raw)[:160]


def implicit_session_id(user_id: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9._:-]", "", str(user_id or "").strip())[:120]
    return f"user:{normalized}" if normalized else ""


def active_write_lease(project_id: str) -> WriteLeaseState | None:
    lease = _write_leases.get(project_id)
    if lease is None:
        return None
    if lease.expires_monotonic > time.monotonic():
        return lease
    _write_leases.pop(project_id, None)
    return None


def prune_write_lease_cache() -> None:
    expired = [project_id for project_id, lease in _write_leases.items() if lease.expires_monotonic <= time.monotonic()]
    for project_id in expired:
        _write_leases.pop(project_id, None)
    if len(_write_leases) <= WRITE_LEASE_MAX_SIZE:
        return
    oldest = sorted(_write_leases, key=lambda key: _write_leases[key].expires_monotonic)
    for project_id in oldest[: len(_write_leases) - WRITE_LEASE_MAX_SIZE]:
        _write_leases.pop(project_id, None)


def upsert_write_lease(
    project_id: str,
    user_id: str,
    email: str,
    session_id: str,
    *,
    force: bool = False,
    claim_if_missing: bool = False,
    renew: bool = False,
) -> WriteLeaseState | None:
    normalized_session_id = session_id or implicit_session_id(user_id)
    lease = active_write_lease(project_id)
    if force:
        lease = None
    if lease is None:
        if not (force or claim_if_missing or renew):
            return None
        now_iso = _now_utc().isoformat()
        expires_in = WRITE_LEASE_TTL_SECONDS + random.uniform(0, WRITE_LEASE_JITTER_MAX_SECONDS)
        next_lease = WriteLeaseState(
            project_id=project_id,
            owner_user_id=user_id,
            owner_email=email,
            session_id=normalized_session_id,
            claimed_at=now_iso,
            renewed_at=now_iso,
            expires_at=_isoformat_from_timestamp(time.time() + expires_in),
            expires_monotonic=time.monotonic() + expires_in,
        )
        _write_leases[project_id] = next_lease
        prune_write_lease_cache()
        return next_lease
    if lease.is_owned_by(user_id, normalized_session_id):
        if renew:
            expires_in = WRITE_LEASE_TTL_SECONDS + random.uniform(0, WRITE_LEASE_JITTER_MAX_SECONDS)
            lease = WriteLeaseState(
                project_id=lease.project_id,
                owner_user_id=lease.owner_user_id,
                owner_email=lease.owner_email,
                session_id=lease.session_id,
                claimed_at=lease.claimed_at,
                renewed_at=_now_utc().isoformat(),
                expires_at=_isoformat_from_timestamp(time.time() + expires_in),
                expires_monotonic=time.monotonic() + expires_in,
            )
            _write_leases[project_id] = lease
        return lease
    return lease


def write_lease_payload(
    project_id: str,
    user_id: str,
    session_id: str,
) -> dict[str, Any] | None:
    lease = active_write_lease(project_id)
    if lease is None:
        return None
    normalized_session_id = session_id or implicit_session_id(user_id)
    return {
        "projectId": project_id,
        "holderUserId": lease.owner_user_id,
        "holderEmail": lease.owner_email,
        "holderSessionId": lease.session_id,
        "mine": lease.is_owned_by(user_id, normalized_session_id),
        "claimedAt": lease.claimed_at,
        "renewedAt": lease.renewed_at,
        "expiresAt": lease.expires_at,
    }


def write_lease_headers(project_id: str, user_id: str, session_id: str) -> dict[str, str]:
    payload = write_lease_payload(project_id, user_id, session_id)
    if payload is None:
        return {"X-Writer-Lease-State": "none"}
    return {
        "X-Writer-Lease-State": "active",
        "X-Writer-Lease-Mine": "1" if payload["mine"] else "0",
        "X-Writer-Lease-User-Id": str(payload["holderUserId"] or ""),
        "X-Writer-Lease-Email": str(payload["holderEmail"] or ""),
        "X-Writer-Lease-Session-Id": str(payload["holderSessionId"] or ""),
        "X-Writer-Lease-Claimed-At": str(payload["claimedAt"] or ""),
        "X-Writer-Lease-Renewed-At": str(payload["renewedAt"] or ""),
        "X-Writer-Lease-Expires-At": str(payload["expiresAt"] or ""),
    }


def writer_lease_conflict_response(
    project_id: str,
    user_id: str,
    session_id: str,
    lease: WriteLeaseState,
) -> JSONResponse:
    holder = lease.owner_email or lease.owner_user_id or "another session"
    return JSONResponse(
        status_code=409,
        content={
            "detail": f"Read-only. {holder} currently holds the write lease for this project.",
            "error": "write_lease_held",
            "lease": write_lease_payload(project_id, user_id, session_id),
        },
        headers=write_lease_headers(project_id, user_id, session_id),
    )


def runtime_workspace_request(project_id: str, full_path: str, method: str) -> bool:
    normalized_path = full_path.lstrip("/")
    expected = f"api/projects/{project_id}/workspace"
    return method.upper() == "GET" and normalized_path == expected


def runtime_mutation_request(method: str) -> bool:
    normalized = method.upper()
    return normalized not in {"GET", "HEAD", "OPTIONS"}


def resource_lease_key(kind: str, resource_id: str) -> str:
    """Build ``scene:{id}`` / ``beat:{id}`` / ``frame:{id}`` (G-M7)."""
    k = str(kind or "").strip().lower()
    rid = str(resource_id or "").strip()
    if k not in {"scene", "beat", "frame"}:
        raise ValueError(f"unsupported lease kind {kind!r}")
    if not rid:
        raise ValueError("resource_id required")
    return f"{k}:{rid}"


def active_resource_lease(lease_key: str) -> WriteLeaseState | None:
    lease = _resource_leases.get(lease_key)
    if lease is None:
        return None
    if lease.expires_monotonic > time.monotonic():
        return lease
    _resource_leases.pop(lease_key, None)
    return None


def upsert_resource_lease(
    lease_key: str,
    user_id: str,
    email: str,
    session_id: str,
    *,
    force: bool = False,
    claim_if_missing: bool = True,
    renew: bool = False,
) -> WriteLeaseState | None:
    """Acquire or renew a resource-scoped write lease.

    Returns the held lease when this session owns it, the foreign lease when
    another writer holds it (caller should 409), or None if not claimed.
    """
    normalized_session_id = session_id or implicit_session_id(user_id)
    lease = active_resource_lease(lease_key)
    if force:
        lease = None
    if lease is None:
        if not (force or claim_if_missing or renew):
            return None
        now_iso = _now_utc().isoformat()
        expires_in = WRITE_LEASE_TTL_SECONDS + random.uniform(0, WRITE_LEASE_JITTER_MAX_SECONDS)
        next_lease = WriteLeaseState(
            project_id=lease_key,
            owner_user_id=user_id,
            owner_email=email,
            session_id=normalized_session_id,
            claimed_at=now_iso,
            renewed_at=now_iso,
            expires_at=_isoformat_from_timestamp(time.time() + expires_in),
            expires_monotonic=time.monotonic() + expires_in,
        )
        _resource_leases[lease_key] = next_lease
        return next_lease
    if lease.is_owned_by(user_id, normalized_session_id):
        if renew:
            expires_in = WRITE_LEASE_TTL_SECONDS + random.uniform(0, WRITE_LEASE_JITTER_MAX_SECONDS)
            lease = WriteLeaseState(
                project_id=lease.project_id,
                owner_user_id=lease.owner_user_id,
                owner_email=lease.owner_email,
                session_id=lease.session_id,
                claimed_at=lease.claimed_at,
                renewed_at=_now_utc().isoformat(),
                expires_at=_isoformat_from_timestamp(time.time() + expires_in),
                expires_monotonic=time.monotonic() + expires_in,
            )
            _resource_leases[lease_key] = lease
        return lease
    return lease


def release_resource_lease(lease_key: str, user_id: str, session_id: str) -> bool:
    lease = active_resource_lease(lease_key)
    if lease is None:
        return True
    if not lease.is_owned_by(user_id, session_id or implicit_session_id(user_id)):
        return False
    _resource_leases.pop(lease_key, None)
    return True


def resource_lease_conflict_response(
    lease_key: str,
    user_id: str,
    session_id: str,
    lease: WriteLeaseState,
) -> JSONResponse:
    holder = lease.owner_email or lease.owner_user_id or "another session"
    return JSONResponse(
        status_code=409,
        content={
            "detail": f"Read-only. {holder} holds the write lease for {lease_key}.",
            "error": "resource_write_lease_held",
            "leaseKey": lease_key,
            "lease": {
                "holderUserId": lease.owner_user_id,
                "holderEmail": lease.owner_email,
                "holderSessionId": lease.session_id,
                "mine": lease.is_owned_by(user_id, session_id or implicit_session_id(user_id)),
                "expiresAt": lease.expires_at,
            },
        },
    )

