"""FastAPI app entry point for World Bible Builder."""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
import time

from app.config import settings
from app.api.v1.router import api_router
from app.db.supabase import init_supabase, close_supabase


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events."""
    # Startup
    await init_supabase()
    yield
    # Shutdown
    await close_supabase()


app = FastAPI(
    title="World Bible Builder API",
    description="""
    Agentic world-building system for narrative projects.

    ## Features
    - Entity extraction from story synopses and scripts
    - AI-powered foundation proposals with 3 creative directions
    - Synthesis and consistency validation
    - Field-by-field AI inference
    - Cascade change propagation
    - Export to JSON/Markdown

    ## Authentication
    All endpoints (except /health) require a valid Supabase JWT token
    in the Authorization header: `Bearer <token>`

    ## Rate Limits
    - Extraction: 4000 tokens max
    - Proposals: 1000 tokens max
    - Synthesis: 2000 tokens max
    - Inference: 1500 tokens max
    """,
    version=settings.API_VERSION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json"
)

# CORS - Configured for frontend integration
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=settings.CORS_ALLOW_CREDENTIALS,
    allow_methods=settings.CORS_ALLOW_METHODS,
    allow_headers=settings.CORS_ALLOW_HEADERS,
    expose_headers=["X-Request-ID", "X-Process-Time"],
)


# Request timing middleware
@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    start_time = time.time()
    response = await call_next(request)
    process_time = time.time() - start_time
    response.headers["X-Process-Time"] = str(round(process_time * 1000, 2))
    return response


# Global exception handler
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "detail": str(exc) if settings.DEBUG else "An unexpected error occurred"
        }
    )


# Include routers
app.include_router(api_router, prefix="/api/v1")


@app.get("/health", tags=["system"])
async def health_check():
    """Health check endpoint for monitoring and load balancers."""
    return {
        "status": "healthy",
        "version": settings.API_VERSION,
        "service": "world-bible-builder"
    }


@app.get("/", tags=["system"])
async def root():
    """Root endpoint with API information."""
    return {
        "name": settings.APP_NAME,
        "version": settings.API_VERSION,
        "docs": "/docs",
        "health": "/health",
        "api": "/api/v1"
    }

