from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response


@dataclass(frozen=True)
class GatewayStaticDependencies:
    frontend_dist: Path


async def frontend(
    full_path: str,
    *,
    deps: GatewayStaticDependencies,
) -> Response:
    if not deps.frontend_dist.exists():
        return JSONResponse(
            status_code=503,
            content={"detail": "Frontend build not found. Build apps/morpheus-studio before starting the gateway."},
        )

    relative_path = full_path or "index.html"
    target = (deps.frontend_dist / relative_path).resolve()
    if str(target).startswith(str(deps.frontend_dist.resolve())) and target.exists() and target.is_file():
        return FileResponse(target)

    index_path = deps.frontend_dist / "index.html"
    if index_path.exists():
        return FileResponse(index_path)

    raise HTTPException(status_code=404, detail="Frontend entrypoint not found.")


def register_gateway_static_routes(
    app: FastAPI,
    deps_factory: Callable[[], GatewayStaticDependencies],
) -> None:
    @app.get("/{full_path:path}")
    async def frontend_route(full_path: str) -> Response:
        return await frontend(full_path, deps=deps_factory())
