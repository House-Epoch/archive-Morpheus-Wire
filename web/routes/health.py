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
                raw_reason = (str(exc).splitlines() or [""])[0].strip()
                reason = raw_reason[:120] if raw_reason else exc.__class__.__name__
                supabase_status = f"error: {reason}"

        overall_ok = supabase_status == "ok"
        body = {
            "status": "ok" if overall_ok else "degraded",
            "service": "web",
            "dependencies": {"supabase": supabase_status},
            "mode": "hosted" if deps.hosted_mode else "single-project",
            "executionMode": deps.execution_mode_label,
            "supabaseConfigured": supabase_configured,
            "replicateConfigured": deps.replicate_configured,
            "xaiConfigured": deps.xai_configured,
        }
        return JSONResponse(status_code=200 if overall_ok else 503, content=body)

    return router
