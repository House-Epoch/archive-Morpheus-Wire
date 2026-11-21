"""Export endpoints."""

from typing import Dict, Any
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from supabase import Client

from app.api.v1.deps import verify_project_access, get_current_user, get_db
from app.core.export_service import ExportService
from app.models.export import ExportFormat, ExportRequest, ExportPreview, ImportValidation
from app.models.project import User

router = APIRouter()


async def verify_project_access_from_body(
    request: ExportRequest,
    user: User = Depends(get_current_user),
    db: Client = Depends(get_db)
) -> ExportRequest:
    """Verify user has access to the project in the request body."""
    response = db.table("gaia_bible_projects").select("user_id").eq("id", str(request.project_id)).execute()

    if not response.data:
        raise HTTPException(status_code=404, detail="Project not found")

    if response.data[0]["user_id"] != str(user.id):
        raise HTTPException(status_code=403, detail="Access denied")

    return request


@router.post("/preview", response_model=ExportPreview)
async def preview_export(
    request: ExportRequest = Depends(verify_project_access_from_body)
):
    """Generate export preview."""
    service = ExportService()
    preview = await service.preview(request)
    return preview


@router.post("/download")
async def download_export(
    request: ExportRequest = Depends(verify_project_access_from_body)
):
    """Download export in requested format."""
    service = ExportService()

    if request.format == ExportFormat.JSON:
        data = await service.export_json(request)
        return JSONResponse(
            content=data,
            headers={"Content-Disposition": f"attachment; filename=export.json"}
        )
    elif request.format == ExportFormat.MARKDOWN:
        content = await service.export_markdown(request)
        return Response(
            content=content,
            media_type="text/markdown",
            headers={"Content-Disposition": f"attachment; filename=export.md"}
        )
    elif request.format == ExportFormat.CSV:
        content = await service.export_csv(request)
        return Response(
            content=content,
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=export.csv"}
        )
    elif request.format == ExportFormat.PDF:
        # PDF export not yet implemented
        raise HTTPException(status_code=501, detail="PDF export not yet implemented")
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported format: {request.format}")


@router.post("/json")
async def export_json(
    request: ExportRequest = Depends(verify_project_access_from_body)
):
    """Export world bible as JSON."""
    service = ExportService()
    data = await service.export_json(request)
    return JSONResponse(content=data)


@router.post("/markdown")
async def export_markdown(
    request: ExportRequest = Depends(verify_project_access_from_body)
):
    """Export world bible as Markdown."""
    service = ExportService()
    content = await service.export_markdown(request)
    return PlainTextResponse(content=content, media_type="text/markdown")


@router.post("/validate-import", response_model=ImportValidation)
async def validate_import(
    data: Dict[str, Any],
    _: UUID = Depends(verify_project_access)
):
    """Validate import data before importing."""
    service = ExportService()
    validation = await service.validate_import(data)
    return validation

