"""Frame management routes."""
from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from typing import Optional
import re
import io

from ...models.entities import Frame
from ...services.database_service import DatabaseService

router = APIRouter(prefix="/frames", tags=["frames"])

# Initialize services
db_service = DatabaseService()

# Frame filename pattern: scene.frame.suffix.ext (e.g., 4.1.cA.png or 4.1.png)
FRAME_PATTERN = re.compile(r'^(\d+)\.(\d+)(?:\.([a-zA-Z]+))?\.(png|jpg|jpeg|webp)$', re.IGNORECASE)


def parse_frame_filename(filename: str) -> Optional[dict]:
    """Parse frame filename to extract scene and frame numbers."""
    match = FRAME_PATTERN.match(filename)
    if match:
        scene, frame_in_scene, suffix, ext = match.groups()
        scene_num = int(scene)
        frame_in = int(frame_in_scene)
        return {
            "scene_number": scene_num,
            "frame_number": scene_num * 1000 + frame_in,
            "frame_in_scene": frame_in,
            "suffix": suffix,
            "extension": ext
        }
    return None


@router.post("/", response_model=Frame)
async def upload_frame(
    project_id: str = Form(...),
    file: UploadFile = File(...)
):
    """Upload a single frame to a project."""
    parsed = parse_frame_filename(file.filename)
    if not parsed:
        raise HTTPException(
            status_code=400,
            detail="Invalid frame filename. Expected: scene.frame.png or scene.frame.suffix.png (e.g., 4.1.png or 4.1.cA.png)"
        )

    # Read file content
    content = await file.read()

    # Upload to Supabase Storage
    storage_path = f"projects/{project_id}/frames/{file.filename}"
    file_url = await db_service.upload_file("frames", storage_path, content)

    # Create frame record
    frame = Frame(
        production_id=project_id,
        scene_number=parsed["scene_number"],
        frame_number=parsed["frame_number"],
        frame_in_scene=parsed["frame_in_scene"],
        suffix=parsed["suffix"],
        file_path=storage_path,
        file_url=file_url,
        original_filename=file.filename,
        status="pending"
    )

    frame = await db_service.create_frame(frame)
    await db_service.increment_frame_count(project_id)

    return frame


@router.post("/batch", response_model=list[Frame])
async def upload_frames_batch(
    project_id: str = Form(...),
    files: list[UploadFile] = File(...)
):
    """Upload multiple frames at once."""
    frames = []
    errors = []

    for file in files:
        parsed = parse_frame_filename(file.filename)
        if not parsed:
            errors.append(f"Skipped {file.filename}: invalid format")
            continue

        # Read file content
        content = await file.read()

        # Upload to Supabase Storage
        storage_path = f"projects/{project_id}/frames/{file.filename}"
        file_url = await db_service.upload_file("frames", storage_path, content)

        # Create frame record
        frame = Frame(
            production_id=project_id,
            scene_number=parsed["scene_number"],
            frame_number=parsed["frame_number"],
            frame_in_scene=parsed["frame_in_scene"],
            suffix=parsed["suffix"],
            file_path=storage_path,
            file_url=file_url,
            original_filename=file.filename,
            status="pending"
        )

        frame = await db_service.create_frame(frame)
        frames.append(frame)

    if frames:
        await db_service.increment_frame_count(project_id, len(frames))

    return frames


@router.get("/", response_model=list[Frame])
async def list_frames(
    project_id: Optional[str] = None,
    scene_number: Optional[int] = None,
    status: Optional[str] = None
):
    """List frames with optional filters."""
    if not project_id:
        raise HTTPException(status_code=400, detail="project_id is required")

    frames = await db_service.get_frames_by_project(project_id)

    if scene_number:
        frames = [f for f in frames if f.scene_number == scene_number]
    if status:
        frames = [f for f in frames if f.status == status]

    return sorted(frames, key=lambda f: f.frame_number)


@router.get("/{frame_id}", response_model=Frame)
async def get_frame(frame_id: str):
    """Get a specific frame."""
    # Query from database
    result = db_service.client.table("frames").select("*").eq("id", frame_id).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Frame not found")
    return db_service._row_to_frame(result.data[0])


@router.get("/{frame_id}/image")
async def get_frame_image(frame_id: str):
    """Get the frame image file from storage."""
    result = db_service.client.table("frames").select("*").eq("id", frame_id).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Frame not found")

    frame = result.data[0]
    storage_path = frame.get("storage_path") or frame.get("file_path")

    # Get signed URL for the file
    url = await db_service.get_file_url("frames", storage_path)

    # Redirect to the signed URL or return the URL
    return {"url": url}


@router.patch("/{frame_id}/status")
async def update_frame_status(frame_id: str, status: str = Form(...)):
    """Update frame status."""
    valid_statuses = ["pending", "analyzing", "needs_edit", "editing", "verified", "approved"]
    if status not in valid_statuses:
        raise HTTPException(status_code=400, detail=f"Invalid status. Must be one of: {valid_statuses}")

    frame = await db_service.update_frame(frame_id, status=status)
    if not frame:
        raise HTTPException(status_code=404, detail="Frame not found")

    return frame

