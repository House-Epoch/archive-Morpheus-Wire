"""
FastAPI application for Project Greenlight.

Simple, clean API with the essential endpoints for the frontend.
"""

import logging
import os
import uvicorn
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware

from greenlight.core.auth import get_current_user

from greenlight.core.config import settings
from greenlight.core.request_logger import RequestLoggingMiddleware
from .projects import router as projects_router
from .pipelines import router as pipelines_router
from .images import router as images_router
from .ingestion import router as ingestion_router
from .admin import router as admin_router
from .production import router as production_router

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
    """Application lifespan events."""
    # Startup
    await bootstrap_admin()
    yield
    # Shutdown (nothing needed)


app = FastAPI(
    title="Project Greenlight API",
    description="AI-Powered Cinematic Storyboard Generation",
    version="2.0.0",
    lifespan=lifespan,
)

# CORS middleware for frontend
_cors_origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
if settings.frontend_url:
    _cors_origins.append(settings.frontend_url)
    # Also allow https variant if http was provided, and vice versa
    if settings.frontend_url.startswith("http://"):
        _cors_origins.append(settings.frontend_url.replace("http://", "https://", 1))
    elif settings.frontend_url.startswith("https://"):
        _cors_origins.append(settings.frontend_url.replace("https://", "http://", 1))

# NOTE: Middleware execution order is REVERSE of addition order in Starlette.
# RequestLoggingMiddleware is added first so it runs AFTER CORSMiddleware,
# ensuring CORS headers are already set before logging runs.
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Content-Disposition"],
)

# Include routers
app.include_router(projects_router, prefix="/api/projects", tags=["projects"])
app.include_router(pipelines_router, prefix="/api/pipelines", tags=["pipelines"])
app.include_router(images_router, prefix="/api/images", tags=["images"])
app.include_router(ingestion_router, prefix="/api/ingestion", tags=["ingestion"])
app.include_router(admin_router, prefix="/api/admin", tags=["admin"])
app.include_router(production_router, prefix="/api/production", tags=["production"])


@app.get("/")
async def root():
    """Root endpoint."""
    return {"message": "Project Greenlight API", "version": "2.0.0"}


@app.get("/health")
async def health():
    """Quick health check for startup scripts."""
    return {"status": "ok"}


@app.get("/api/health")
async def health_check():
    """Health check endpoint (public, no sensitive info)."""
    return {"status": "healthy"}


@app.get("/api/settings")
async def get_settings(user=Depends(get_current_user)):
    """Get current settings (requires auth)."""
    return {
        "default_llm": settings.default_llm,
        "default_image_model": settings.default_image_model,
        "api_keys_configured": settings.validate_keys(),
    }


@app.get("/api/settings/storyboard-models")
async def get_storyboard_models():
    """Get available image generation models for storyboard generation."""
    models = [
        {
            "key": "flux_2_pro",
            "display_name": "Flux 2 Pro",
            "provider": "Replicate",
            "description": "High quality, up to 8 reference images. Best for character consistency.",
            "default": True,
        },
        {
            "key": "seedream",
            "display_name": "Seedream 4.5",
            "provider": "Replicate",
            "description": "Fast, up to 14 reference images. Great character likeness preservation.",
            "default": False,
        },
        {
            "key": "nano_banana_pro",
            "display_name": "Nano Banana Pro",
            "provider": "Replicate",
            "description": "Fast generation with good quality. Supports reference images.",
            "default": False,
        },
    ]
    return {"models": models}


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
