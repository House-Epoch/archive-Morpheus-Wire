from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel
from web.checkpoint_authority import CheckpointCommand


class TimelineFrameUpdateRequest(BaseModel):
    duration: float | None = None
    prompt: str | None = None
    dialogueId: str | None = None
    trimStart: float | None = None
    trimEnd: float | None = None


class TimelineExpandRequest(BaseModel):
    direction: str = "after"


class TimelineDialogueUpdateRequest(BaseModel):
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

    @router.put("/api/projects/{project_id}/timeline/beats/{beat_id}/hero-frame")
    async def select_beat_hero_frame(
        project_id: str,
        beat_id: str,
        req: HeroFrameSelectionRequest,
    ) -> dict[str, Any]:
        deps.assert_project(project_id)
        if deps.assert_edit_authority:
            await deps.assert_edit_authority(project_id)
        snapshot = deps.workspace_snapshot(project_id)
        beat_set = next(
            (item for item in snapshot.get("beatFrameSets") or [] if item.get("beatId") == beat_id),
            None,
        )
        if beat_set is None:
            raise HTTPException(status_code=404, detail=f"Beat '{beat_id}' not found")
        if req.frameId not in set(beat_set.get("frameIds") or []):
            raise HTTPException(status_code=400, detail="Hero frame must belong to the selected beat")
        frame = next(
            (item for item in snapshot.get("timelineFrames") or [] if item.get("id") == req.frameId),
            None,
        )
        if not frame or frame.get("status") != "complete" or not frame.get("imageUrl"):
            raise HTTPException(status_code=409, detail="Hero frame is not committed and ready")

        overrides = deps.timeline_overrides()
        hero_by_beat = dict(overrides.get("heroFrameByBeat") or {})
        hero_by_beat[beat_id] = req.frameId
        overrides["heroFrameByBeat"] = hero_by_beat
        deps.save_timeline_overrides(overrides)
        if deps.record_timeline_selection is not None:
            deps.record_timeline_selection(
                project_id=project_id,
                beat_id=beat_id,
                frame_id=req.frameId,
                graph_content_hash=str(
                    snapshot.get("graphContentHash")
                    or (snapshot.get("graph") or {}).get("contentHash")
                    or ""
                ),
            )
        await deps.mark_timeline_video_dirty(
            "timeline_hero_frame_changed",
            source="ui_timeline_hero_selection",
            subject_id=beat_id,
        )
        refreshed = deps.workspace_snapshot(project_id)
        return next(
            item for item in refreshed.get("beatFrameSets") or [] if item.get("beatId") == beat_id
        )

    @router.put("/api/projects/{project_id}/timeline/{frame_id}")
    async def update_project_timeline_frame(
        project_id: str,
        frame_id: str,
        req: TimelineFrameUpdateRequest,
    ) -> dict[str, Any]:
        deps.assert_project(project_id)
        if deps.assert_edit_authority:
            await deps.assert_edit_authority(project_id)
        overrides = deps.timeline_overrides()
        snapshot_before = deps.workspace_snapshot(project_id)
        current_frame = next((item for item in snapshot_before["timelineFrames"] if item["id"] == frame_id), None)
        if not current_frame:
            raise HTTPException(status_code=404, detail=f"Frame '{frame_id}' not found")

        previous_dialogue_id = current_frame.get("dialogueId")
        if req.prompt is not None:
            deps.set_timeline_frame_prompt(frame_id, req.prompt, overrides)

        if req.dialogueId is not None:
            new_dialogue_id = req.dialogueId or None
            if previous_dialogue_id and previous_dialogue_id != new_dialogue_id:
                previous_dialogue = next(
                    (item for item in snapshot_before["dialogueBlocks"] if item["id"] == previous_dialogue_id),
                    None,
                )
                if previous_dialogue and len(previous_dialogue.get("linkedFrameIds") or []) <= 1:
                    raise HTTPException(status_code=400, detail="A dialogue block must keep at least one linked frame")
            deps.set_timeline_frame_dialogue(frame_id, new_dialogue_id, overrides)
            if previous_dialogue_id and previous_dialogue_id != new_dialogue_id:
                deps.redistribute_dialogue_frames(project_id, previous_dialogue_id, overrides)
            if new_dialogue_id:
                deps.redistribute_dialogue_frames(project_id, new_dialogue_id, overrides)

        if req.duration is not None:
            if previous_dialogue_id and req.dialogueId is None:
                deps.redistribute_dialogue_frames(
                    project_id,
                    previous_dialogue_id,
                    overrides,
                    pinned_frame_id=frame_id,
                    pinned_duration=req.duration,
                )
            elif req.dialogueId:
                new_dialogue_id = req.dialogueId or None
                if new_dialogue_id:
                    deps.redistribute_dialogue_frames(
                        project_id,
                        new_dialogue_id,
                        overrides,
                        pinned_frame_id=frame_id,
                        pinned_duration=req.duration,
                    )
                else:
                    deps.set_timeline_frame_duration(frame_id, req.duration, overrides)
            else:
                deps.set_timeline_frame_duration(frame_id, req.duration, overrides)

        if req.trimStart is not None or req.trimEnd is not None:
            deps.set_timeline_frame_trim(
                frame_id,
                overrides,
                trim_start=req.trimStart,
                trim_end=req.trimEnd,
            )

        deps.save_timeline_overrides(overrides)
        await deps.ensure_pipeline_catchup(project_id)

        timeline = deps.workspace_snapshot(project_id)["timelineFrames"]
        frame = next((item for item in timeline if item["id"] == frame_id), None)
        if not frame:
            raise HTTPException(status_code=404, detail=f"Frame '{frame_id}' not found")
        return frame

    @router.post("/api/projects/{project_id}/timeline/{frame_id}/regenerate")
    async def regenerate_project_timeline_frame(project_id: str, frame_id: str) -> Any:
        deps.assert_project(project_id)
        if deps.assert_edit_authority:
            await deps.assert_edit_authority(project_id)
        overrides = deps.timeline_overrides()
        expanded = next((item for item in overrides.get("expandedFrames") or [] if item.get("id") == frame_id), None)
        source_frame_id = expanded.get("sourceFrameId") if expanded else frame_id

        image_prompt_path = deps.timeline_prompt_path(source_frame_id, "image")
        prompt_data = deps.load_json(image_prompt_path, {})
        if not prompt_data:
            raise HTTPException(status_code=404, detail=f"Prompt data for frame '{frame_id}' not found")

        prompt_text = expanded.get("prompt") if expanded else prompt_data.get("prompt")
        output_rel = deps.frame_image_path(frame_id)
        request = deps.generate_frame_request(
            prompt=prompt_text or prompt_data.get("prompt") or "",
            size=prompt_data.get("size") or "landscape_16_9",
            output_path=output_rel,
            output_format="png",
            reference_images=list(prompt_data.get("reference_images") or prompt_data.get("ref_images") or []),
            frame_id=frame_id,
            phase="ui_regenerate_frame",
        )
        result = await deps.generate_frame(request)

        if expanded is not None:
            expanded["imageRel"] = output_rel
            deps.save_timeline_overrides(overrides)

        await deps.mark_timeline_video_dirty(
            "timeline_frame_regenerated",
            source="ui_timeline_regenerate",
            subject_id=frame_id,
        )
        await deps.ensure_pipeline_catchup(project_id)

        timeline = deps.workspace_snapshot(project_id)["timelineFrames"]
        frame = next((item for item in timeline if item["id"] == frame_id), None)
        return frame or result

    @router.delete("/api/projects/{project_id}/timeline/{frame_id}")
    async def remove_project_timeline_frame(project_id: str, frame_id: str) -> dict[str, bool]:
        deps.assert_project(project_id)
        if deps.assert_edit_authority:
            await deps.assert_edit_authority(project_id)
        overrides = deps.timeline_overrides()
        snapshot = deps.workspace_snapshot(project_id)
        current_frame = next((item for item in snapshot["timelineFrames"] if item["id"] == frame_id), None)
        if not current_frame:
            raise HTTPException(status_code=404, detail=f"Frame '{frame_id}' not found")
        dialogue_id = current_frame.get("dialogueId")
        if dialogue_id:
            dialogue = next((item for item in snapshot["dialogueBlocks"] if item["id"] == dialogue_id), None)
            if dialogue and len(dialogue.get("linkedFrameIds") or []) <= 1:
                raise HTTPException(status_code=400, detail="A dialogue block must keep at least one linked frame")

        expanded_frames = overrides.get("expandedFrames") or []
        existing_len = len(expanded_frames)
        overrides["expandedFrames"] = [item for item in expanded_frames if item.get("id") != frame_id]
        if len(overrides["expandedFrames"]) == existing_len:
            hidden = set(overrides.get("hiddenFrameIds") or [])
            hidden.add(frame_id)
            overrides["hiddenFrameIds"] = sorted(hidden)
        if dialogue_id:
            deps.redistribute_dialogue_frames(project_id, dialogue_id, overrides)
        deps.save_timeline_overrides(overrides)
        await deps.ensure_pipeline_catchup(project_id)
        return {"ok": True}

    @router.post("/api/projects/{project_id}/timeline/{frame_id}/expand")
    async def expand_project_timeline_frame(
        project_id: str,
        frame_id: str,
        req: TimelineExpandRequest,
    ) -> list[dict[str, Any]]:
        deps.assert_project(project_id)
        if deps.assert_edit_authority:
            await deps.assert_edit_authority(project_id)
        direction = "before" if str(req.direction).lower() == "before" else "after"
        timeline = deps.workspace_snapshot(project_id)["timelineFrames"]
        source_frame = next((item for item in timeline if item["id"] == frame_id), None)
        if not source_frame:
            raise HTTPException(status_code=404, detail=f"Frame '{frame_id}' not found")

        overrides = deps.timeline_overrides()
        expanded_frames = overrides.get("expandedFrames") or []
        suffix = len(expanded_frames) + 1
        new_id = f"{frame_id}_{direction}_{suffix:02d}"
        image_rel = deps.timeline_image_rel_from_url(source_frame.get("imageUrl"))

        expanded_frames.append(
            {
                "id": new_id,
                "sourceFrameId": source_frame.get("sourceFrameId") or frame_id,
                "storyboardId": source_frame.get("storyboardId"),
                "direction": direction,
                "prompt": source_frame.get("prompt") or "",
                "duration": source_frame.get("duration") or 5,
                "dialogueId": source_frame.get("dialogueId"),
                "imageRel": image_rel,
            }
        )
        overrides["expandedFrames"] = expanded_frames
        deps.save_timeline_overrides(overrides)
        await deps.ensure_pipeline_catchup(project_id)

        refreshed = deps.workspace_snapshot(project_id)["timelineFrames"]
        return [item for item in refreshed if item["id"] == new_id]

    @router.put("/api/projects/{project_id}/timeline/dialogue/{dialogue_id}")
    async def update_project_timeline_dialogue(
        project_id: str,
        dialogue_id: str,
        req: TimelineDialogueUpdateRequest,
    ) -> dict[str, Any]:
        deps.assert_project(project_id)
        if deps.assert_edit_authority:
            await deps.assert_edit_authority(project_id)
        overrides = deps.timeline_overrides()
        if req.text is not None:
            deps.set_timeline_dialogue_override(dialogue_id, "text", req.text, overrides)
        if req.character is not None:
            deps.set_timeline_dialogue_override(dialogue_id, "character", req.character, overrides)
        if req.startFrame is not None:
            deps.set_timeline_dialogue_override(dialogue_id, "startFrame", req.startFrame, overrides)
        if req.endFrame is not None:
            deps.set_timeline_dialogue_override(dialogue_id, "endFrame", req.endFrame, overrides)
        if req.duration is not None:
            deps.set_timeline_dialogue_override(dialogue_id, "duration", max(0.5, float(req.duration)), overrides)
            deps.redistribute_dialogue_frames(project_id, dialogue_id, overrides)
        deps.save_timeline_overrides(overrides)
        await deps.ensure_pipeline_catchup(project_id)
        dialogue = deps.workspace_snapshot(project_id)["dialogueBlocks"]
        block = next((item for item in dialogue if item["id"] == dialogue_id), None)
        if not block:
            raise HTTPException(status_code=404, detail=f"Dialogue '{dialogue_id}' not found")
        return block

    @router.post("/api/projects/{project_id}/timeline/{frame_id}/edit")
    async def edit_project_timeline_frame(
        project_id: str,
        frame_id: str,
        req: TimelineFrameEditRequest,
    ) -> Any:
        deps.assert_project(project_id)
        if deps.assert_edit_authority:
            await deps.assert_edit_authority(project_id)
        if not req.prompt.strip():
            raise HTTPException(status_code=400, detail="Edit prompt is required")

        timeline = deps.workspace_snapshot(project_id)["timelineFrames"]
        frame = next((item for item in timeline if item["id"] == frame_id), None)
        if not frame:
            raise HTTPException(status_code=404, detail=f"Frame '{frame_id}' not found")
        image_rel = deps.timeline_image_rel_from_url(frame.get("imageUrl"))
        if not image_rel:
            raise HTTPException(status_code=400, detail="Frame has no image to edit")

        source_frame_id = frame.get("sourceFrameId") or frame_id
        image_prompt = deps.load_json(deps.timeline_prompt_path(source_frame_id, "image"), {})
        base_prompt = str(image_prompt.get("prompt") or frame.get("prompt") or "").strip()
        edit_prompt = req.prompt.strip()
        if base_prompt:
            edit_prompt = (
                f"{edit_prompt}\n\n"
                f"Preserve continuity with the existing frame. Original frame intent:\n{base_prompt[:2000]}"
            )

        output_rel = deps.frame_image_path(frame_id)
        request = deps.edit_image_request(
            input_path=image_rel,
            prompt=edit_prompt,
            size=image_prompt.get("size") or "landscape_16_9",
            output_path=output_rel,
            output_format="png",
            phase="ui_edit_frame",
        )
        result = await deps.edit_image(request)

        overrides = deps.timeline_overrides()
        deps.set_timeline_frame_image(frame_id, output_rel, overrides)
        deps.save_timeline_overrides(overrides)
        await deps.ensure_pipeline_catchup(project_id)

        refreshed = deps.workspace_snapshot(project_id)["timelineFrames"]
        updated = next((item for item in refreshed if item["id"] == frame_id), None)
        return updated or result

    @router.post("/api/projects/{project_id}/timeline/{frame_id}/upload")
    async def upload_timeline_frame(
        project_id: str,
        frame_id: str,
        image: UploadFile = File(...),
    ) -> dict[str, str]:
        project_dir = deps.assert_project(project_id)
        if deps.assert_edit_authority:
            await deps.assert_edit_authority(project_id)
        target = deps.frame_upload_path(project_dir, frame_id, image.filename or ".png")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(await image.read())
        await deps.sync_project_asset_if_needed(project_dir, target.relative_to(project_dir))
        from web.media_tools_service import attach_story_atom_frame_image

        attach_story_atom_frame_image(
            project_dir,
            frame_id,
            target.relative_to(project_dir).as_posix(),
        )
        overrides = deps.timeline_overrides()
        for item in overrides.get("expandedFrames") or []:
            if item.get("id") == frame_id:
                item["imageRel"] = target.relative_to(project_dir).as_posix()
                deps.save_timeline_overrides(overrides)
                break
        await deps.mark_timeline_video_dirty(
            "timeline_frame_uploaded",
            source="ui_timeline_upload",
            subject_id=frame_id,
        )
        await deps.ensure_pipeline_catchup(project_id)
        return {"imageUrl": deps.project_file_url(target.relative_to(project_dir))}

    return router
