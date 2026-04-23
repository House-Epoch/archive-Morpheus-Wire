"""Morpheus Script v2 - FastAPI Backend with Verbose Debug Logging."""
import logging
import sys
import os
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware

from core.config import get_settings

# ═══════════════════════════════════════════════════════════════════
# LOGGING CONFIGURATION
# Set MORPHEUS_DEBUG=1 environment variable for verbose debugging
# ═══════════════════════════════════════════════════════════════════
VERBOSE_DEBUG = os.environ.get("MORPHEUS_DEBUG", "1") == "1"
LOG_LEVEL = logging.DEBUG if VERBOSE_DEBUG else logging.INFO

logging.basicConfig(
    level=LOG_LEVEL,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)

# Configure morpheus module loggers for verbose output
logger = logging.getLogger("morpheus.api")
logger.setLevel(LOG_LEVEL)

# Enable debug logging for all morpheus modules
for module in ["morpheus.llm", "morpheus.context_engine", "morpheus.agents", "morpheus.api.stories"]:
    logging.getLogger(module).setLevel(LOG_LEVEL)

# Reduce noise from HTTP libraries
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("hpack").setLevel(logging.WARNING)
logging.getLogger("uvicorn.access").setLevel(logging.INFO)
logging.getLogger("uvicorn.error").setLevel(logging.INFO)

settings = get_settings()

# Import API modules after logging is configured
from api import stories, pitches, scenes, entity_profiles, relationship_lines
from api import outline_cards, chronograph, emotional_library, conflicts, tasks
from api import project_bible, projects, acts, verbose_events
from api import batch, webhooks

logger.info("═" * 60)
logger.info("MORPHEUS SCRIPT V2 API STARTING")
logger.info(f"Debug Mode: {settings.debug}")
logger.info(f"Verbose Logging: {VERBOSE_DEBUG}")
logger.info(f"Host: {settings.host}:{settings.port}")
logger.info(f"Grok API Key: {'Configured' if settings.grok_api_key else 'NOT SET'}")
logger.info(f"Supabase URL: {settings.supabase_url[:30]}..." if settings.supabase_url else "Supabase: NOT SET")
logger.info("═" * 60)

app = FastAPI(
    title="Morpheus Script v2 API",
    description="Context-aware narrative orchestration system",
    version="2.0.0",
    debug=settings.debug
)


# ═══════════════════════════════════════════════════════════════════
# REQUEST LOGGING MIDDLEWARE
# ═══════════════════════════════════════════════════════════════════
class VerboseLoggingMiddleware(BaseHTTPMiddleware):
    """Middleware to log all requests and responses with full details."""

    async def dispatch(self, request: Request, call_next):
        # Log incoming request
        logger.debug("─" * 50)
        logger.debug(f"→ INCOMING REQUEST")
        logger.debug(f"  Method: {request.method}")
        logger.debug(f"  URL: {request.url}")
        logger.debug(f"  Path: {request.url.path}")
        logger.debug(f"  Origin: {request.headers.get('origin', 'N/A')}")
        logger.debug(f"  Auth Header: {request.headers.get('authorization', 'N/A')[:50]}...")

        try:
            response = await call_next(request)
            logger.debug(f"← RESPONSE: {response.status_code}")
            logger.debug("─" * 50)
            return response
        except Exception as e:
            logger.error(f"✗ REQUEST FAILED: {str(e)}")
            logger.debug("─" * 50)
            raise


# ═══════════════════════════════════════════════════════════════════
# MIDDLEWARE ORDER (executed in REVERSE order of addition)
# So: CORS added LAST = executed FIRST (handles preflight before auth)
# ═══════════════════════════════════════════════════════════════════

# Add logging middleware (will execute AFTER CORS)
app.add_middleware(VerboseLoggingMiddleware)

# CORS middleware - MUST be added LAST to execute FIRST
# This ensures preflight OPTIONS requests get proper CORS headers
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3001",
        "*",  # Allow all origins in development
    ],
    allow_credentials=True,
    allow_methods=["*"],  # Allow all methods
    allow_headers=["*"],  # Allow all headers
    expose_headers=["*"],
)

logger.info("CORS configured for: ALL ORIGINS (development mode)")

# Include routers
app.include_router(stories.router, prefix="/api/stories", tags=["Stories"])
app.include_router(pitches.router, prefix="/api/pitches", tags=["Pitches"])
app.include_router(scenes.router, prefix="/api/scenes", tags=["Scenes"])
app.include_router(entity_profiles.router, prefix="/api/entity-profiles", tags=["Entity Profiles"])
app.include_router(relationship_lines.router, prefix="/api/relationship-lines", tags=["Relationship Lines"])
app.include_router(outline_cards.router, prefix="/api/outline-cards", tags=["Outline Cards"])
app.include_router(chronograph.router, prefix="/api/chronograph", tags=["Chronograph"])
app.include_router(emotional_library.router, prefix="/api/emotional-library", tags=["Emotional Library"])
app.include_router(conflicts.router, prefix="/api/conflicts", tags=["Conflicts"])
app.include_router(tasks.router, prefix="/api/tasks", tags=["Tasks"])
app.include_router(project_bible.router, prefix="/api/project-bible", tags=["Project Bible"])
app.include_router(projects.router, prefix="/api/projects", tags=["Morpheus Scripts Projects"])
app.include_router(acts.router, prefix="/api/acts", tags=["Acts"])
app.include_router(verbose_events.router, prefix="/api/verbose-events", tags=["Verbose Events"])
app.include_router(batch.router, prefix="/api/batch", tags=["Batch Operations"])
app.include_router(webhooks.router, prefix="/api/webhooks", tags=["Webhooks"])


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "name": "Morpheus Script v2 API",
        "version": "2.0.0",
        "status": "operational"
    }


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug
    )

