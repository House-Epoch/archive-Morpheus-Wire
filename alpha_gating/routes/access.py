from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field, field_validator


_EMAIL_MAX_LEN = 320
_NAME_MAX_LEN = 200
_TEXT_MAX_LEN = 2000


class BetaAccessRequest(BaseModel):
    email: str = Field(max_length=_EMAIL_MAX_LEN)
    name: str | None = Field(default=None, max_length=_NAME_MAX_LEN)
    company: str | None = Field(default=None, max_length=_NAME_MAX_LEN)
    interest: str | None = Field(default=None, max_length=_TEXT_MAX_LEN)
    source_role: str | None = Field(default=None, max_length=100)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or "." not in value.split("@")[-1]:
            raise ValueError("Invalid email address")
        return value


class ContactRequest(BaseModel):
    email: str = Field(max_length=_EMAIL_MAX_LEN)
    name: str | None = Field(default=None, max_length=_NAME_MAX_LEN)
    company: str | None = Field(default=None, max_length=_NAME_MAX_LEN)
    message: str = Field(max_length=_TEXT_MAX_LEN)
    viewer_role: str | None = Field(default=None, max_length=100)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or "." not in value.split("@")[-1]:
            raise ValueError("Invalid email address")
        return value


@dataclass(frozen=True)
class AlphaAccessRouteDependencies:
    supabase_rest_write: Callable[..., Awaitable[list[dict[str, Any]]]]
    gateway_log: Callable[..., None]


_RATE_LIMIT_BUCKETS: dict[str, dict[str, list[float]]] = {
    "beta": {},
    "contact": {},
}


def _ingress_rate_check(bucket: str, ip: str) -> bool:
    if bucket == "beta":
        max_per_window = int(os.getenv("BETA_SIGNUP_RATE_LIMIT_MAX") or "20")
        window_s = int(os.getenv("BETA_SIGNUP_RATE_LIMIT_WINDOW_SECONDS") or "3600")
    else:
        max_per_window = int(os.getenv("CONTACT_RATE_LIMIT_MAX") or "10")
        window_s = int(os.getenv("CONTACT_RATE_LIMIT_WINDOW_SECONDS") or "3600")
    now = time.time()
    bucket_map = _RATE_LIMIT_BUCKETS.setdefault(bucket, {})
    cutoff = now - window_s
    for tracked_ip, tracked_history in list(bucket_map.items()):
        pruned_history = [timestamp for timestamp in tracked_history if timestamp >= cutoff]
        if pruned_history:
            bucket_map[tracked_ip] = pruned_history
        else:
            bucket_map.pop(tracked_ip, None)

    history = bucket_map.get(ip, [])
    if len(history) >= max_per_window:
        bucket_map[ip] = history
        return False
    history.append(now)
    bucket_map[ip] = history
    return True


def _normalize_email(raw: str) -> str:
    return (raw or "").strip().lower()


async def submit_beta_access_request(
    payload: BetaAccessRequest,
    request: Request,
    *,
    deps: AlphaAccessRouteDependencies,
) -> dict[str, Any]:
    email = _normalize_email(payload.email)
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Valid email required.")
    ip = request.client.host if request.client else "unknown"
    if not _ingress_rate_check("beta", ip):
        raise HTTPException(
            status_code=429,
            detail="Too many requests from this address. Try again later.",
        )
    # Prod beta_signups has NOT NULL on several text columns; empty string
    # is accepted, JSON null is not.
    body = {
        "requester_email": email,
        "name": (payload.name or "").strip(),
        "company": (payload.company or "").strip(),
        "interest": (payload.interest or "").strip(),
        "source_role": (payload.source_role or "").strip(),
        "status": "new",
    }
    try:
        await deps.supabase_rest_write(
            "POST",
            "beta_signups",
            body=body,
            prefer="return=minimal",
        )
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "beta_signup_persist_failed",
            email_masked=f"{email[:2]}***@{email.partition('@')[2]}",
            ip=ip,
            error=str(exc)[:300],
        )
        raise HTTPException(
            status_code=503,
            detail="Unable to submit request right now. Please try again.",
        ) from exc
    return {"ok": True}


async def submit_contact_request(
    payload: ContactRequest,
    request: Request,
    *,
    deps: AlphaAccessRouteDependencies,
) -> dict[str, Any]:
    email = _normalize_email(payload.email)
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Valid email required.")
    message = (payload.message or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message required.")
    if len(message) > 5000:
        raise HTTPException(status_code=400, detail="Message too long.")
    ip = request.client.host if request.client else "unknown"
    if not _ingress_rate_check("contact", ip):
        raise HTTPException(
            status_code=429,
            detail="Too many requests from this address. Try again later.",
        )
    body = {
        "requester_email": email,
        "name": (payload.name or "").strip() or None,
        "company": (payload.company or "").strip() or None,
        "message": message,
        "viewer_role": (payload.viewer_role or "").strip() or None,
        "status": "new",
    }
    try:
        await deps.supabase_rest_write(
            "POST",
            "contact_requests",
            body=body,
            prefer="return=minimal",
        )
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "contact_request_persist_failed",
            email_masked=f"{email[:2]}***@{email.partition('@')[2]}",
            ip=ip,
            error=str(exc)[:300],
        )
        raise HTTPException(
            status_code=503,
            detail="Unable to submit request right now. Please try again.",
        ) from exc
    return {"ok": True}


def register_alpha_access_routes(
    app: FastAPI,
    deps_factory: Callable[[], AlphaAccessRouteDependencies],
) -> None:
    @app.post("/api/access/request-beta")
    async def submit_beta_access_request_route(
        payload: BetaAccessRequest,
        request: Request,
    ) -> dict[str, Any]:
        return await submit_beta_access_request(payload, request, deps=deps_factory())

    @app.post("/api/access/contact")
    async def submit_contact_request_route(
        payload: ContactRequest,
        request: Request,
    ) -> dict[str, Any]:
        return await submit_contact_request(payload, request, deps=deps_factory())
