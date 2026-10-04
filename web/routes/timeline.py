from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile, Header
from pydantic import BaseModel, ConfigDict, Field
from web.checkpoint_authority import CheckpointCommand


class TimelineFrameUpdateRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    duration: float | None = None
    prompt: str | None = None
    dialogueId: str | None = None
    trimStart: float | None = None
    trimEnd: float | None = None


class TimelineExpandRequest(BaseModel):
    direction: str = "after"


class TimelineFrameBatchItem(TimelineFrameUpdateRequest):
    frameId: str


class TimelineFrameBatchRequest(BaseModel):
    frames: list[TimelineFrameBatchItem] = Field(min_length=1, max_length=100)


class TimelineDialogueUpdateRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    text: str | None = None
    character: str | None = None
    startFrame: int | None = None
    endFrame: int | None = None
    duration: float | None = None


class TimelineFrameEditRequest(BaseModel):
    prompt: str


class HeroFrameSelectionRequest(BaseModel):
    frameId: str


@dataclass(frozen=True)
class TimelineRouteDependencies:
    assert_project: Callable[[str], Path]
    workspace_snapshot: Callable[[str], dict[str, Any]]
    continue_workflow_gate: Callable[[str, str], Awaitable[dict[str, Any]]]
    timeline_overrides: Callable[[], dict[str, Any]]
    save_timeline_overrides: Callable[[dict[str, Any]], None]
    set_timeline_frame_prompt: Callable[[str, str, dict[str, Any]], None]
    set_timeline_frame_dialogue: Callable[[str, str | None, dict[str, Any]], None]
    redistribute_dialogue_frames: Callable[..., None]
    set_timeline_frame_duration: Callable[[str, float, dict[str, Any]], None]
    set_timeline_frame_trim: Callable[..., None]
    timeline_prompt_path: Callable[[str, str], Path]
    load_json: Callable[[Path, Any], Any]
    frame_image_path: Callable[[str], str]
    generate_frame_request: Callable[..., Any]
    generate_frame: Callable[[Any], Awaitable[Any]]
    mark_timeline_video_dirty: Callable[..., Awaitable[None]]
    timeline_image_rel_from_url: Callable[[str | None], str | None]
    set_timeline_dialogue_override: Callable[[str, str, Any, dict[str, Any]], None]
    edit_image_request: Callable[..., Any]
    edit_image: Callable[[Any], Awaitable[Any]]
    set_timeline_frame_image: Callable[[str, str, dict[str, Any]], None]
    frame_upload_path: Callable[[Path, str, str], Path]
    sync_project_asset_if_needed: Callable[[Path, str | Path], Awaitable[dict[str, Any] | None]]
    project_file_url: Callable[[str | Path], str]
    ensure_pipeline_catchup: Callable[[str], Awaitable[None]]
    record_timeline_selection: Callable[..., bool] | None = None
    checkpoint_edit_authority: Callable[[str], Awaitable[dict[str, Any]]] | None = None
    publish_checkpoint_edit: Callable[..., Awaitable[dict[str, Any]]] | None = None
    production_output: Callable[[str], Awaitable[dict[str, Any] | None]] | None = None
    assert_edit_authority: Callable[[str], Awaitable[None]] | None = None


def create_timeline_router(deps: TimelineRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{project_id}/timeline")
    async def get_project_timeline(project_id: str) -> Any:
        if deps.production_output:
            projection = await deps.production_output(project_id)
            if projection is not None:
                from pipeline.production.output import apply_production_projection
                return apply_production_projection({}, projection)['timelineFrames']
        return deps.workspace_snapshot(project_id)["timelineFrames"]

    @router.get("/api/projects/{project_id}/timeline/edit-authority")
    async def get_edit_authority(project_id: str) -> dict[str, Any]:
        deps.assert_project(project_id)
        if deps.checkpoint_edit_authority is None:
            raise HTTPException(409, detail={"code": "human_edit_publication_unavailable"})
        return await deps.checkpoint_edit_authority(project_id)

    @router.get("/api/projects/{project_id}/timeline/dialogue")
    async def get_project_timeline_dialogue(project_id: str) -> Any:
        if deps.production_output and await deps.production_output(project_id) is not None:
            # Native clip audio is reviewed with its take. Legacy frame timing
            # cannot be overlaid on different authored clip identities.
            return []
        return deps.workspace_snapshot(project_id)["dialogueBlocks"]

    @router.post("/api/projects/{project_id}/timeline/generate")
    async def generate_project_timeline(project_id: str) -> Any:
        snapshot = await deps.continue_workflow_gate(project_id, "references")
        return snapshot["timelineFrames"]

    @router.post("/api/projects/{project_id}/timeline/approve")
    async def approve_project_timeline(project_id: str, command: CheckpointCommand | None = None) -> Any:
        kwargs = {"command": command} if command is not None else {}
        snapshot = await deps.continue_workflow_gate(project_id, "timeline", **kwargs)
        return snapshot["timelineFrames"]

    async def publish(project_id: str, command_id: str | None, operation: str,
                      payload: dict[str, Any], authority: str | None, content: bytes | None = None) -> dict[str, Any]:
        from web.checkpoint_edit_publication import require_edit_command, require_edit_authority
        command_id = require_edit_command(command_id)
        expected_authority = require_edit_authority(authority)
        deps.assert_project(project_id)
        if deps.publish_checkpoint_edit is None:
            raise HTTPException(409, detail={"code": "human_edit_publication_unavailable"})
        return await deps.publish_checkpoint_edit(
            project_id=project_id, command_id=command_id, operation=operation,
            payload=payload, expected_authority=expected_authority, content=content,
        )

    @router.put("/api/projects/{project_id}/timeline/beats/{beat_id}/hero-frame")
    async def select_beat_hero_frame(project_id: str, beat_id: str, req: HeroFrameSelectionRequest,
        command_id: str | None = Header(None, alias="X-Morpheus-Command-Id"),
        authority: str | None = Header(None, alias="X-Morpheus-Edit-Authority")) -> dict[str, Any]:
        result = await publish(project_id, command_id, "hero", {"beatId": beat_id, **req.model_dump()}, authority)
        return result["value"]

    @router.put("/api/projects/{project_id}/timeline/{frame_id}")
    async def update_project_timeline_frame(project_id: str, frame_id: str, req: TimelineFrameUpdateRequest,
        command_id: str | None = Header(None, alias="X-Morpheus-Command-Id"),
        authority: str | None = Header(None, alias="X-Morpheus-Edit-Authority")) -> dict[str, Any]:
        result = await publish(project_id, command_id, "frame", {"frameId": frame_id, **req.model_dump(exclude_unset=True)}, authority)
        return result["value"]

    @router.put("/api/projects/{project_id}/timeline/frames/batch")
    async def update_project_timeline_frames(project_id: str, req: TimelineFrameBatchRequest,
        command_id: str | None = Header(None, alias="X-Morpheus-Command-Id"),
        authority: str | None = Header(None, alias="X-Morpheus-Edit-Authority")) -> list[dict[str, Any]]:
        result = await publish(project_id, command_id, "frame_batch", req.model_dump(exclude_unset=True), authority)
        return result["value"]

    @router.post("/api/projects/{project_id}/timeline/{frame_id}/regenerate")
    async def regenerate_project_timeline_frame(project_id: str, frame_id: str) -> Any:
        deps.assert_project(project_id)
        raise HTTPException(409, detail={"code": "human_edit_paid_execution_binding_required",
            "message": "Regeneration requires an admitted job with current approval and a held execution fence."})

    @router.delete("/api/projects/{project_id}/timeline/{frame_id}")
    async def remove_project_timeline_frame(project_id: str, frame_id: str,
        command_id: str | None = Header(None, alias="X-Morpheus-Command-Id"),
        authority: str | None = Header(None, alias="X-Morpheus-Edit-Authority")) -> dict[str, bool]:
        await publish(project_id, command_id, "remove", {"frameId": frame_id}, authority)
        return {"ok": True}

    @router.post("/api/projects/{project_id}/timeline/{frame_id}/expand")
    async def expand_project_timeline_frame(project_id: str, frame_id: str, req: TimelineExpandRequest,
        command_id: str | None = Header(None, alias="X-Morpheus-Command-Id"),
        authority: str | None = Header(None, alias="X-Morpheus-Edit-Authority")) -> list[dict[str, Any]]:
        result = await publish(project_id, command_id, "expand", {"frameId": frame_id, **req.model_dump()}, authority)
        return result["value"]

    @router.put("/api/projects/{project_id}/timeline/dialogue/{dialogue_id}")
    async def update_project_timeline_dialogue(project_id: str, dialogue_id: str, req: TimelineDialogueUpdateRequest,
        command_id: str | None = Header(None, alias="X-Morpheus-Command-Id"),
        authority: str | None = Header(None, alias="X-Morpheus-Edit-Authority")) -> dict[str, Any]:
        result = await publish(project_id, command_id, "dialogue", {"dialogueId": dialogue_id, **req.model_dump(exclude_unset=True)}, authority)
        return result["value"]

    @router.post("/api/projects/{project_id}/timeline/{frame_id}/edit")
    async def edit_project_timeline_frame(project_id: str, frame_id: str, req: TimelineFrameEditRequest) -> Any:
        deps.assert_project(project_id)
        raise HTTPException(409, detail={"code": "human_edit_paid_execution_binding_required",
            "message": "Image editing requires an admitted job with current approval and a held execution fence."})

    @router.post("/api/projects/{project_id}/timeline/{frame_id}/upload")
    async def upload_timeline_frame(project_id: str, frame_id: str, image: UploadFile = File(...),
        command_id: str | None = Header(None, alias="X-Morpheus-Command-Id"),
        authority: str | None = Header(None, alias="X-Morpheus-Edit-Authority")) -> dict[str, str]:
        result = await publish(project_id, command_id, "upload", {
            "frameId": frame_id, "filename": image.filename or ".png"}, authority, await image.read())
        return result["value"]

    return router
