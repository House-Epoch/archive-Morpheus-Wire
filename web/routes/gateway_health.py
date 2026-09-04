from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response


@dataclass(frozen=True)
class GatewayHealthDependencies:
    version_commit: str
    version_built_at: str
    api_version: str
    supabase_url: str
    supabase_service_role_key: str
    get_http_client: Callable[[], httpx.AsyncClient]
    gateway_log: Callable[..., None]
    runtime_running_count: Callable[[], int]
    runtime_current_project_id: Callable[[], str | None]
    logger: logging.Logger
    client_error_writer: Callable[[dict[str, Any]], Awaitable[Any]] | None = None
    # Reported beside the build so an operator can tell a redeploy of the same
    # commit apart from a new one. Never used as the build identity itself.
    version_deployment_id: str = ""
    # The key the browser signs in with. /ready probes GoTrue with it: a
    # rotated or wrong anon key passed the startup guard (non-empty) and kept
    # /ready green while every sign-in failed (2026-09-04 audit, S-7).
    supabase_anon_key: str = ""


def version_payload(deps: GatewayHealthDependencies) -> dict[str, Any]:
    # The vendored Story Atom commit this image actually carries is NOT implied
    # by the app commit: the image restores the vendor separately
    # (scripts/restore_story_atom.sh, driven by ARG STORY_ATOM_REF, which a
    # deploy variable can override). When the two drift the wire sends phase
    # names the vendor has never heard of and stage 3 dies on an argparse usage
    # string. Publishing both the installed ref and the expected one makes that
    # answerable with a single curl instead of a failed job.
    story_atom_ref = "unknown"
    story_atom_pinned = "unknown"
    try:
        from core.vendor_pins import STORY_ATOM_PINNED_REF, story_atom_installed_ref

        story_atom_pinned = STORY_ATOM_PINNED_REF
        story_atom_ref = story_atom_installed_ref() or "unknown"
    except Exception:  # noqa: BLE001 - /version must never fail
        pass
    return {
        "commit": deps.version_commit,
        "builtAt": deps.version_built_at,
        "deploymentId": deps.version_deployment_id,
        "service": "morpheuswire-gateway",
        "apiVersion": deps.api_version,
        "storyAtomRef": story_atom_ref,
        "storyAtomPinnedRef": story_atom_pinned,
        "storyAtomPinMatches": story_atom_ref == story_atom_pinned,
    }


def health_base_payload(deps: GatewayHealthDependencies) -> dict[str, Any]:
    service_role = str(os.getenv("MORPHEUSWIRE_SERVICE_ROLE") or "web").strip().lower() or "web"
    inline_worker_enabled = False
    running_project_count = deps.runtime_running_count()
    configured = bool(deps.supabase_url and deps.supabase_service_role_key)
    return {
        "mode": "morpheuswire-web-gateway",
        "serviceRole": service_role,
        "executionMode": "queue",
        "supabaseConfigured": configured,
        "readinessState": "healthy" if configured else "initializing",
        "replicateConfigured": bool(str(os.getenv("REPLICATE_API_TOKEN") or "").strip()),
        "xaiConfigured": bool(str(os.getenv("XAI_API_KEY") or "").strip()),
        "inlineWorkerEnabled": inline_worker_enabled,
        "running": running_project_count > 0,
        "runningProjectCount": running_project_count,
    }


async def probe_supabase_readiness(deps: GatewayHealthDependencies) -> str:
    if not (deps.supabase_url and deps.supabase_service_role_key):
        return "initializing"
    try:
        probe_url = f"{deps.supabase_url}/rest/v1/user_projects"
        probe_headers = {
            "apikey": deps.supabase_service_role_key,
            "Authorization": f"Bearer {deps.supabase_service_role_key}",
        }
        client = deps.get_http_client()
        probe = await client.get(
            probe_url,
            headers=probe_headers,
            params={"select": "id", "limit": "1"},
            timeout=4.0,
        )
        if 200 <= probe.status_code < 300:
            return "ok"
        return f"error:{probe.status_code}"
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "supabase_readiness_probe_unreachable",
            error_type=type(exc).__name__,
            error=str(exc)[:300],
        )
        return f"unreachable:{type(exc).__name__}"


async def probe_gotrue_readiness(deps: GatewayHealthDependencies) -> str:
    """Can a browser holding our anon key talk to Supabase Auth?

    ``GET /auth/v1/settings`` is the public endpoint every sign-in page
    hits; GoTrue answers 401 to a wrong or rotated anon key. PostgREST
    being reachable with the service key says nothing about that.
    """
    if not (deps.supabase_url and deps.supabase_anon_key):
        return "initializing"
    try:
        client = deps.get_http_client()
        probe = await client.get(
            f"{deps.supabase_url}/auth/v1/settings",
            headers={"apikey": deps.supabase_anon_key},
            timeout=3.0,
        )
        if 200 <= probe.status_code < 300:
            return "ok"
        return f"error:{probe.status_code}"
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "gotrue_readiness_probe_unreachable",
            error_type=type(exc).__name__,
            error=str(exc)[:300],
        )
        return f"unreachable:{type(exc).__name__}"


async def ingest_client_error(request: Request, *, deps: GatewayHealthDependencies) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="invalid_json")

    error_message = str(body.get("error_message") or "")[:2000]
    if not error_message:
        raise HTTPException(status_code=422, detail="error_message_required")

    from observability.pii_redactor import redact_payload

    entry = redact_payload(
        {
            "error_message": error_message,
            "error_stack": str(body.get("error_stack") or "")[:10000],
            "component_stack": str(body.get("component_stack") or "")[:5000],
            "url": str(body.get("url") or "")[:2000],
            "user_agent": str(request.headers.get("user-agent") or "")[:500],
            "user_id": str(body.get("user_id") or "")[:100] or None,
            "session_id": str(body.get("session_id") or "")[:100] or None,
            "metadata": body.get("metadata") if isinstance(body.get("metadata"), dict) else None,
        }
    )

    if deps.client_error_writer is not None:
        try:
            await deps.client_error_writer(entry)
        except Exception as exc:
            deps.logger.debug("client_error_ingest_failed: %s", exc)

    return JSONResponse({"ok": True}, status_code=201)


def metrics_access_allowed(request: Request) -> bool:
    """`/metrics` is public unless MORPHEUSWIRE_METRICS_TOKEN is set (audit A-4).

    With a token, the scraper sends ``Authorization: Bearer <token>`` (or
    ``?token=`` for scrapers that cannot set headers).
    """
    expected = (os.getenv("MORPHEUSWIRE_METRICS_TOKEN") or "").strip()
    if not expected:
        return True
    authorization = str(request.headers.get("authorization") or "")
    if authorization.lower().startswith("bearer ") and authorization.split(" ", 1)[1].strip() == expected:
        return True
    return str(request.query_params.get("token") or "").strip() == expected


def ops_metrics_response() -> Response:
    try:
        from core.gateway_metrics import get_metrics_collector

        collector = get_metrics_collector()
        return Response(
            content=collector.prometheus_text(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )
    except Exception:  # noqa: bare-except-ok
        return Response(content="# metrics unavailable\n", media_type="text/plain")


def register_gateway_health_routes(
    app: FastAPI,
    deps_factory: Callable[[], GatewayHealthDependencies],
) -> None:
    @app.get("/version")
    async def app_version_route() -> dict[str, Any]:
        return version_payload(deps_factory())

    @app.get("/health")
    @app.get("/api/health")
    @app.get("/healthz")
    async def health_route() -> JSONResponse:
        return JSONResponse(content={"ok": True, **health_base_payload(deps_factory())})

    @app.get("/ready")
    @app.get("/readyz")
    async def ready_route() -> JSONResponse:
        deps = deps_factory()
        base = health_base_payload(deps)
        supabase_status, auth_status = await asyncio.gather(
            probe_supabase_readiness(deps), probe_gotrue_readiness(deps)
        )
        base["supabaseStatus"] = supabase_status
        base["authStatus"] = auth_status
        degraded = [
            name
            for name, status in (("supabase", supabase_status), ("auth", auth_status))
            if status != "ok"
        ]
        if degraded:
            statuses = {supabase_status, auth_status}
            state = "initializing" if statuses <= {"ok", "initializing"} else "degraded"
            return JSONResponse(
                status_code=503,
                content={"ok": False, "degraded": degraded, **base, "readinessState": state},
            )
        return JSONResponse(content={"ok": True, **base, "readinessState": "healthy"})

    @app.post("/api/client-errors")
    async def ingest_client_error_route(request: Request) -> JSONResponse:
        return await ingest_client_error(request, deps=deps_factory())

    @app.get("/metrics")
    @app.get("/ops/metrics")
    async def ops_metrics_route(request: Request) -> Response:
        if not metrics_access_allowed(request):
            raise HTTPException(status_code=401, detail="metrics_token_required")
        return ops_metrics_response()
