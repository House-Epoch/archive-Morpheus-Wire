"""Analysis routes for frame comparison and discrepancy detection."""
from fastapi import APIRouter, HTTPException, BackgroundTasks
from typing import Optional
import uuid

from ...models.analysis import FrameAnalysis, AnalysisRequest, AnalysisProgress
from ...services.analysis_service import AnalysisService
from ...services.reference_service import ReferenceService
from ...services.database_service import DatabaseService
from ...services.script_parser import ScriptParser

router = APIRouter(prefix="/analysis", tags=["analysis"])

# In-memory storage for progress tracking
analyses_db: dict[str, FrameAnalysis] = {}
progress_db: dict[str, AnalysisProgress] = {}

# Services (lazy initialization)
db_service = DatabaseService()
reference_service = ReferenceService()
script_parser = ScriptParser()
analysis_service = AnalysisService(reference_service, None)


@router.post("/start")
async def start_analysis(
    request: AnalysisRequest,
    background_tasks: BackgroundTasks
):
    """Start analysis for frames in a project."""
    project = await db_service.get_project(request.production_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Get frames to analyze from database
    all_frames = await db_service.get_frames_by_project(request.production_id)

    if request.frame_ids:
        frames = [f for f in all_frames if f.id in request.frame_ids]
    else:
        frames = [f for f in all_frames
                  if f.status == "pending" or request.force_reanalyze]

    if not frames:
        raise HTTPException(status_code=400, detail="No frames to analyze")

    # Create progress tracker
    progress = AnalysisProgress(
        production_id=request.production_id,
        total_frames=len(frames),
        completed_frames=0,
        status="queued"
    )
    progress_db[request.production_id] = progress

    # Start background analysis
    background_tasks.add_task(
        run_analysis,
        request.production_id,
        frames,
        project.script_content
    )

    return {
        "message": "Analysis started",
        "production_id": request.production_id,
        "frame_count": len(frames)
    }


async def run_analysis(production_id: str, frames: list, script_content: Optional[str]):
    """Background task to run analysis on frames."""
    progress = progress_db.get(production_id)
    if not progress:
        return

    progress.status = "in_progress"

    # Parse script if available
    scenes = []
    if script_content:
        try:
            result = script_parser.parse_script(script_content, production_id)
            scenes = result.scenes
        except Exception:
            pass

    all_frames = await db_service.get_frames_by_project(production_id)

    for frame in frames:
        progress.current_frame_id = frame.id
        await db_service.update_frame(frame.id, status="analyzing")

        try:
            analysis = await analysis_service.analyze_frame(
                frame, all_frames, scenes
            )
            analysis.id = str(uuid.uuid4())
            analyses_db[analysis.id] = analysis

            # Update frame status based on discrepancies
            new_status = "needs_edit" if analysis.discrepancies else "verified"
            await db_service.update_frame(frame.id, status=new_status)

            progress.completed_frames += 1

        except Exception as e:
            await db_service.update_frame(frame.id, status="pending")
            progress.error_message = str(e)

    progress.status = "completed"
    progress.current_frame_id = None


@router.get("/progress/{production_id}", response_model=AnalysisProgress)
async def get_analysis_progress(production_id: str):
    """Get analysis progress for a production."""
    if production_id not in progress_db:
        raise HTTPException(status_code=404, detail="No analysis in progress")
    return progress_db[production_id]


@router.get("/results", response_model=list[FrameAnalysis])
async def list_analyses(
    production_id: Optional[str] = None,
    frame_id: Optional[str] = None,
    has_discrepancies: Optional[bool] = None
):
    """List analysis results."""
    results = list(analyses_db.values())
    
    if production_id:
        results = [a for a in results if a.production_id == production_id]
    if frame_id:
        results = [a for a in results if a.frame_id == frame_id]
    if has_discrepancies is not None:
        if has_discrepancies:
            results = [a for a in results if a.discrepancies]
        else:
            results = [a for a in results if not a.discrepancies]
    
    return results


@router.get("/results/{analysis_id}", response_model=FrameAnalysis)
async def get_analysis(analysis_id: str):
    """Get a specific analysis result."""
    if analysis_id not in analyses_db:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return analyses_db[analysis_id]


@router.get("/frame/{frame_id}", response_model=FrameAnalysis)
async def get_frame_analysis(frame_id: str):
    """Get analysis for a specific frame."""
    for analysis in analyses_db.values():
        if analysis.frame_id == frame_id:
            return analysis
    raise HTTPException(status_code=404, detail="No analysis found for this frame")

