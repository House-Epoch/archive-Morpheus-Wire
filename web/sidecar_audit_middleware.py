from __future__ import annotations

import contextvars
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from fastapi import Request


@dataclass(frozen=True)
class SidecarAuditMiddlewareDependencies:
    request_id_var: contextvars.ContextVar[str | None]
    request_user_var: contextvars.ContextVar[dict[str, str]]
    project_dir_var: contextvars.ContextVar[Path | None]
    current_request_user: Callable[[Request], dict[str, str]]
    extract_project_id_from_path: Callable[[str], str | None]
    ensure_project_dir_async: Callable[[str], Awaitable[Path]]
    ensure_default_project_dir_async: Callable[[], Awaitable[Path]]
    set_project_context: Callable[[Path], contextvars.Token[Path | None]]
    bind_correlation_id: Callable[[str, str], Any]
    reset_correlation_id: Callable[[Any], None]
    current_correlation_id: Callable[[], str | None]
    record_ui_route_audit: Callable[[Path | None, str | None, dict[str, Any]], None]
    classify_ui_gate: Callable[[str], str]
    log: Callable[..., None]


def create_ui_route_audit_middleware(deps: SidecarAuditMiddlewareDependencies):
    async def ui_route_audit_middleware(request: Request, call_next):
        path = request.url.path
        is_ui_route = path.startswith("/api/projects/")
        started = datetime.now(timezone.utc)
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        request_token = deps.request_id_var.set(request_id)
        inbound_cid = (
            request.headers.get("x-correlation-id")
            or request.headers.get("x-morpheuswire-correlation-id")
            or request_id
        )
        correlation_tokens = deps.bind_correlation_id(inbound_cid, "web")
        user_token = deps.request_user_var.set(deps.current_request_user(request))
        project_token: contextvars.Token[Path | None] | None = None
        project_id = deps.extract_project_id_from_path(path)
        project_dir: Path | None = None

        try:
            if project_id is not None:
                project_dir = await deps.ensure_project_dir_async(project_id)
                project_token = deps.set_project_context(project_dir)
            elif path.startswith("/api/project/"):
                project_dir = await deps.ensure_default_project_dir_async()
                project_token = deps.set_project_context(project_dir)
        except Exception:
            deps.request_user_var.reset(user_token)
            deps.reset_correlation_id(correlation_tokens)
            deps.request_id_var.reset(request_token)
            raise

        try:
            deps.log(
                "HTTP",
                "Handling request",
                request_id=request_id,
                method=request.method,
                path=path,
                query=str(request.url.query or ""),
                project_id=project_id or (project_dir.name if project_dir is not None else None),
            )
            response = await call_next(request)
        except Exception as exc:
            if is_ui_route:
                duration_ms = (datetime.now(timezone.utc) - started).total_seconds() * 1000.0
                deps.record_ui_route_audit(
                    project_dir,
                    project_id or (project_dir.name if project_dir is not None else None),
                    {
                        "projectId": project_id or (project_dir.name if project_dir is not None else None),
                        "method": request.method,
                        "path": path,
                        "gate": deps.classify_ui_gate(path),
                        "statusCode": 500,
                        "ok": False,
                        "durationMs": round(duration_ms, 2),
                        "error": str(exc),
                    },
                )
            logging.getLogger("HTTP").exception(
                "Request failed",
                extra={
                    "event": "http_request_failed",
                    "request_id": request_id,
                    "project_id": project_id or (project_dir.name if project_dir is not None else None),
                    "fields": {
                        "method": request.method,
                        "path": path,
                    },
                },
            )
            if project_token is not None:
                deps.project_dir_var.reset(project_token)
            deps.request_user_var.reset(user_token)
            deps.reset_correlation_id(correlation_tokens)
            deps.request_id_var.reset(request_token)
            raise

        if is_ui_route:
            duration_ms = (datetime.now(timezone.utc) - started).total_seconds() * 1000.0
            deps.record_ui_route_audit(
                project_dir,
                project_id or (project_dir.name if project_dir is not None else None),
                {
                    "projectId": project_id or (project_dir.name if project_dir is not None else None),
                    "method": request.method,
                    "path": path,
                    "gate": deps.classify_ui_gate(path),
                    "statusCode": response.status_code,
                    "ok": response.status_code < 400,
                    "durationMs": round(duration_ms, 2),
                },
            )

        duration_ms = (datetime.now(timezone.utc) - started).total_seconds() * 1000.0
        response.headers["x-request-id"] = request_id
        response.headers["x-correlation-id"] = str(deps.current_correlation_id() or "")
        deps.log(
            "HTTP",
            "Completed request",
            request_id=request_id,
            method=request.method,
            path=path,
            status_code=response.status_code,
            duration_ms=round(duration_ms, 2),
            project_id=project_id or (project_dir.name if project_dir is not None else None),
        )
        if project_token is not None:
            deps.project_dir_var.reset(project_token)
        deps.request_user_var.reset(user_token)
        deps.reset_correlation_id(correlation_tokens)
        deps.request_id_var.reset(request_token)

        return response

    return ui_route_audit_middleware
