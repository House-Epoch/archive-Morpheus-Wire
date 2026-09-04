"""Privacy & compliance routes: consent capture, data export, account deletion.

These endpoints implement the user-facing data-subject controls referenced by the
Privacy Policy (legal/privacy-policy.md):

  * POST /api/account/consent  - record acceptance of the current ToS / Privacy /
                                 AI-processing disclosure versions.
  * GET  /api/account/consent  - current consent status for the signed-in user.
  * GET  /api/account/export   - download all data we hold about the user (GDPR
                                 access/portability; CCPA right to know).
  * DELETE /api/account        - erase the user's data and login (GDPR erasure;
                                 CCPA delete). Financial records, where any exist,
                                 are retained per the Privacy Policy; the admin
                                 audit log is pseudonymized rather than deleted.
  * GET  /api/legal/{doc}      - public: serve a legal document's markdown so the
                                 in-app legal pages and the consent gate can read.

All Supabase access uses the service-role helpers (which bypass RLS), so every
query here is explicitly scoped to the calling user's own id / email.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool


# Bump CONSENT_VERSION whenever any of these documents materially change; users
# will then be re-prompted to accept the new version at their next bootstrap.
CONSENT_VERSION = "2026-05-25"

# Optional product-improvement submission is deliberately versioned separately
# from mandatory legal consent. A new policy version requires a fresh opt-in.
IMPROVEMENT_POLICY_VERSION = "improvement-v1"
IMPROVEMENT_SAMPLE_RETENTION_DAYS = 7

REQUIRED_CONSENT_DOCUMENTS: dict[str, str] = {
    "terms-of-service": CONSENT_VERSION,
    "privacy-policy": CONSENT_VERSION,
    "ai-processing": CONSENT_VERSION,
}

# Legal documents that may be served publicly to render the in-app legal pages.
ALLOWED_LEGAL_DOCS: frozenset[str] = frozenset(
    {
        "terms-of-service",
        "privacy-policy",
        "acceptable-use-policy",
        "beta-agreement",
        "billing-terms",
        "refund-policy",
        "cookie-and-ai-notice",
    }
)

# repo-root/web/routes/gateway_privacy.py -> repo-root/legal
LEGAL_DIR = Path(__file__).resolve().parents[2] / "legal"

# Non-routable placeholder written over PII we must retain in pseudonymized form.
REDACTED_EMAIL = "redacted@account-deleted.invalid"

# --- account-deletion table maps (see legal/compliance-assessment.md §2) -------
# Owned content + direct PII submissions: delete outright.
_DELETE_BY_UID: tuple[tuple[str, str], ...] = (
    ("alpha_feedback", "user_id"),
    ("user_consents", "user_id"),
    ("morpheuswire_improvement_samples", "user_id"),
    ("morpheuswire_improvement_consent_events", "user_id"),
)
_DELETE_BY_EMAIL: tuple[tuple[str, str], ...] = (
    ("beta_signups", "requester_email"),
    ("contact_requests", "requester_email"),
    ("access_grants", "email"),
    ("trial_invite_tokens", "email"),
    ("user_feature_guides", "email"),
    ("alpha_feedback", "user_email"),
)
# Shared / telemetry rows that should survive de-identified: null the email column.
_PSEUDONYMIZE_EMAIL_NULL: tuple[tuple[str, str], ...] = (
    ("projects", "owner_email"),
    ("morpheuswire_pipeline_jobs", "owner_email"),
    ("morpheuswire_pipeline_events", "owner_email"),
    ("morpheuswire_project_checkpoint_log", "actor_email"),
)

# --- data-export table maps ----------------------------------------------------
_EXPORT_BY_EMAIL: tuple[tuple[str, str], ...] = (
    ("beta_signups", "requester_email"),
    ("contact_requests", "requester_email"),
    ("access_grants", "email"),
    ("trial_invite_tokens", "email"),
    ("user_feature_guides", "email"),
    ("projects", "owner_email"),
    ("alpha_feedback", "user_email"),
)
_EXPORT_BY_UID: tuple[tuple[str, str], ...] = (
    ("user_projects", "owner_user_id"),
    ("morpheuswire_projects", "owner_user_id"),
    ("morpheuswire_project_memberships", "user_id"),
    ("morpheuswire_teams", "owner_user_id"),
    ("morpheuswire_team_members", "user_id"),
    ("morpheuswire_usage_jobs", "user_id"),
    ("morpheuswire_token_usage", "user_id"),
    ("morpheuswire_pipeline_jobs", "owner_user_id"),
    ("morpheuswire_pipeline_events", "owner_user_id"),
    ("morpheuswire_project_checkpoint_log", "actor_user_id"),
    ("alpha_feedback", "user_id"),
    ("user_consents", "user_id"),
    ("morpheuswire_improvement_samples", "user_id"),
    ("morpheuswire_improvement_consent_events", "user_id"),
)

_PROFILE_FIELDS = (
    "id",
    "email",
    "created_at",
    "last_sign_in_at",
    "email_confirmed_at",
    "phone",
    "app_metadata",
    "user_metadata",
)


class ConsentAcceptanceItem(BaseModel):
    document_type: str = Field(max_length=100)
    document_version: str | None = Field(default=None, max_length=100)


class ConsentRequest(BaseModel):
    acceptances: list[ConsentAcceptanceItem] = Field(default_factory=list)
    accept_all: bool = False


class ImprovementPreferenceRequest(BaseModel):
    """A user-authored optional capture decision; coercive booleans are rejected."""

    model_config = ConfigDict(extra="forbid")

    submit_data_for_improvement: StrictBool
    policy_version: Literal[IMPROVEMENT_POLICY_VERSION] = IMPROVEMENT_POLICY_VERSION
    source: Literal["beta_onboarding", "profile"] = "profile"


@dataclass(frozen=True)
class PrivacyRouteDependencies:
    require_authenticated_user: Callable[[Request], Awaitable[dict[str, Any]]]
    supabase_rest_write: Callable[..., Awaitable[list[dict[str, Any]]]]
    supabase_rest_select: Callable[..., Awaitable[list[dict[str, Any]]]]
    delete_auth_user: Callable[[str], Awaitable[None]]
    normalize_email: Callable[[str | None], str]
    now_utc: Callable[[], Any]
    gateway_log: Callable[..., None]


def _parse_timestamp(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _grant_is_active(grant: dict[str, Any], now: datetime) -> bool:
    if grant.get("revoked_at"):
        return False
    expires_at = _parse_timestamp(grant.get("expires_at"))
    return expires_at is None or expires_at > now


async def fetch_improvement_preference(
    user_id: str,
    email: str,
    *,
    supabase_rest_select: Callable[..., Awaitable[list[dict[str, Any]]]],
    now_utc: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    """Return the effective optional preference, failing closed on any error.

    Legacy profile/project booleans are intentionally ignored. Only the latest
    event for the current policy and an active beta_user grant can enable exact
    input/output submission.
    """

    status: dict[str, Any] = {
        "policyVersion": IMPROVEMENT_POLICY_VERSION,
        "eligible": False,
        "submitDataForImprovement": False,
        "consentEventId": None,
        "source": None,
        "updatedAt": None,
        "retentionDays": IMPROVEMENT_SAMPLE_RETENTION_DAYS,
    }
    if not user_id or not email:
        return status
    now = (now_utc or (lambda: datetime.now(timezone.utc)))()
    try:
        grants = await supabase_rest_select(
            "access_grants",
            {
                "select": "id,role,expires_at,revoked_at",
                "email": f"eq.{email}",
                "role": "eq.beta_user",
                "order": "created_at.desc",
                "limit": "10",
            },
        )
        eligible = any(_grant_is_active(row, now) for row in grants)
        status["eligible"] = eligible
        rows = await supabase_rest_select(
            "morpheuswire_improvement_consent_events",
            {
                "select": "id,enabled,policy_version,source,occurred_at,created_at",
                "user_id": f"eq.{user_id}",
                "order": "occurred_at.desc,created_at.desc",
                "limit": "1",
            },
        )
    except Exception:
        return status
    if not rows:
        return status
    latest = rows[0]
    current_policy = latest.get("policy_version") == IMPROVEMENT_POLICY_VERSION
    enabled = bool(eligible and current_policy and latest.get("enabled") is True)
    status.update(
        {
            "submitDataForImprovement": enabled,
            "consentEventId": str(latest.get("id") or "") if enabled else None,
            "source": latest.get("source"),
            "updatedAt": latest.get("occurred_at") or latest.get("created_at"),
        }
    )
    return status


async def improvement_preference_status(
    request: Request,
    *,
    deps: PrivacyRouteDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    return await fetch_improvement_preference(
        str(user.get("id") or ""),
        deps.normalize_email(str(user.get("email") or "")),
        supabase_rest_select=deps.supabase_rest_select,
        now_utc=deps.now_utc,
    )


async def record_improvement_preference(
    payload: ImprovementPreferenceRequest,
    request: Request,
    *,
    deps: PrivacyRouteDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    user_id = str(user.get("id") or "")
    email = deps.normalize_email(str(user.get("email") or ""))
    if not user_id or not email:
        raise HTTPException(status_code=401, detail="Authenticated user identity is incomplete.")

    request_id = str(request.headers.get("idempotency-key") or "").strip()
    if not request_id:
        raise HTTPException(status_code=400, detail="Idempotency-Key header is required.")
    if len(request_id) > 200:
        raise HTTPException(status_code=400, detail="Idempotency-Key is too long.")

    current = await fetch_improvement_preference(
        user_id,
        email,
        supabase_rest_select=deps.supabase_rest_select,
        now_utc=deps.now_utc,
    )
    if payload.submit_data_for_improvement and not current["eligible"]:
        raise HTTPException(
            status_code=403,
            detail="Product-improvement submission is available only to active beta users.",
        )

    try:
        prior = await deps.supabase_rest_select(
            "morpheuswire_improvement_consent_events",
            {
                "select": "id,enabled,policy_version,source",
                "user_id": f"eq.{user_id}",
                "request_id": f"eq.{request_id}",
                "limit": "1",
            },
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Privacy preferences are temporarily unavailable.") from exc
    if prior:
        original = prior[0]
        if (
            original.get("enabled") is not payload.submit_data_for_improvement
            or original.get("policy_version") != payload.policy_version
            or original.get("source") != payload.source
        ):
            raise HTTPException(
                status_code=409,
                detail="Idempotency-Key was already used for a different privacy preference.",
            )
    else:
        # The RPC locks the owning user row, appends the decision, and marks
        # samples deleted on opt-out in one transaction. Sample insertion uses
        # the same lock, so a concurrent provider completion cannot escape the
        # opt-out boundary.
        await deps.supabase_rest_write(
            "POST",
            "rpc/morpheuswire_set_improvement_consent",
            body={
                "p_user_id": user_id,
                "p_enabled": bool(payload.submit_data_for_improvement),
                "p_policy_version": payload.policy_version,
                "p_source": payload.source,
                "p_actor_user_id": user_id,
                "p_request_id": request_id,
                "p_ip_address": request.client.host if request.client else None,
                "p_user_agent": (request.headers.get("user-agent") or "")[:1000] or None,
            },
            prefer="return=representation",
        )

        # Compatibility projection only. This field is no longer capture
        # authority and a failure here must not invalidate the append-only event.
        now = deps.now_utc().isoformat()
        try:
            await deps.supabase_rest_write(
                "POST",
                "user_profiles",
                body={
                    "user_id": user_id,
                    "data_share_opt_in": bool(payload.submit_data_for_improvement),
                    "updated_at": now,
                },
                params={"on_conflict": "user_id"},
                prefer="resolution=merge-duplicates,return=minimal",
            )
        except Exception as exc:  # noqa: BLE001
            deps.gateway_log(
                logging.WARNING,
                "improvement_preference_projection_failed",
                user_id=user_id,
                error=str(exc)[:300],
            )

    updated = await fetch_improvement_preference(
        user_id,
        email,
        supabase_rest_select=deps.supabase_rest_select,
        now_utc=deps.now_utc,
    )
    return {"ok": True, "privacyPreferences": updated}


async def fetch_consent_status(
    user_id: str,
    email: str,
    *,
    supabase_rest_select: Callable[..., Awaitable[list[dict[str, Any]]]],
) -> dict[str, Any]:
    """Compute whether the user has accepted the current document versions.

    Shape consumed by the frontend gate: it should block the app only when
    ``enforced and not satisfied``. On a read failure (e.g. the migration has not
    been applied yet) we degrade to ``enforced=False`` so users are never locked
    out by an operational issue.
    """
    status: dict[str, Any] = {
        "version": CONSENT_VERSION,
        "required": list(REQUIRED_CONSENT_DOCUMENTS.keys()),
        "accepted": {},
        "outstanding": list(REQUIRED_CONSENT_DOCUMENTS.keys()),
        "satisfied": False,
        "enforced": True,
    }
    params: dict[str, str] = {
        "select": "document_type,document_version,accepted_at",
        "order": "accepted_at.desc",
        "limit": "500",
    }
    if user_id:
        params["user_id"] = f"eq.{user_id}"
    elif email:
        params["user_email"] = f"eq.{email}"
    else:
        return status

    try:
        rows = await supabase_rest_select("user_consents", params)
    except Exception:
        status["enforced"] = False
        status["satisfied"] = True
        status["outstanding"] = []
        return status

    accepted_versions: dict[str, set[str]] = {}
    for row in rows:
        doc_type = str(row.get("document_type") or "")
        version = str(row.get("document_version") or "")
        accepted_versions.setdefault(doc_type, set()).add(version)

    accepted: dict[str, str] = {}
    outstanding: list[str] = []
    for doc_type, current in REQUIRED_CONSENT_DOCUMENTS.items():
        if current in accepted_versions.get(doc_type, set()):
            accepted[doc_type] = current
        else:
            outstanding.append(doc_type)

    status["accepted"] = accepted
    status["outstanding"] = outstanding
    status["satisfied"] = not outstanding
    return status


async def record_consent(
    payload: ConsentRequest,
    request: Request,
    *,
    deps: PrivacyRouteDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    user_id = str(user.get("id") or "")
    email = deps.normalize_email(str(user.get("email") or ""))

    if payload.accept_all or not payload.acceptances:
        accepted_types = list(REQUIRED_CONSENT_DOCUMENTS.keys())
    else:
        accepted_types = [
            item.document_type
            for item in payload.acceptances
            if item.document_type in REQUIRED_CONSENT_DOCUMENTS
        ]
    if not accepted_types:
        raise HTTPException(status_code=400, detail="No valid documents to accept.")

    user_agent = request.headers.get("user-agent")
    rows = [
        {
            "user_id": user_id or None,
            "user_email": email or None,
            "document_type": doc_type,
            "document_version": REQUIRED_CONSENT_DOCUMENTS[doc_type],
            "accepted_at": deps.now_utc().isoformat(),
            "ip_address": request.client.host if request.client else None,
            "user_agent": user_agent[:1000] if user_agent else None,
        }
        for doc_type in accepted_types
    ]
    await deps.supabase_rest_write(
        "POST", "user_consents", body=rows, prefer="return=minimal"
    )
    status = await fetch_consent_status(
        user_id, email, supabase_rest_select=deps.supabase_rest_select
    )
    return {"ok": True, "recorded": accepted_types, "consent": status}


async def consent_status(
    request: Request,
    *,
    deps: PrivacyRouteDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    return await fetch_consent_status(
        str(user.get("id") or ""),
        deps.normalize_email(str(user.get("email") or "")),
        supabase_rest_select=deps.supabase_rest_select,
    )


async def export_account(
    request: Request,
    *,
    deps: PrivacyRouteDependencies,
) -> JSONResponse:
    user = await deps.require_authenticated_user(request)
    user_id = str(user.get("id") or "")
    email = deps.normalize_email(str(user.get("email") or ""))
    records: dict[str, list[dict[str, Any]]] = {}
    # Tables whose read failed. Surfaced in the export so the user (and an
    # auditor) can see the export is partial instead of silently smaller.
    incomplete: list[str] = []

    async def _collect(table: str, column: str, value: str) -> None:
        if not value:
            return
        try:
            rows = await deps.supabase_rest_select(
                table, {"select": "*", column: f"eq.{value}"}
            )
        except Exception as exc:  # noqa: BLE001 - per-table best effort, but recorded
            deps.gateway_log(
                logging.WARNING,
                "account_export_table_failed",
                table=table,
                error=str(exc)[:300],
            )
            if table not in incomplete:
                incomplete.append(table)
            return
        bucket = records.setdefault(table, [])
        seen = {row.get("id") for row in bucket if isinstance(row, dict)}
        for row in rows:
            if isinstance(row, dict) and row.get("id") in seen:
                continue
            bucket.append(row)

    for table, column in _EXPORT_BY_EMAIL:
        await _collect(table, column, email)
    for table, column in _EXPORT_BY_UID:
        await _collect(table, column, user_id)

    profile = {field: user.get(field) for field in _PROFILE_FIELDS if field in user}
    payload = {
        "export_format": "morpheus-wire-account-export/v1",
        "exported_at": deps.now_utc().isoformat(),
        "user": profile,
        "records": records,
        "complete": not incomplete,
        "incomplete_tables": incomplete,
    }
    filename = f"morpheus-wire-export-{deps.now_utc().date().isoformat()}.json"
    return JSONResponse(
        content=payload,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def delete_account(
    request: Request,
    *,
    deps: PrivacyRouteDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    user_id = str(user.get("id") or "")
    email = deps.normalize_email(str(user.get("email") or ""))
    warnings: list[str] = []

    async def _write(
        method: str,
        table: str,
        *,
        params: dict[str, str] | None = None,
        body: dict[str, Any] | None = None,
    ) -> None:
        try:
            await deps.supabase_rest_write(
                method, table, body=body, params=params, prefer="return=minimal"
            )
        except Exception as exc:  # noqa: BLE001 - recorded; aborts before the auth delete
            deps.gateway_log(
                logging.WARNING,
                "account_delete_step_failed",
                method=method,
                table=table,
                error=str(exc)[:300],
            )
            warnings.append(table)

    # 1. Pseudonymize records we retain (audit log is never deleted).
    if email:
        await _write(
            "PATCH",
            "morpheuswire_admin_audit_log",
            params={"actor_email": f"eq.{email}"},
            body={"actor_email": REDACTED_EMAIL},
        )
        for table, column in _PSEUDONYMIZE_EMAIL_NULL:
            await _write("PATCH", table, params={column: f"eq.{email}"}, body={column: None})

    # 2. Delete owned content + direct submissions. screenwire_projects must be
    #    deleted explicitly (its owner FK is ON DELETE SET NULL, so the auth-user
    #    delete below would orphan it); its children cascade on project delete.
    if user_id:
        await _write("DELETE", "morpheuswire_projects", params={"owner_user_id": f"eq.{user_id}"})
        for table, column in _DELETE_BY_UID:
            await _write("DELETE", table, params={column: f"eq.{user_id}"})
    if email:
        for table, column in _DELETE_BY_EMAIL:
            await _write("DELETE", table, params={column: f"eq.{email}"})

    # 3. Delete the auth identity last. This cascades the remaining auth.users FKs
    #    (user_projects, project/team memberships, any leftover consents) and nulls
    #    the SET NULL telemetry columns.
    #
    #    Never past a failed purge step: once the auth user is gone there is no
    #    identity left to retry the purge against, and the user's projects, jobs
    #    and events would outlive their login. For months the route did exactly
    #    that -- every write 404'd on the pre-rename table names, the 404s were
    #    filed as warnings, and the login was deleted anyway with `ok: true`
    #    (2026-09-04 Production Audit, D-2). The user can retry; support can
    #    see which tables failed in the log.
    if warnings:
        deps.gateway_log(
            logging.ERROR,
            "account_delete_aborted_before_auth_delete",
            tables=",".join(warnings),
        )
        raise HTTPException(
            status_code=503,
            detail=(
                "Some of your data could not be removed, so your login was kept. "
                "Please try again in a few minutes or contact support."
            ),
            headers={"Retry-After": "60"},
        )
    if user_id:
        try:
            await deps.delete_auth_user(user_id)
        except Exception as exc:  # noqa: BLE001
            deps.gateway_log(
                logging.ERROR, "account_delete_auth_user_failed", error=str(exc)[:300]
            )
            raise HTTPException(
                status_code=502,
                detail="Your data was removed but the login could not be deleted. Please contact support.",
            ) from exc

    return {"ok": True, "deleted": bool(user_id), "warnings": warnings}


async def get_legal_document(doc: str) -> dict[str, Any]:
    slug = (doc or "").strip().lower()
    if slug not in ALLOWED_LEGAL_DOCS:
        raise HTTPException(status_code=404, detail="Document not found.")
    path = LEGAL_DIR / f"{slug}.md"
    try:
        markdown = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise HTTPException(status_code=404, detail="Document not found.") from exc
    return {"doc": slug, "version": CONSENT_VERSION, "markdown": markdown}


def register_privacy_routes(
    app: FastAPI,
    deps_factory: Callable[[], PrivacyRouteDependencies],
) -> None:
    @app.post("/api/account/consent")
    async def record_consent_route(
        payload: ConsentRequest,
        request: Request,
    ) -> dict[str, Any]:
        return await record_consent(payload, request, deps=deps_factory())

    @app.get("/api/account/consent")
    async def consent_status_route(request: Request) -> dict[str, Any]:
        return await consent_status(request, deps=deps_factory())

    @app.get("/api/account/privacy-preferences")
    async def improvement_preference_status_route(request: Request) -> dict[str, Any]:
        return await improvement_preference_status(request, deps=deps_factory())

    @app.put("/api/account/privacy-preferences")
    async def record_improvement_preference_route(
        payload: ImprovementPreferenceRequest,
        request: Request,
    ) -> dict[str, Any]:
        return await record_improvement_preference(payload, request, deps=deps_factory())

    @app.get("/api/account/export")
    async def export_account_route(request: Request) -> JSONResponse:
        return await export_account(request, deps=deps_factory())

    @app.delete("/api/account")
    async def delete_account_route(request: Request) -> dict[str, Any]:
        return await delete_account(request, deps=deps_factory())

    @app.get("/api/legal/{doc}")
    async def legal_document_route(doc: str) -> dict[str, Any]:
        return await get_legal_document(doc)
