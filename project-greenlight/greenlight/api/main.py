"""
FastAPI application for Project Greenlight.

Simple, clean API with the essential endpoints for the frontend.
"""

import logging
import os
import traceback
import uvicorn
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from greenlight.core.auth import get_current_user

from greenlight.core.config import settings
from greenlight.core.request_logger import RequestLoggingMiddleware
from greenlight.core.request_limits import RequestSizeLimitMiddleware
from greenlight.core.lifecycle import perform_startup_checks, shutdown_handler
from .projects import router as projects_router
from .pipelines import router as pipelines_router
from .images import router as images_router
from .ingestion import router as ingestion_router
from .admin import router as admin_router
from .orchestration import router as orchestration_router
from .generation import router as generation_router
from .video_generation import router as video_generation_router
from .export import router as export_router
from .export_v2 import router as export_v2_router
from .storyboard_v2 import router as storyboard_v2_router

logger = logging.getLogger(__name__)


async def bootstrap_admin():
    """Create the first admin user from INITIAL_ADMIN_EMAIL env var."""
    if not settings.initial_admin_email:
        return

    try:
        from greenlight.core.supabase_client import get_admin_client

        client = get_admin_client()

        # Check if any admins already exist
        existing = client.table("admin_users").select("id").limit(1).execute()
        if existing.data:
            return  # Admins already exist, skip bootstrap

        # Find user by email in auth.users
        users_response = client.auth.admin.list_users()
        if isinstance(users_response, list):
            all_users = users_response
        elif hasattr(users_response, 'users'):
            all_users = users_response.users
        else:
            all_users = []

        for u in all_users:
            if getattr(u, 'email', '') == settings.initial_admin_email:
                user_id = getattr(u, 'id', str(u))
                client.table("admin_users").insert({
                    "user_id": user_id,
                    "email": settings.initial_admin_email,
                    "role": "super_admin",
                }).execute()
                logger.info(f"Bootstrapped admin: {settings.initial_admin_email}")
                return

        logger.warning(
            f"INITIAL_ADMIN_EMAIL '{settings.initial_admin_email}' not found in auth.users. "
            "The user must sign up first, then restart the server."
        )
    except Exception as e:
        logger.warning(f"Admin bootstrap failed: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events with proper startup validation and graceful shutdown."""
    # Startup validation
    if not await perform_startup_checks():
        logger.error("Startup validation failed")
        raise RuntimeError("Startup validation failed - check logs for details")
    
    # Bootstrap admin user
    await bootstrap_admin()
    
    # Initialize ARQ worker pool if available
    try:
        from greenlight.core.worker import init_arq_pool
        await init_arq_pool()
    except Exception as e:
        logger.warning("ARQ worker module unavailable (%s). Background tasks disabled.", e)
    
    logger.info("Project Greenlight API started successfully")
    
    yield
    
    # Shutdown
    logger.info("Shutting down...")
    
    # Close HTTP client
    from greenlight.core.llm import close_http_client
    await close_http_client()
    
    # Close ARQ pool
    try:
        from greenlight.core.worker import close_arq_pool
        await close_arq_pool()
    except Exception:
        pass
    
    # Run shutdown handler for background tasks
    await shutdown_handler()
    
    logger.info("Shutdown complete")


app = FastAPI(
    title="Project Greenlight API",
    description="AI-Powered Media Production Platform",
    version="2.0.0",
    lifespan=lifespan,
)

# CORS middleware for frontend
_cors_origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
if settings.frontend_url:
    # Support comma-separated list of frontend URLs (e.g. production + staging)
    for _url in settings.frontend_url.split(","):
        _url = _url.strip()
        if not _url:
            continue
        _cors_origins.append(_url)
        # Also allow https variant if http was provided, and vice versa
        if _url.startswith("http://"):
            _cors_origins.append(_url.replace("http://", "https://", 1))
        elif _url.startswith("https://"):
            # Only allow insecure HTTP variant when running locally (debug mode)
            if settings.debug:
                _cors_origins.append(_url.replace("https://", "http://", 1))

# NOTE: Middleware execution order is REVERSE of addition order in Starlette.
# RequestLoggingMiddleware is added first so it runs AFTER CORSMiddleware,
# ensuring CORS headers are already set before logging runs.
# RequestSizeLimitMiddleware is added first to run last (after CORS and logging).
app.add_middleware(RequestSizeLimitMiddleware)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Content-Disposition"],
)

# Include routers
app.include_router(projects_router, prefix="/api/projects", tags=["projects"])
app.include_router(pipelines_router, prefix="/api/pipelines", tags=["pipelines"])
app.include_router(images_router, prefix="/api/images", tags=["images"])
app.include_router(ingestion_router, prefix="/api/ingestion", tags=["ingestion"])
app.include_router(admin_router, prefix="/api/admin", tags=["admin"])
app.include_router(orchestration_router, prefix="/api/projects", tags=["orchestration"])
app.include_router(generation_router, prefix="/api/projects", tags=["generation"])
app.include_router(video_generation_router, prefix="/api/projects", tags=["video-generation"])
app.include_router(export_router, prefix="/api/projects", tags=["export"])
app.include_router(export_v2_router, prefix="/api/v2/projects", tags=["export-v2"])
app.include_router(storyboard_v2_router, prefix="/api/v2/projects", tags=["storyboard-v2"])


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled exception on %s %s\n%s", request.method, request.url, traceback.format_exc())
    # Manually add CORS headers so the browser can read the error response
    origin = request.headers.get("origin", "")
    headers = {}
    if origin and origin in _cors_origins:
        headers = {
            "access-control-allow-origin": origin,
            "access-control-allow-credentials": "true",
        }
    return JSONResponse(status_code=500, content={"detail": "An internal error occurred"}, headers=headers)


@app.get("/")
async def root():
    """Root endpoint."""
    return {"message": "Project Greenlight API", "version": "2.0.0"}


@app.get("/api/health")
async def health_check():
    """Health check endpoint (public, no sensitive info)."""
    return {"status": "healthy"}


@app.get("/api/settings")
async def get_settings(user=Depends(get_current_user)):
    """Get current settings (requires auth). No sensitive data returned."""
    return {}


def start_server(host: str = "0.0.0.0", port: int = 8000, reload: bool = False):
    """Start the FastAPI server."""
    uvicorn.run(
        "greenlight.api.main:app",
        host=host,
        port=port,
        reload=reload,
        log_level="info",
    )


if __name__ == "__main__":
    start_server()
