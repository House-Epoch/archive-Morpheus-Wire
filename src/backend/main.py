"""
Lucid Lines AI - FastAPI Application Entry Point
Main application server with REST API and WebSocket support.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import logging

from .config import config, PROJECTS_DIR

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager for startup/shutdown events."""
    # Startup
    logger.info("Starting Lucid Lines AI...")
    
    # Ensure projects directory exists
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    
    logger.info("Lucid Lines AI started successfully")
    
    yield
    
    # Shutdown
    logger.info("Shutting down Lucid Lines AI...")


# Create FastAPI application
app = FastAPI(
    title="Lucid Lines AI",
    description="AI-powered narrative development and visual pre-production platform",
    version="0.1.0",
    lifespan=lifespan
)

# Configure CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Health check endpoint
@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "version": "0.1.0",
        "service": "lucid-lines-ai"
    }


@app.get("/")
async def root():
    """Root endpoint with API information."""
    return {
        "name": "Lucid Lines AI",
        "description": "AI-powered narrative development and visual pre-production platform",
        "version": "0.1.0",
        "docs": "/docs",
        "health": "/health"
    }


# Import and include routers
from .api.routes import project, context, world_bible, narrative, storyboard

app.include_router(project.router, prefix="/api", tags=["Project"])
app.include_router(context.router, prefix="/api", tags=["Context"])
app.include_router(world_bible.router, prefix="/api", tags=["World Bible"])
app.include_router(narrative.router, prefix="/api", tags=["Narrative"])
app.include_router(storyboard.router, prefix="/api", tags=["Storyboard"])


# WebSocket endpoint
from fastapi import WebSocket, WebSocketDisconnect
from .api.websocket.connection_manager import connection_manager


@app.websocket("/ws/{project_id}")
async def websocket_endpoint(websocket: WebSocket, project_id: str):
    """WebSocket endpoint for real-time project updates."""
    await connection_manager.connect(websocket, project_id)

    try:
        while True:
            # Receive and echo messages (can be extended for specific commands)
            data = await websocket.receive_json()

            # Handle different message types
            msg_type = data.get("type", "")

            if msg_type == "ping":
                await connection_manager.send_personal(websocket, {"type": "pong"})
            else:
                # Echo back for now
                await connection_manager.send_personal(websocket, {
                    "type": "ack",
                    "received": msg_type
                })

    except WebSocketDisconnect:
        connection_manager.disconnect(websocket, project_id)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "src.backend.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True
    )

