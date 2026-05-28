from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response


@dataclass(frozen=True)
class RuntimeProxyContext:
    require_authenticated_user: Callable[[Request], Awaitable[dict[str, Any]]]
    session_id_from_request: Callable[[Request], str]
    implicit_session_id: Callable[[str], str]
    resolve_authorized_project_dir: Callable[[str, str], Awaitable[Path]]
    ensure_runtime_backend: Callable[..., Awaitable[int]]
    get_http_client: Callable[[], httpx.AsyncClient]
    current_correlation_id: Callable[[], str]
    runtime_workspace_request: Callable[[str, str, str], bool]
    runtime_mutation_request: Callable[[str], bool]
    upsert_write_lease: Callable[..., Any]
    writer_lease_conflict_response: Callable[[str, str, str, Any], Response]
    write_lease_headers: Callable[[str, str, str], dict[str, str]]
    gateway_log: Callable[..., None]
    hop_by_hop_headers: set[str]


async def proxy_bare_project_api(
    project_id: str,
    full_path: str,
    request: Request,
    *,
    context: RuntimeProxyContext,
) -> Response:
    return await proxy_runtime_http(
        project_id,
        f"api/projects/{project_id}/{full_path}",
        request,
        context=context,
    )


async def proxy_runtime_http(
    project_id: str,
    full_path: str,
    request: Request,
    *,
    context: RuntimeProxyContext,
) -> Response:
    user = await context.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    owner_email = str(user.get("email") or "")
    session_id = context.session_id_from_request(request) or context.implicit_session_id(owner_user_id)
    project_dir = await context.resolve_authorized_project_dir(owner_user_id, project_id)

    port = await context.ensure_runtime_backend(project_id, project_dir, owner_user_id=owner_user_id)
    target_path = full_path.lstrip("/")
    target_url = f"http://127.0.0.1:{port}/{target_path}"
    if request.url.query:
        target_url = f"{target_url}?{request.url.query}"

    headers = {
        key: value
        for key, value in request.headers.items()
        if key.lower() not in context.hop_by_hop_headers
    }
    if owner_user_id:
        headers["X-Morpheuswire-User-Id"] = owner_user_id
    if owner_email:
        headers["X-Morpheuswire-User-Email"] = owner_email
    if session_id:
        headers["X-Morpheuswire-Session-Id"] = session_id

    correlation_id = context.current_correlation_id()
    if correlation_id:
        headers["x-correlation-id"] = correlation_id

    if context.runtime_workspace_request(project_id, target_path, request.method):
        context.upsert_write_lease(
            project_id,
            owner_user_id,
            owner_email,
            session_id,
            claim_if_missing=True,
            renew=False,
        )
    elif context.runtime_mutation_request(request.method):
        current_lease = context.upsert_write_lease(
            project_id,
            owner_user_id,
            owner_email,
            session_id,
            claim_if_missing=True,
            renew=True,
        )
        if current_lease is not None and not current_lease.is_owned_by(owner_user_id, session_id):
            context.gateway_log(
                logging.WARNING,
                "writer_lease_conflict",
                project_id=project_id,
                owner_user_id=owner_user_id,
                owner_email=owner_email,
                holder_user_id=current_lease.owner_user_id,
                holder_email=current_lease.owner_email,
            )
            return context.writer_lease_conflict_response(
                project_id,
                owner_user_id,
                session_id,
                current_lease,
            )

    try:
        client = context.get_http_client()
        upstream = await client.request(
            request.method,
            target_url,
            headers=headers,
            content=await request.body(),
            timeout=None,
        )
    except httpx.HTTPError as exc:
        correlation_id = context.current_correlation_id()
        context.gateway_log(
            logging.ERROR,
            "proxy_runtime_http_upstream_failed",
            project_id=project_id,
            target_path=target_path,
            error_type=type(exc).__name__,
            error=str(exc)[:500],
            correlation_id=correlation_id,
        )
        raise HTTPException(
            status_code=502,
            detail="Runtime request failed.",
            headers={"x-correlation-id": correlation_id},
        ) from exc

    response_headers = {
        key: value
        for key, value in upstream.headers.items()
        if key.lower() not in context.hop_by_hop_headers
    }
    response_headers.update(context.write_lease_headers(project_id, owner_user_id, session_id))
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        headers=response_headers,
        media_type=upstream.headers.get("content-type"),
    )


def register_runtime_proxy_routes(
    app: FastAPI,
    context_factory: Callable[[], RuntimeProxyContext],
) -> None:
    @app.api_route(
        "/api/projects/{project_id}/{full_path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    )
    async def proxy_bare_project_api_route(
        project_id: str,
        full_path: str,
        request: Request,
    ) -> Response:
        return await proxy_bare_project_api(
            project_id,
            full_path,
            request,
            context=context_factory(),
        )

    @app.api_route(
        "/runtime/{project_id}/{full_path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    )
    async def proxy_runtime_http_route(
        project_id: str,
        full_path: str,
        request: Request,
    ) -> Response:
        return await proxy_runtime_http(
            project_id,
            full_path,
            request,
            context=context_factory(),
        )
