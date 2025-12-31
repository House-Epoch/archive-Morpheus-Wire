"""
CineProAgent - FastAPI Main Application
Entry point for the API server.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .routes import router

app = FastAPI(
    title="CineProAgent API",
    description="Transform narrative content into production-ready creative prompts",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routes
app.include_router(router, prefix="/api/cinepro")


@app.get("/")
async def root():
    """Health check endpoint."""
    return {"status": "ok", "service": "CineProAgent"}


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "healthy"}

