from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles


def mount_static_web(app: FastAPI, web_dist_dir: Path) -> bool:
    if not web_dist_dir.exists():
        return False

    assets_dir = web_dist_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="web-assets")

    @app.get("/", include_in_schema=False)
    async def serve_root_index() -> FileResponse:
        return FileResponse(web_dist_dir / "index.html")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_web_app(full_path: str) -> FileResponse:
        normalized = str(full_path or "").lstrip("/")
        # Keep in sync with web.routes.gateway_static._API_PREFIXES — API/infra
        # paths must 404 as JSON-ish errors, never return the SPA shell.
        blocked_prefixes = (
            "api/",
            "bridge/",
            "runtime/",
            "auth/",
            "internal/",
            "ws/",
            "admin/",
            "health",
            "healthz",
            "ready",
            "metrics",
        )
        lower = normalized.lower()
        if any(lower == p.rstrip("/") or lower.startswith(p) for p in blocked_prefixes):
            raise HTTPException(status_code=404, detail="Route not found")
        candidate = (web_dist_dir / normalized).resolve()
        if str(candidate).startswith(str(web_dist_dir)) and candidate.exists() and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(web_dist_dir / "index.html")

    return True
