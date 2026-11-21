"""API v1 router combining all endpoints."""

from fastapi import APIRouter

from app.api.v1.endpoints import (
    projects,
    entities,
    fields,
    extraction,
    proposals,
    synthesis,
    inference,
    cascades,
    export
)

api_router = APIRouter()

api_router.include_router(projects.router, prefix="/projects", tags=["projects"])
api_router.include_router(entities.router, prefix="/entities", tags=["entities"])
api_router.include_router(fields.router, prefix="/fields", tags=["fields"])
api_router.include_router(extraction.router, prefix="/extraction", tags=["extraction"])
api_router.include_router(proposals.router, prefix="/proposals", tags=["proposals"])
api_router.include_router(synthesis.router, prefix="/synthesis", tags=["synthesis"])
api_router.include_router(inference.router, prefix="/inference", tags=["inference"])
api_router.include_router(cascades.router, prefix="/cascades", tags=["cascades"])
api_router.include_router(export.router, prefix="/export", tags=["export"])

