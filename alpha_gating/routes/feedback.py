from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field


_TEXT_MAX_LEN = 2000


class AlphaFeedbackEvent(BaseModel):
    note: str = Field(max_length=_TEXT_MAX_LEN)
    severity: str = Field(default="suggestion", max_length=50)
    project_id: str | None = Field(default=None, max_length=200)
    surface: str | None = Field(default=None, max_length=100)
    metadata: dict[str, Any] | None = None


@dataclass(frozen=True)
class AlphaFeedbackRouteDependencies:
    require_authenticated_user: Callable[[Request], Awaitable[dict[str, Any]]]
    supabase_rest_write: Callable[..., Awaitable[list[dict[str, Any]]]]
    supabase_rest_select: Callable[..., Awaitable[list[dict[str, Any]]]]
    normalize_email: Callable[[str | None], str]
    super_admin_emails: set[str]
    fetch_access_grants: Callable[[str], Awaitable[list[dict[str, Any]]]]


async def submit_alpha_feedback(
    payload: AlphaFeedbackEvent,
    request: Request,
    *,
    deps: AlphaFeedbackRouteDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    user_id = str(user.get("id") or "") or None
    user_email = str(user.get("email") or "") or None

    note_body = (payload.note or "").strip()
    if not note_body:
        raise HTTPException(status_code=400, detail="note_required")
    if len(note_body) > 5000:
        raise HTTPException(status_code=400, detail="note_too_long")

    severity = (payload.severity or "suggestion").strip().lower()
    if severity not in {"info", "suggestion", "bug", "blocker"}:
        severity = "suggestion"

    row = {
        "user_id": user_id,
        "user_email": user_email,
        "project_id": (payload.project_id or "").strip() or None,
        "surface": (payload.surface or "").strip()[:120] or None,
        "severity": severity,
        "note": note_body,
        "metadata": payload.metadata or {},
    }
    rows = await deps.supabase_rest_write(
        "POST",
        "alpha_feedback",
        body=row,
        prefer="return=representation",
    )
    return {"feedback": rows[0] if rows else row}


async def list_alpha_feedback(
    request: Request,
    *,
    deps: AlphaFeedbackRouteDependencies,
    limit: int = 50,
    project_id: str | None = None,
    only_open: bool = True,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    email = deps.normalize_email(str(user.get("email") or ""))
    if email not in deps.super_admin_emails:
        grants = await deps.fetch_access_grants(email)
        roles = {
            str((grant or {}).get("role") or "").strip().lower()
            for grant in (grants or [])
        }
        if not roles.intersection({"super_admin", "admin"}):
            raise HTTPException(status_code=403, detail="staff_only")
    params: dict[str, str] = {
        "select": "id,user_email,user_id,project_id,surface,severity,note,resolved_at,resolved_by,resolved_note,metadata,created_at,updated_at",
        "order": "created_at.desc",
        "limit": str(max(1, min(int(limit or 50), 200))),
    }
    if project_id:
        params["project_id"] = f"eq.{project_id}"
    if only_open:
        params["resolved_at"] = "is.null"
    rows = await deps.supabase_rest_select("alpha_feedback", params=params)
    return {"feedback": rows or []}


def register_alpha_feedback_routes(
    app: FastAPI,
    deps_factory: Callable[[], AlphaFeedbackRouteDependencies],
) -> None:
    @app.post("/api/feedback/alpha")
    async def submit_alpha_feedback_route(
        payload: AlphaFeedbackEvent,
        request: Request,
    ) -> dict[str, Any]:
        return await submit_alpha_feedback(payload, request, deps=deps_factory())

    @app.get("/api/feedback/alpha")
    async def list_alpha_feedback_route(
        request: Request,
        limit: int = 50,
        project_id: str | None = None,
        only_open: bool = True,
    ) -> dict[str, Any]:
        return await list_alpha_feedback(
            request,
            deps=deps_factory(),
            limit=limit,
            project_id=project_id,
            only_open=only_open,
        )
