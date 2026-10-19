"""Image Continuity Blender - FastAPI Application."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from .core.config import get_settings
from .api.routes import (
    productions_router,
    frames_router,
    references_router,
    analysis_router,
    execution_router,
    partner_router
)

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="""
    Image Continuity Blender (ICB) API
    
    A production pipeline that detects and corrects visual inconsistencies 
    in AI-generated film sequences using dual-model analysis (Grok + Isaac) 
    and single-pass editing (Nano Banana Pro).
    
    ## Features
    - Script parsing with entity extraction
    - Reference sheet attribute extraction
    - Rolling window frame analysis
    - Discrepancy detection and classification
    - Automated edit prompt generation
    - Single-pass image correction
    
    ## Partner Integration
    Use the /partner endpoints for integration with external programs.
    """,
    docs_url="/docs",
    redoc_url="/redoc"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(productions_router)
app.include_router(frames_router)
app.include_router(references_router)
app.include_router(analysis_router)
app.include_router(execution_router)
app.include_router(partner_router)

# Create upload directories
uploads_dir = Path(settings.upload_dir)
uploads_dir.mkdir(exist_ok=True)
for subdir in ["frames", "references", "outputs", "scripts"]:
    (uploads_dir / subdir).mkdir(exist_ok=True)

# Mount static files for uploads
app.mount("/uploads", StaticFiles(directory=str(uploads_dir)), name="uploads")


@app.get("/")
async def root():
    """Root endpoint with API information."""
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "docs": "/docs",
        "status": "operational"
    }


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy"}


@app.get("/api/info")
async def api_info():
    """Get API configuration info."""
    return {
        "rolling_window_size": settings.rolling_window_size,
        "max_file_size_mb": settings.max_file_size_mb,
        "supported_formats": ["png", "jpg", "jpeg"],
        "entity_types": ["character", "location", "prop"],
        "edit_hierarchy": ["character", "position", "environment", "props"]
    }

