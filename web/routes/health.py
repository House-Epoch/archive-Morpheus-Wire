from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse


@dataclass(frozen=True)
class HealthRouteDependencies:
    get_pipeline_jobs_persistence: Callable[[Any], Any | None]
    get_http_client: Callable[[], Any]
    pipeline_jobs_table: str
    hosted_mode: bool
    execution_mode_label: str
    replicate_configured: bool
    xai_configured: bool
    internal_secret_required: bool = False
    internal_secret_configured: bool = False
    worker_origin: str = ""
    media_billing_mode: str = "legacy"
    local_dev: bool = False
    service_role: str = "web"
    get_observability_dropped_count: Callable[[], int] = lambda: 0


def create_health_router(deps: HealthRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.get("/health")
    async def health() -> JSONResponse:
        """Deep readiness probe used by sidecar orchestrators."""
        persistence = deps.get_pipeline_jobs_persistence(deps.get_http_client())
        supabase_configured = persistence is not None
        supabase_status: str = "ok"

        if persistence is None:
            supabase_status = "error: not_configured"
        else:
            try:
                await asyncio.wait_for(
                    persistence.select_rows(
                        deps.pipeline_jobs_table,
                        filters={"limit": "1"},
                        columns="id",
                    ),
                    timeout=2.0,
                )
            except asyncio.TimeoutError:
                supabase_status = "error: timeout"
            except Exception as exc:  # noqa: BLE001 - readiness probe must not raise
                # Persistence exceptions may carry echoed row values. Health
                # exposes the stable error type; correlated server telemetry
                # carries status/fingerprints without the response body.
                supabase_status = f"error: {exc.__class__.__name__}"

        internal_auth_status = (
            "ok"
            if deps.internal_secret_configured or not deps.internal_secret_required
            else "error: not_configured"
        )
        overall_ok = supabase_status == "ok" and internal_auth_status == "ok"
        if overall_ok:
            readiness_state = "ready"
        elif not supabase_configured and internal_auth_status == "ok":
            readiness_state = "initializing"
        else:
            readiness_state = "degraded"
        try:
            dropped_events = max(0, int(deps.get_observability_dropped_count()))
        except Exception:
            dropped_events = 0
        body = {
            "status": "ok" if overall_ok else "degraded",
            "readinessState": readiness_state,
            "service": "web",
            "serviceRole": str(deps.service_role or "web"),
            "dependencies": {
                "supabase": supabase_status,
                "internalApiAuthentication": internal_auth_status,
            },
            "mode": "hosted" if deps.hosted_mode else "single-project",
            "executionMode": deps.execution_mode_label,
            "workerOrigin": str(deps.worker_origin or ""),
            "mediaBillingMode": str(deps.media_billing_mode or "legacy"),
            "localDev": bool(deps.local_dev),
            "supabaseConfigured": supabase_configured,
            "replicateConfigured": deps.replicate_configured,
            "xaiConfigured": deps.xai_configured,
            "observability": {"droppedEvents": dropped_events},
        }
        return JSONResponse(status_code=200 if overall_ok else 503, content=body)

    return router
