"""
Export API v2 for Project Greenlight.

Comprehensive export endpoints for projects:
- ZIP exports with all assets
- Video stitching from storyboards
- Progress tracking for long exports
"""

import asyncio
import io
import logging
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from greenlight.core.auth import get_current_user, UserContext
from greenlight.core.dal import DAL, AsyncDAL
from greenlight.core.storage_service import StorageService
from greenlight.core.supabase_client import get_user_client, get_admin_client
from greenlight.core.export_service_v2 import (
    ExportFormat,
    ExportStatus,
    create_export_job,
    get_export_job,
    cancel_export_job,
    ProjectExporter,
)

logger = logging.getLogger(__name__)

router = APIRouter()


# =============================================================================
# Request/Response Models
# =============================================================================

class ProjectZipExportRequest(BaseModel):
    """Request for complete project ZIP export."""
    include_references: bool = Field(default=True, description="Include character/location/prop reference images")
    include_storyboard: bool = Field(default=True, description="Include storyboard frames")
    include_videos: bool = Field(default=True, description="Include generated video files")
    include_world_bible: bool = Field(default=True, description="Include world bible as JSON")
    async_mode: bool = Field(default=True, description="Run export in background")


class AssetsExportRequest(BaseModel):
    """Request for assets-only ZIP export."""
    run_id: Optional[str] = Field(default=None, description="Production run ID (uses staged prompts package)")
    image_format: str = Field(default="png", description="Image format: png, jpeg, webp")
    async_mode: bool = Field(default=True, description="Run export in background")


class VideoExportRequest(BaseModel):
    """Request for video export."""
    run_id: Optional[str] = Field(default=None, description="Production run ID (uses staged prompts package)")
    resolution: str = Field(default="1080p", description="Output resolution: 480p, 720p, 1080p, 4k")
    aspect_ratio: str = Field(default="16:9", description="Aspect ratio: 16:9, 9:16, 1:1, 4:3")
    fps: int = Field(default=24, ge=1, le=60, description="Frames per second")
    frame_duration: float = Field(default=4.0, ge=0.1, le=60.0, description="Duration per frame in seconds")
    transition: str = Field(default="cut", description="Transition type: cut, fade, dissolve")
    async_mode: bool = Field(default=True, description="Run export in background")


class ExportResponse(BaseModel):
    """Export job response."""
    success: bool
    export_id: str
    status: str
    message: str
    download_url: Optional[str] = None
    progress: float = 0.0
    current_step: str = ""
    file_size: int = 0
    created_at: str = ""
    completed_at: Optional[str] = None


class ExportStatusResponse(BaseModel):
    """Export status response."""
    export_id: str
    status: str
    progress: float
    current_step: str
    error_message: Optional[str] = None
    download_url: Optional[str] = None
    filename: Optional[str] = None
    file_size: int = 0
    created_at: str = ""
    completed_at: Optional[str] = None


# =============================================================================
# Helper Functions
# =============================================================================

def _format_export_response(job) -> dict:
    """Format export job for API response."""
    return {
        "success": job.status == ExportStatus.COMPLETE,
        "export_id": job.export_id,
        "status": job.status.value,
        "message": _get_status_message(job),
        "download_url": job.download_url,
        "progress": job.progress,
        "current_step": job.current_step,
        "file_size": job.file_size,
        "created_at": job.created_at.isoformat() if job.created_at else "",
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
    }


def _get_status_message(job) -> str:
    """Get human-readable status message."""
    if job.status == ExportStatus.PENDING:
        return "Export pending"
    elif job.status == ExportStatus.RUNNING:
        return f"Export in progress: {job.current_step}"
    elif job.status == ExportStatus.COMPLETE:
        return "Export complete"
    elif job.status == ExportStatus.ERROR:
        return f"Export failed: {job.error_message}"
    elif job.status == ExportStatus.CANCELLED:
        return "Export cancelled"
    return "Unknown status"


# =============================================================================
# API Endpoints
# =============================================================================

@router.post("/{project_id}/export/project-zip", response_model=ExportResponse)
async def export_project_zip(
    project_id: str,
    request: ProjectZipExportRequest,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
):
    """
    Export complete project as a structured ZIP file.
    
    Includes world bible, reference images, storyboard frames, and videos
    organized in a clear folder structure.
    """
    # Verify project access
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    export_id = str(uuid.uuid4())
    
    if request.async_mode:
        # Run in background
        admin_client = get_admin_client()
        dal = DAL(admin_client)
        storage = StorageService(admin_client)
        
        async def run_export():
            await create_export_job(
                export_id=export_id,
                project_id=project_id,
                format=ExportFormat.PROJECT_ZIP,
                dal=dal,
                storage=storage,
                include_references=request.include_references,
                include_storyboard=request.include_storyboard,
                include_videos=request.include_videos,
                include_world_bible=request.include_world_bible,
            )
        
        background_tasks.add_task(run_export)
        
        return {
            "success": True,
            "export_id": export_id,
            "status": ExportStatus.PENDING.value,
            "message": "Export started in background",
            "progress": 0.0,
            "current_step": "Initializing",
            "created_at": datetime.now().isoformat(),
        }
    
    else:
        # Synchronous export
        admin_client = get_admin_client()
        dal = DAL(admin_client)
        storage = StorageService(admin_client)
        
        try:
            exporter = ProjectExporter(project_id, dal, storage)
            
            data, content_type, filename = await exporter.export_project_zip(
                include_references=request.include_references,
                include_storyboard=request.include_storyboard,
                include_videos=request.include_videos,
                include_world_bible=request.include_world_bible,
            )
            
            # Upload to storage
            export_path = f"{project_id}/exports/{export_id}/{filename}"
            storage.upload_image(
                "uploads",
                project_id,
                f"exports/{export_id}/{filename}",
                data,
                content_type,
            )
            
            download_url = storage.get_signed_url("uploads", export_path, expires_in=7200)
            
            return {
                "success": True,
                "export_id": export_id,
                "status": ExportStatus.COMPLETE.value,
                "message": "Export complete",
                "download_url": download_url,
                "progress": 1.0,
                "current_step": "Complete",
                "file_size": len(data),
                "created_at": datetime.now().isoformat(),
                "completed_at": datetime.now().isoformat(),
            }
        
        except Exception as e:
            logger.exception(f"Project ZIP export failed: {e}")
            raise HTTPException(status_code=500, detail=str(e))


@router.post("/{project_id}/export/assets-zip", response_model=ExportResponse)
async def export_assets_zip(
    project_id: str,
    request: AssetsExportRequest,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
):
    """
    Export storyboard assets as a flat ZIP file.
    
    Just the images, no folder structure. Useful for importing into
    video editing software.
    """
    # Verify project access
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    export_id = str(uuid.uuid4())
    
    if request.async_mode:
        admin_client = get_admin_client()
        dal = DAL(admin_client)
        storage = StorageService(admin_client)
        
        async def run_export():
            await create_export_job(
                export_id=export_id,
                project_id=project_id,
                format=ExportFormat.ASSETS_ZIP,
                dal=dal,
                storage=storage,
                run_id=request.run_id,
                image_format=request.image_format,
            )
        
        background_tasks.add_task(run_export)
        
        return {
            "success": True,
            "export_id": export_id,
            "status": ExportStatus.PENDING.value,
            "message": "Export started in background",
            "progress": 0.0,
            "current_step": "Initializing",
            "created_at": datetime.now().isoformat(),
        }
    
    else:
        admin_client = get_admin_client()
        dal = DAL(admin_client)
        storage = StorageService(admin_client)
        
        try:
            exporter = ProjectExporter(project_id, dal, storage, run_id=request.run_id)
            data, content_type, filename = await exporter.export_assets_zip(
                format=request.image_format,
            )
            
            export_path = f"{project_id}/exports/{export_id}/{filename}"
            storage.upload_image(
                "uploads",
                project_id,
                f"exports/{export_id}/{filename}",
                data,
                content_type,
            )
            
            download_url = storage.get_signed_url("uploads", export_path, expires_in=7200)
            
            return {
                "success": True,
                "export_id": export_id,
                "status": ExportStatus.COMPLETE.value,
                "message": "Export complete",
                "download_url": download_url,
                "progress": 1.0,
                "current_step": "Complete",
                "file_size": len(data),
                "created_at": datetime.now().isoformat(),
                "completed_at": datetime.now().isoformat(),
            }
        
        except Exception as e:
            logger.exception(f"Assets ZIP export failed: {e}")
            raise HTTPException(status_code=500, detail=str(e))


@router.post("/{project_id}/export/video", response_model=ExportResponse)
async def export_video(
    project_id: str,
    request: VideoExportRequest,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
):
    """
    Export storyboard as a stitched MP4 video.
    
    Uses ffmpeg to create a video from storyboard frames with
    configurable resolution, duration, and transitions.
    """
    # Verify project access
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    # Validate options
    if request.resolution not in ("480p", "720p", "1080p", "4k"):
        raise HTTPException(status_code=400, detail="Invalid resolution")
    
    if request.aspect_ratio not in ("16:9", "9:16", "1:1", "4:3", "4:5"):
        raise HTTPException(status_code=400, detail="Invalid aspect ratio")
    
    export_id = str(uuid.uuid4())
    
    if request.async_mode:
        admin_client = get_admin_client()
        dal = DAL(admin_client)
        storage = StorageService(admin_client)
        
        async def run_export():
            await create_export_job(
                export_id=export_id,
                project_id=project_id,
                format=ExportFormat.VIDEO_MP4,
                dal=dal,
                storage=storage,
                run_id=request.run_id,
                resolution=request.resolution,
                aspect_ratio=request.aspect_ratio,
                fps=request.fps,
                frame_duration=request.frame_duration,
                transition=request.transition,
            )
        
        background_tasks.add_task(run_export)
        
        return {
            "success": True,
            "export_id": export_id,
            "status": ExportStatus.PENDING.value,
            "message": "Video export started in background",
            "progress": 0.0,
            "current_step": "Initializing",
            "created_at": datetime.now().isoformat(),
        }
    
    else:
        admin_client = get_admin_client()
        dal = DAL(admin_client)
        storage = StorageService(admin_client)
        
        try:
            exporter = ProjectExporter(project_id, dal, storage, run_id=request.run_id)
            data, content_type, filename = await exporter.export_video(
                resolution=request.resolution,
                aspect_ratio=request.aspect_ratio,
                fps=request.fps,
                frame_duration=request.frame_duration,
                transition=request.transition,
            )
            
            export_path = f"{project_id}/exports/{export_id}/{filename}"
            storage.upload_image(
                "uploads",
                project_id,
                f"exports/{export_id}/{filename}",
                data,
                content_type,
            )
            
            download_url = storage.get_signed_url("uploads", export_path, expires_in=7200)
            
            return {
                "success": True,
                "export_id": export_id,
                "status": ExportStatus.COMPLETE.value,
                "message": "Video export complete",
                "download_url": download_url,
                "progress": 1.0,
                "current_step": "Complete",
                "file_size": len(data),
                "created_at": datetime.now().isoformat(),
                "completed_at": datetime.now().isoformat(),
            }
        
        except Exception as e:
            logger.exception(f"Video export failed: {e}")
            raise HTTPException(status_code=500, detail=str(e))


@router.get("/{project_id}/exports/{export_id}/status", response_model=ExportStatusResponse)
async def get_export_status(
    project_id: str,
    export_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Get the status of an export job."""
    # Verify project access
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    job = get_export_job(export_id)
    if not job:
        raise HTTPException(status_code=404, detail="Export job not found")
    
    if job.project_id != project_id:
        raise HTTPException(status_code=403, detail="Export does not belong to this project")
    
    return {
        "export_id": job.export_id,
        "status": job.status.value,
        "progress": job.progress,
        "current_step": job.current_step,
        "error_message": job.error_message,
        "download_url": job.download_url,
        "filename": job.metadata.get("filename"),
        "file_size": job.file_size,
        "created_at": job.created_at.isoformat() if job.created_at else "",
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
    }


@router.get("/{project_id}/exports/{export_id}/download")
async def download_export(
    project_id: str,
    export_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Download a completed export directly (bypasses storage upload size limits)."""
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    job = get_export_job(export_id)
    if not job:
        raise HTTPException(status_code=404, detail="Export job not found")

    if job.project_id != project_id:
        raise HTTPException(status_code=403, detail="Export does not belong to this project")

    if job.status != ExportStatus.COMPLETE:
        raise HTTPException(status_code=400, detail="Export is not complete")

    data = getattr(job, "_export_data", None)
    if not data:
        raise HTTPException(status_code=410, detail="Export data expired — please re-export")

    filename = job.metadata.get("filename", f"export_{export_id[:8]}")
    content_type = job.metadata.get("content_type", "application/octet-stream")

    return StreamingResponse(
        io.BytesIO(data),
        media_type=content_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/{project_id}/exports/{export_id}/cancel")
async def cancel_export(
    project_id: str,
    export_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Cancel a running export job."""
    # Verify project access
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    job = get_export_job(export_id)
    if not job:
        raise HTTPException(status_code=404, detail="Export job not found")
    
    if job.project_id != project_id:
        raise HTTPException(status_code=403, detail="Export does not belong to this project")
    
    if cancel_export_job(export_id):
        return {"success": True, "message": "Export cancelled"}
    else:
        return {"success": False, "message": "Export cannot be cancelled (may already be complete)"}


@router.get("/{project_id}/exports")
async def list_exports(
    project_id: str,
    user: UserContext = Depends(get_current_user),
    limit: int = Query(10, ge=1, le=100),
):
    """List recent exports for a project."""
    # Verify project access
    user_dal = AsyncDAL(get_user_client(user.access_token))
    project = await user_dal.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    # Get exports from storage
    storage = StorageService(get_admin_client())
    try:
        export_files = storage.list_files("uploads", f"{project_id}/exports")
        
        exports = []
        for export_dir in export_files[:limit]:
            # Parse export info from path
            exports.append({
                "export_id": export_dir,
                "path": f"{project_id}/exports/{export_dir}",
            })
        
        return {"success": True, "exports": exports, "total": len(exports)}
    
    except Exception as e:
        logger.warning(f"Failed to list exports: {e}")
        return {"success": True, "exports": [], "total": 0}


# Keep legacy export endpoint for backward compatibility
@router.post("/{project_id}/export")
async def legacy_export(
    project_id: str,
    request: dict,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
):
    """Legacy export endpoint - redirects to new endpoints."""
    format = request.get("format", "")

    if format in ("png_zip", "jpeg_zip"):
        new_request = AssetsExportRequest(
            image_format="png" if format == "png_zip" else "jpeg",
            async_mode=request.get("async_mode", True),
        )
        return await export_assets_zip(project_id, new_request, background_tasks, user)

    elif format == "mp4":
        new_request = VideoExportRequest(
            resolution=request.get("resolution", "1080p"),
            aspect_ratio=request.get("aspect_ratio", "16:9"),
            async_mode=request.get("async_mode", True),
        )
        return await export_video(project_id, new_request, background_tasks, user)

    else:
        raise HTTPException(
            status_code=400,
            detail=f"Legacy format '{format}' not supported. Use /api/v2/projects/{{project_id}}/export/ endpoints."
        )
