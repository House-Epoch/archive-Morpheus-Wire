from __future__ import annotations

import os

import hashlib
import json
import logging
import sys
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Awaitable, Callable

from core.rate_limit import SlidingWindowLimiter, client_ip_from_headers
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from web.auth_middleware import SupabaseAuthTransientError


_EMAIL_MAX_LEN = 320
_TEXT_MAX_LEN = 2000
_SHORT_TEXT_MAX_LEN = 500


class AuthTelemetryEvent(BaseModel):
    event: str = Field(max_length=_SHORT_TEXT_MAX_LEN)
    email: str | None = Field(default=None, max_length=_EMAIL_MAX_LEN)
    errorMessage: str | None = Field(default=None, max_length=_TEXT_MAX_LEN)
    errorCode: str | None = Field(default=None, max_length=100)
    status: int | None = Field(default=None, ge=100, le=599)
    path: str | None = Field(default=None, max_length=_SHORT_TEXT_MAX_LEN)
    context: dict[str, Any] | None = None


class TrialInviteRedeemRequest(BaseModel):
    email: str = Field(max_length=_EMAIL_MAX_LEN)
    token: str = Field(max_length=200)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if "@" not in normalized or "." not in normalized.split("@")[-1]:
            raise ValueError("Invalid email address")
        return normalized


@dataclass(frozen=True)
class GatewayAuthDependencies:
    auth_enabled: Callable[[], bool]
    supabase_url: str
    supabase_anon_key: str
    support_email: str
    super_admin_emails: set[str]
    normalize_email: Callable[[str | None], str]
    supabase_rest_select: Callable[..., Awaitable[list[dict[str, Any]]]]
    supabase_rest_write: Callable[..., Awaitable[list[dict[str, Any]]]]
    supabase_admin_has_user: Callable[[str], Awaitable[bool]]
    fetch_access_grants: Callable[[str], Awaitable[list[dict[str, Any]]]]
    is_grant_active: Callable[[dict[str, Any]], bool]
    parse_datetime: Callable[[Any], datetime | None]
    now_utc: Callable[[], datetime]
    build_locked_viewer: Callable[..., dict[str, Any]]
    bearer_token_from_request: Callable[[Request], str | None]
    fetch_supabase_user: Callable[[str | None], Awaitable[dict[str, Any] | None]]
    resolve_viewer_from_email: Callable[[str], Awaitable[dict[str, Any]]]
    fetch_consent_status: Callable[[str, str], Awaitable[dict[str, Any]]]
    gateway_log: Callable[..., None]
    local_dev_user: Callable[[Request], dict[str, Any] | None]
    build_self_serve_viewer: Callable[[str], dict[str, Any]]
    # Optional: when wired, /auth/bootstrap inlines the caller's user_profiles
    # row so the SPA can render the profile page without a follow-up fetch.
    fetch_profile: Callable[[str], Awaitable[dict[str, Any]]] | None = None
    fetch_improvement_preference: Callable[[str, str], Awaitable[dict[str, Any]]] | None = None


auth_client_logger = logging.getLogger("auth.client")
if not auth_client_logger.handlers:
    auth_client_logger.setLevel(logging.INFO)
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    auth_client_logger.addHandler(_handler)
    auth_client_logger.propagate = False


async def auth_telemetry(
    payload: AuthTelemetryEvent,
    request: Request,
    *,
    deps: GatewayAuthDependencies,
) -> dict[str, Any]:
    masked_email: str | None = None
    if payload.email:
        normalized = payload.email.strip().lower()
        if "@" in normalized:
            local, _, domain = normalized.partition("@")
            masked_email = f"{local[:2]}***@{domain}"
        else:
            masked_email = "***"

    log_record = {
        "event": payload.event,
        "email": masked_email,
        "errorCode": payload.errorCode,
        "errorMessage": (payload.errorMessage or "")[:500],
        "status": payload.status,
        "path": payload.path,
        "context": payload.context,
        "ip": request.client.host if request.client else None,
        "ua": request.headers.get("user-agent", "")[:200],
    }
    auth_client_logger.info("auth_client_event %s", json.dumps(log_record, default=str))
    return {"ok": True}


async def auth_config(
    request: Request | None = None,
    *,
    deps: GatewayAuthDependencies,
) -> dict[str, Any]:
    return {
        "authEnabled": deps.auth_enabled(),
        "localDevAuth": bool(request is not None and deps.local_dev_user(request)),
        "supabaseUrl": deps.supabase_url,
        "supabaseAnonKey": deps.supabase_anon_key,
        "supportEmail": deps.support_email,
    }


async def redeem_trial_invite(
    payload: TrialInviteRedeemRequest,
    *,
    deps: GatewayAuthDependencies,
) -> dict[str, Any]:
    normalized = deps.normalize_email(payload.email)
    token = str(payload.token or "").strip()
    if not normalized or not token:
        raise HTTPException(status_code=400, detail="Email and invite token are required.")

    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    invites = await deps.supabase_rest_select(
        "trial_invite_tokens",
        {
            "select": "id,access_grant_id,email,expires_at,redeemed_at,created_at",
            "token_hash": f"eq.{token_hash}",
            "limit": "1",
        },
    )
    if not invites:
        deps.gateway_log(logging.WARNING, "trial_invite_redeem_missing", email=normalized)
        raise HTTPException(status_code=404, detail="Trial invite link is invalid.")

    invite = invites[0]
    if deps.normalize_email(str(invite.get("email") or "")) != normalized:
        deps.gateway_log(logging.WARNING, "trial_invite_redeem_email_mismatch", email=normalized)
        raise HTTPException(status_code=404, detail="Trial invite link is invalid.")

    if invite.get("redeemed_at"):
        raise HTTPException(status_code=409, detail="Trial invite link has already been used.")

    invite_expires_at = deps.parse_datetime(invite.get("expires_at"))
    if invite_expires_at and invite_expires_at <= deps.now_utc():
        raise HTTPException(status_code=410, detail="Trial invite link has expired.")

    grant_id = str(invite.get("access_grant_id") or "")
    grants = await deps.supabase_rest_select(
        "access_grants",
        {
            "select": "id,email,role,permissions,expires_at,granted_by_email,note,revoked_at,created_at",
            "id": f"eq.{grant_id}",
            "email": f"eq.{normalized}",
            "role": "eq.trial",
            "revoked_at": "is.null",
            "limit": "1",
        },
    )
    if not grants or not deps.is_grant_active(grants[0]):
        raise HTTPException(status_code=410, detail="Trial access is no longer active.")

    grant = grants[0]
    redeemed_at = deps.now_utc().isoformat()
    redeemed_rows = await deps.supabase_rest_write(
        "PATCH",
        "trial_invite_tokens",
        body={
            "redeemed_at": redeemed_at,
            "redeemed_by_email": normalized,
        },
        params={"id": f"eq.{invite.get('id')}", "redeemed_at": "is.null"},
    )
    if not redeemed_rows:
        raise HTTPException(status_code=409, detail="Trial invite link has already been used.")

    has_account = await deps.supabase_admin_has_user(normalized)

    deps.gateway_log(
        logging.INFO,
        "trial_invite_redeemed",
        email=normalized,
        grant_id=grant.get("id"),
        invite_id=invite.get("id"),
    )
    return {
        "ok": True,
        "email": normalized,
        "role": "trial",
        "grantExpiresAt": grant.get("expires_at"),
        "hasAccount": has_account,
    }


# /auth/lookup is unauthenticated and answers "does this email have an
# account". Per-IP limit so a scripted loop cannot enumerate addresses or
# drive GoTrue admin reads (2026-09-04 Production Audit, A-3). The sign-in
# form issues one lookup per submitted address; the post-deploy probe five.
_LOOKUP_LIMIT_PER_MINUTE = max(1, int(os.getenv("MORPHEUSWIRE_AUTH_LOOKUP_RATE_LIMIT", "30") or "30"))
_LOOKUP_LIMITER = SlidingWindowLimiter(limit=_LOOKUP_LIMIT_PER_MINUTE, window_seconds=60.0)


def enforce_lookup_rate_limit(request: Request, *, limiter: SlidingWindowLimiter | None = None) -> None:
    active = limiter or _LOOKUP_LIMITER
    client = getattr(request, "client", None)
    key = client_ip_from_headers(dict(request.headers), getattr(client, "host", None))
    allowed, retry_after = active.check(key)
    if allowed:
        return
    raise HTTPException(
        status_code=429,
        detail="too_many_lookups",
        headers={"Retry-After": str(max(1, int(retry_after + 0.999)))},
    )


async def auth_lookup(email: str, *, deps: GatewayAuthDependencies) -> dict[str, Any]:
    """Answer the one question the sign-in form asks: new here, or returning?

    Signup is open, so this no longer decides whether the email is allowed
    in — only whether to show "sign in" or "create account". Access grants
    are still reported because they carry trial windows and staff roles,
    but an email without one is a perfectly ordinary new customer.
    """
    normalized = deps.normalize_email(email)
    if not normalized:
        raise HTTPException(status_code=400, detail="Enter an email address.")

    grants = await deps.fetch_access_grants(normalized)
    strongest_grant = grants[0] if grants else None
    is_super_admin = normalized in deps.super_admin_emails
    has_account = await deps.supabase_admin_has_user(normalized)
    role = strongest_grant.get("role") if strongest_grant else ("super_admin" if is_super_admin else None)
    return {
        "email": normalized,
        "hasGrant": bool(strongest_grant or is_super_admin),
        "hasAccount": has_account,
        "role": role,
        "grantExpiresAt": strongest_grant.get("expires_at") if strongest_grant else None,
        "recommendedFlow": "sign_in" if has_account else "sign_up",
    }


async def auth_bootstrap(request: Request, *, deps: GatewayAuthDependencies) -> dict[str, Any]:
    dev_user = deps.local_dev_user(request)
    if dev_user is not None:
        email = deps.normalize_email(str(dev_user.get("email") or "local-dev@localhost"))
        return {
            "authenticated": True,
            "viewer": deps.build_self_serve_viewer(email),
            "consent": {
                "version": "local-dev",
                "required": [],
                "accepted": {},
                "outstanding": [],
                "satisfied": True,
                "enforced": False,
            },
            "supportEmail": deps.support_email,
        }
    if not deps.auth_enabled():
        return {
            "authenticated": False,
            "viewer": deps.build_locked_viewer(locked_reason="auth_misconfigured"),
            "supportEmail": deps.support_email,
        }

    token = deps.bearer_token_from_request(request)
    try:
        user = await deps.fetch_supabase_user(token)
    except SupabaseAuthTransientError as exc:
        deps.gateway_log(logging.WARNING, "auth_bootstrap_transient", error=str(exc))
        raise HTTPException(
            status_code=503,
            detail="Authentication backend temporarily unavailable. Please retry.",
            headers={"Retry-After": "2"},
        ) from exc
    if not user or not user.get("email"):
        return {
            "authenticated": False,
            "viewer": deps.build_locked_viewer(),
            "supportEmail": deps.support_email,
        }

    viewer = await deps.resolve_viewer_from_email(str(user["email"]))

    # Economy: every account gets its wallet and starting credits here, for
    # every role. This used to run only for role == "trial", which is why a
    # member/premium/admin account had no wallet row at all -- nothing else
    # creates one -- and so could not be seen or credited from the admin
    # console. Trial and general welcome grants are mutually exclusive so a
    # trial account cannot receive two free allocations.
    if user.get("id"):
        try:
            from core.economy import grant_signup_bonus, grant_trial_credits
            if viewer.get("role") == "trial":
                await grant_trial_credits(str(user["id"]))
            else:
                await grant_signup_bonus(str(user["id"]))
        except Exception as _econ_exc:
            deps.gateway_log(logging.WARNING, "credit_grant_failed", user_id=str(user.get("id")), error=str(_econ_exc))

    consent = await deps.fetch_consent_status(
        str(user.get("id") or ""), deps.normalize_email(str(user.get("email") or ""))
    )
    response: dict[str, Any] = {
        "authenticated": True,
        "viewer": viewer,
        "consent": consent,
        "supportEmail": deps.support_email,
    }
    if user.get("id"):
        response["userId"] = str(user["id"])
    fetch_improvement_preference = getattr(deps, "fetch_improvement_preference", None)
    if fetch_improvement_preference is not None:
        try:
            response["privacyPreferences"] = await fetch_improvement_preference(
                str(user.get("id") or ""),
                deps.normalize_email(str(user.get("email") or "")),
            )
        except Exception as exc:  # noqa: BLE001 - optional preference fails closed
            deps.gateway_log(
                logging.WARNING,
                "auth_bootstrap_privacy_preference_fetch_failed",
                error=str(exc)[:300],
            )
    fetch_profile = getattr(deps, "fetch_profile", None)
    user_id = user.get("id")
    if fetch_profile is not None and user_id:
        try:
            response["profile"] = await fetch_profile(str(user_id))
            response["profileStatus"] = "available"
        except Exception as exc:  # noqa: bare-except-ok
            # Profile fetch is best-effort — never block the bootstrap on it.
            response["profileStatus"] = "unavailable"
            deps.gateway_log(
                logging.WARNING,
                "auth_bootstrap_profile_fetch_failed",
                user_id=str(user_id),
                error_type=type(exc).__name__,
            )
    return response


def register_gateway_auth_routes(
    app: FastAPI,
    deps_factory: Callable[[], GatewayAuthDependencies],
) -> None:
    @app.post("/auth/telemetry")
    async def auth_telemetry_route(payload: AuthTelemetryEvent, request: Request) -> dict[str, Any]:
        return await auth_telemetry(payload, request, deps=deps_factory())

    @app.get("/auth/config")
    async def auth_config_route(request: Request) -> dict[str, Any]:
        return await auth_config(request, deps=deps_factory())

    @app.post("/auth/trial-invite/redeem")
    async def redeem_trial_invite_route(payload: TrialInviteRedeemRequest) -> dict[str, Any]:
        return await redeem_trial_invite(payload, deps=deps_factory())

    @app.get("/auth/lookup")
    async def auth_lookup_route(email: str, request: Request) -> dict[str, Any]:
        enforce_lookup_rate_limit(request)
        return await auth_lookup(email, deps=deps_factory())

    @app.get("/api/auth/email-status")
    async def api_auth_email_status_alias_route(email: str, request: Request) -> dict[str, Any]:
        enforce_lookup_rate_limit(request)
        return await auth_lookup(email, deps=deps_factory())

    @app.get("/api/auth/lookup")
    async def api_auth_lookup_alias_route(email: str, request: Request) -> dict[str, Any]:
        enforce_lookup_rate_limit(request)
        return await auth_lookup(email, deps=deps_factory())

    @app.get("/auth/bootstrap")
    async def auth_bootstrap_route(request: Request) -> dict[str, Any]:
        return await auth_bootstrap(request, deps=deps_factory())

    @app.get("/api/auth/session")
    async def api_auth_session_alias_route(request: Request) -> dict[str, Any]:
        return await auth_bootstrap(request, deps=deps_factory())

    @app.get("/api/keys/provision")
    @app.post("/api/keys/provision")
    async def api_keys_provision_route(request: Request) -> dict[str, Any]:
        deps = deps_factory()
        token = deps.bearer_token_from_request(request)
        user = await deps.fetch_supabase_user(token)
        if not user:
            user = deps.local_dev_user(request)
        if not user and deps.auth_enabled():
            raise HTTPException(status_code=401, detail="Authentication required for API key provisioning")

        keys: dict[str, str] = {}
        for env_var in ["XAI_API_KEY", "REPLICATE_API_TOKEN", "OPENAI_API_KEY", "GEMINI_API_KEY", "DEEPSEEK_API_KEY"]:
            val = os.getenv(env_var)
            if val:
                keys[env_var.lower()] = val

        return {
            "ok": True,
            "user_id": (user or {}).get("id", "anonymous"),
            "keys": keys,
        }
