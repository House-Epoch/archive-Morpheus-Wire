"""Media-tools bridge routes — operation dispatch + per-frame actions.

Operation surface (long-running, job-dispatch):
  POST /bridge/projects/{project_id}/operations/mass_edit
       body: MassEditBridgeRequest (scope, chunk_size)
       returns 202 {job_id, status_url}

  GET  /bridge/projects/{project_id}/operations/{job_id}
       returns {status, progress, message, result, ...} from pipeline_jobs

Per-frame surface (sync, single-frame ops complete in seconds):
  POST /bridge/projects/{project_id}/frames/{frame_id}/edit
       body: {user_prompt}
       returns 200 EditMediaResult (committed to head, prior archived)

  POST /bridge/projects/{project_id}/frames/{frame_id}/regenerate
       body: {prompt?, reuse_seed?}
       returns 200 EditMediaResult (committed)

  POST /bridge/projects/{project_id}/frames/{frame_id}/revert
       body: {steps_back?}
       returns 200 {head_rel_path, revisions_remaining, reverted}

Auth and ownership follow the same pattern as the cover bridge:
require_authenticated_user → resolve_authorized_project_dir.
"""

from __future__ import annotations

import base64
import mimetypes
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import FastAPI, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, model_validator

from media.paths import frame_image_path, frame_video_path
from pipeline.agent.context.read_creative_brief import read_creative_brief  # noqa: F401  (kept for symmetry)
from pipeline.agent.context.read_timeline_state import read_timeline_state
from pipeline.agent.operations.mass_edit.commit import EditPair, commit_chunk_edits
from pipeline.agent.operations.mass_edit.runner import (
    dispatch_mass_edit_job,
    get_mass_edit_job,
)
from pipeline.agent.operations.media_tools.revisions import (
    ensure_media_head_local,
    restore_revision_at_index,
    revision_paths,
    sync_media_head_to_cloud,
)
from pipeline.agent.operations.media_tools.sidecar import resolve_sidecar_url
from pipeline.agent.operations.mass_edit.schema import FrameScope, MassEditInput
from pipeline.agent.skills.media_tools._schema import MediaRef
from pipeline.agent.skills.media_tools.edit_media import (
    EditMediaInput,
    run_edit_media,
)
from pipeline.agent.skills.media_tools.extend_clip import (
    ExtendClipInput,
    run_extend_clip,
)
from pipeline.agent.skills.media_tools.add_frame import (
    AddFrameInput,
    run_add_frame,
)
from pipeline.agent.skills.media_tools.transition_clips import (
    TransitionClipsInput,
    run_transition_clips,
)
from pipeline.agent.skills.media_tools.regenerate_media import (
    RegenerateMediaInput,
    run_regenerate_media,
)
from pipeline.agent.skills.media_tools.revert_media import (
    RevertMediaInput,
    run_revert_media,
)
from pipeline.agent.skills.media_tools.transform_media import (
    TransformMediaInput,
    TransformMediaResult,
    run_transform_media,
)
from persistence.media_revisions_audit import record_revision_event
from web.workspace_state import invalidate_workspace_snapshot_cache


async def _resolve_sidecar_url(project_id: str, project_dir: Path) -> str:
    return await resolve_sidecar_url(project_id, project_dir)


def _frame_prompt_from_timeline(project_id: str, project_dir: Path, frame_id: str) -> str | None:
    snap = read_timeline_state(project_id, project_dir)
    for frame in snap.body.get("frames") or []:
        fid = frame.get("id") or frame.get("frameId") or frame.get("frame_id")
        if fid == frame_id:
            prompt = frame.get("prompt") or frame.get("prompt_text") or ""
            return prompt or None
    return None


async def _require_media_head(project_dir: Path, rel_path: str, missing_detail: str) -> Path:
    try:
        return await ensure_media_head_local(project_dir, rel_path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=missing_detail) from exc


async def _sync_committed_head(project_dir: Path, rel_path: str) -> None:
    try:
        await sync_media_head_to_cloud(project_dir, rel_path)
    except FileNotFoundError:
        return


async def _sync_add_frame_outputs(
    project_dir: Path,
    *,
    output_rel_path: str,
    inserted_in_manifest: bool,
    inserted_in_graph: bool,
) -> None:
    await _sync_committed_head(project_dir, output_rel_path)
    if inserted_in_manifest:
        await _sync_committed_head(project_dir, "project_manifest.json")
    if inserted_in_graph:
        await _sync_committed_head(project_dir, "graph/narrative_graph.json")


async def _sync_transition_output(project_dir: Path, output_rel_path: str) -> None:
    await _sync_committed_head(project_dir, output_rel_path)


async def _commit_and_sync_transition_outputs(
    project_dir: Path,
    *,
    left_head_rel_path: str,
    right_head_rel_path: str,
    new_left_rel_path: str,
    new_right_rel_path: str,
    transition_rel_path: str,
) -> Any:
    outcome = commit_chunk_edits(
        project_dir,
        [
            EditPair(head_rel_path=left_head_rel_path, new_artifact_rel_path=new_left_rel_path),
            EditPair(head_rel_path=right_head_rel_path, new_artifact_rel_path=new_right_rel_path),
        ],
    )
    if outcome.failed_pairs:
        raise RuntimeError("; ".join(reason for _, reason in outcome.failed_pairs))
    await _sync_committed_head(project_dir, left_head_rel_path)
    await _sync_committed_head(project_dir, right_head_rel_path)
    await _sync_transition_output(project_dir, transition_rel_path)
    return outcome


class MassEditBridgeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["all_frames"] | FrameScope = "all_frames"
    chunk_size: int = Field(default=8, ge=1, le=8)


class EditFrameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_prompt: str = Field(min_length=1)


class RegenerateFrameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str | None = None
    reuse_seed: bool = False
    seed: int | None = None


class RevertFrameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    steps_back: int = Field(default=1, ge=1, le=1)


class ExtendClipRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    extend_seconds: float = Field(gt=0, le=15)
    prompt: str = ""


class AddFrameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(min_length=1)
    after_frame_id: str | None = None
    before_frame_id: str | None = None
    size: str = "landscape_16_9"


class TransitionClipsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    left_frame_id: str
    right_frame_id: str
    duration_seconds: float = Field(default=-1.0, description="-1 lets seedance choose; otherwise 4..15 seconds")
    user_prompt: str = Field(default="", description="Optional additional direction; hidden instruction is baked in")

    @model_validator(mode="after")
    def validate_duration_seconds(self) -> "TransitionClipsRequest":
        if self.duration_seconds != -1.0 and not 4 <= self.duration_seconds <= 15:
            raise ValueError("duration_seconds must be -1 or between 4 and 15 seconds")
        return self


class TransformMediaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Source: choose ONE of frame_id (resolves to head image/video) or
    # source_rel_path (any file under project_dir). Frame mode is the
    # studio UX; rel_path is for ad-hoc transforms via the agent.
    frame_id: str | None = None
    source_rel_path: str | None = None
    kind: Literal[
        "aspect_ratio", "video_codec", "image_format",
        "thumbnail", "strip_audio", "extract_audio",
    ]

    # Kind-specific options (all optional; defaults match the skill)
    target_aspect: str | None = None
    aspect_mode: Literal["pad", "crop", "stretch"] = "pad"
    pad_color: str = "black"
    target_video_codec: Literal["h264", "h265", "vp9", "prores"] = "h264"
    keep_audio: bool = True
    target_audio_codec: Literal["aac", "mp3", "wav", "opus"] = "aac"
    target_image_format: Literal["png", "jpg", "jpeg", "webp"] = "webp"
    image_quality: int = Field(default=85, ge=1, le=100)
    thumbnail_at_seconds: float = Field(default=0.0, ge=0.0)
    thumbnail_width: int | None = Field(default=None, ge=1, le=4096)
    media_kind: Literal["image", "video"] = "image"  # used when frame_id is provided


def register_media_tools_routes(app: FastAPI) -> None:
    # Imports are local to dodge gateway_app ↔ routes circular-import risk
    # during module load. Resolved at registration time.
    from web.gateway_app import (
        require_authenticated_user,
        resolve_authorized_project_dir,
    )

    @app.post(
        "/bridge/projects/{project_id}/operations/mass_edit",
        status_code=status.HTTP_202_ACCEPTED,
    )
    async def bridge_run_mass_edit(
        project_id: str,
        request: Request,
        body: MassEditBridgeRequest,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
        owner_email = str(user.get("email") or "")
        if not owner_user_id:
            raise HTTPException(status_code=401, detail="missing user id")

        project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)

        inp = MassEditInput(
            project_id=project_id,
            scope=body.scope,
            chunk_size=body.chunk_size,
        )
        try:
            job_key = await dispatch_mass_edit_job(
                inp=inp,
                project_dir=project_dir,
                owner_user_id=owner_user_id,
                owner_email=owner_email,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc))

        return {
            "job_id": job_key,
            "status_url": f"/bridge/projects/{project_id}/operations/{job_key}",
        }

    @app.get("/bridge/projects/{project_id}/operations/{job_id}")
    async def bridge_get_operation_status(
        project_id: str,
        job_id: str,
        request: Request,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
        if not owner_user_id:
            raise HTTPException(status_code=401, detail="missing user id")

        # Ownership check — raises 404 if the project isn't owned by this user.
        await resolve_authorized_project_dir(owner_user_id, project_id)

        row = await get_mass_edit_job(project_id, job_id)
        if row is None:
            raise HTTPException(status_code=404, detail="job not found")

        return {
            "job_id": job_id,
            "project_id": project_id,
            "status": row.get("status"),
            "progress": row.get("progress"),
            "message": row.get("message"),
            "result": row.get("result") or {},
            "updated_at": row.get("updated_at"),
            "completed_at": row.get("completed_at"),
        }

    @app.post("/bridge/projects/{project_id}/frames/{frame_id}/edit")
    async def bridge_edit_frame(
        project_id: str,
        frame_id: str,
        request: Request,
        body: EditFrameRequest,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
        if not owner_user_id:
            raise HTTPException(status_code=401, detail="missing user id")
        project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)

        head_rel = frame_image_path(frame_id)
        await _require_media_head(project_dir, head_rel, f"frame {frame_id} has no head image")

        sidecar_url = await _resolve_sidecar_url(project_id, project_dir)
        media_ref = MediaRef(
            project_id=project_id,
            media_id=f"frame:{frame_id}",
            kind="image",
            rel_path=head_rel,
        )
        async with httpx.AsyncClient(timeout=300.0) as http_client:
            skill_result = await run_edit_media(
                inp=EditMediaInput(media_ref=media_ref, user_prompt=body.user_prompt),
                project_dir=project_dir,
                sidecar_url=sidecar_url,
                http_client=http_client,
            )
        outcome = commit_chunk_edits(
            project_dir,
            [EditPair(head_rel_path=head_rel, new_artifact_rel_path=skill_result.output_rel_path)],
        )
        if outcome.failed_pairs:
            raise HTTPException(
                status_code=500,
                detail=f"commit failed: {outcome.failed_pairs[0][1]}",
            )
        await _sync_committed_head(project_dir, head_rel)
        await record_revision_event(
            project_id=project_id,
            media_id=f"frame:{frame_id}",
            head_rel_path=head_rel,
            owner_user_id=owner_user_id,
            local_rel_path=head_rel,
            prompt=body.user_prompt,
            model=skill_result.model,
            prediction_id=skill_result.prediction_id,
            manifest_commit_id=outcome.commit_id,
            origin="media_tools",
        )
        return {
            "frame_id": frame_id,
            "head_rel_path": head_rel,
            "artifact_id": skill_result.artifact_id,
            "prediction_id": skill_result.prediction_id,
            "model": skill_result.model,
            "manifest_commit_id": outcome.commit_id,
        }

    @app.post("/bridge/projects/{project_id}/frames/{frame_id}/regenerate")
    async def bridge_regenerate_frame(
        project_id: str,
        frame_id: str,
        request: Request,
        body: RegenerateFrameRequest,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
        if not owner_user_id:
            raise HTTPException(status_code=401, detail="missing user id")
        project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)

        head_rel = frame_image_path(frame_id)
        await _require_media_head(project_dir, head_rel, f"frame {frame_id} has no head image")

        prompt = body.prompt or _frame_prompt_from_timeline(project_id, project_dir, frame_id)
        if not prompt:
            raise HTTPException(
                status_code=400,
                detail=f"frame {frame_id} has no prompt; pass prompt explicitly in the request body",
            )

        sidecar_url = await _resolve_sidecar_url(project_id, project_dir)
        media_ref = MediaRef(
            project_id=project_id,
            media_id=f"frame:{frame_id}",
            kind="image",
            rel_path=head_rel,
        )
        async with httpx.AsyncClient(timeout=300.0) as http_client:
            skill_result = await run_regenerate_media(
                inp=RegenerateMediaInput(
                    media_ref=media_ref,
                    prompt=prompt,
                    reuse_seed=body.reuse_seed,
                    seed=body.seed,
                ),
                project_dir=project_dir,
                sidecar_url=sidecar_url,
                http_client=http_client,
            )
        outcome = commit_chunk_edits(
            project_dir,
            [EditPair(head_rel_path=head_rel, new_artifact_rel_path=skill_result.output_rel_path)],
        )
        if outcome.failed_pairs:
            raise HTTPException(
                status_code=500,
                detail=f"commit failed: {outcome.failed_pairs[0][1]}",
            )
        await _sync_committed_head(project_dir, head_rel)
        await record_revision_event(
            project_id=project_id,
            media_id=f"frame:{frame_id}",
            head_rel_path=head_rel,
            owner_user_id=owner_user_id,
            local_rel_path=head_rel,
            prompt=prompt,
            model=skill_result.model,
            prediction_id=skill_result.prediction_id,
            manifest_commit_id=outcome.commit_id,
            origin="media_tools",
        )
        return {
            "frame_id": frame_id,
            "head_rel_path": head_rel,
            "artifact_id": skill_result.artifact_id,
            "prediction_id": skill_result.prediction_id,
            "model": skill_result.model,
            "manifest_commit_id": outcome.commit_id,
            "prompt_used": prompt,
        }

    @app.post("/bridge/projects/{project_id}/frames/{frame_id}/revert")
    async def bridge_revert_frame(
        project_id: str,
        frame_id: str,
        request: Request,
        body: RevertFrameRequest,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
        if not owner_user_id:
            raise HTTPException(status_code=401, detail="missing user id")
        project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)

        head_rel = frame_image_path(frame_id)
        media_ref = MediaRef(
            project_id=project_id,
            media_id=f"frame:{frame_id}",
            kind="image",
            rel_path=head_rel,
        )
        result = run_revert_media(
            inp=RevertMediaInput(media_ref=media_ref, steps_back=body.steps_back),
            project_dir=project_dir,
        )
        if not result.reverted:
            raise HTTPException(status_code=404, detail="no revisions available to revert")
        await _sync_committed_head(project_dir, result.head_rel_path)
        try:
            invalidate_workspace_snapshot_cache(project_dir)
        except Exception:
            pass
        return {
            "frame_id": frame_id,
            "head_rel_path": result.head_rel_path,
            "revisions_remaining": result.revisions_remaining,
            "reverted": True,
        }

    @app.post("/bridge/projects/{project_id}/clips/{frame_id}/extend")
    async def bridge_extend_clip(
        project_id: str,
        frame_id: str,
        request: Request,
        body: ExtendClipRequest,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
        if not owner_user_id:
            raise HTTPException(status_code=401, detail="missing user id")
        project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)

        head_rel = frame_video_path(frame_id)
        await _require_media_head(project_dir, head_rel, f"clip {frame_id} has no head video")

        sidecar_url = await _resolve_sidecar_url(project_id, project_dir)
        media_ref = MediaRef(
            project_id=project_id,
            media_id=f"frame:{frame_id}",
            kind="video",
            rel_path=head_rel,
        )
        async with httpx.AsyncClient(timeout=600.0) as http_client:
            skill_result = await run_extend_clip(
                inp=ExtendClipInput(
                    media_ref=media_ref,
                    extend_seconds=body.extend_seconds,
                    prompt=body.prompt,
                ),
                project_dir=project_dir,
                sidecar_url=sidecar_url,
                http_client=http_client,
            )
        outcome = commit_chunk_edits(
            project_dir,
            [EditPair(head_rel_path=head_rel, new_artifact_rel_path=skill_result.output_rel_path)],
        )
        if outcome.failed_pairs:
            raise HTTPException(
                status_code=500,
                detail=f"commit failed: {outcome.failed_pairs[0][1]}",
            )
        await _sync_committed_head(project_dir, head_rel)
        await record_revision_event(
            project_id=project_id,
            media_id=f"frame:{frame_id}",
            head_rel_path=head_rel,
            owner_user_id=owner_user_id,
            local_rel_path=head_rel,
            prompt=body.prompt,
            model=skill_result.model,
            prediction_id=skill_result.prediction_id,
            manifest_commit_id=outcome.commit_id,
            origin="media_tools",
        )
        return {
            "frame_id": frame_id,
            "head_rel_path": head_rel,
            "artifact_id": skill_result.artifact_id,
            "prediction_id": skill_result.prediction_id,
            "model": skill_result.model,
            "added_seconds": skill_result.added_seconds,
            "manifest_commit_id": outcome.commit_id,
        }

    @app.get("/bridge/projects/{project_id}/frames/{frame_id}/revisions")
    async def bridge_list_frame_revisions(
        project_id: str,
        frame_id: str,
        request: Request,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
        if not owner_user_id:
            raise HTTPException(status_code=401, detail="missing user id")
        project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)
        head_rel = frame_image_path(frame_id)
        revs = revision_paths(project_dir, head_rel)
        items: list[dict[str, Any]] = []
        for i, p in enumerate(revs):
            try:
                data = p.read_bytes()
            except OSError as exc:
                items.append({"index": i, "error": str(exc)})
                continue
            mime = mimetypes.guess_type(str(p))[0] or "image/png"
            b64 = base64.b64encode(data).decode("ascii")
            items.append({
                "index": i,
                "rel_path": str(p.relative_to(project_dir)),
                "preview_data_url": f"data:{mime};base64,{b64}",
                "size_bytes": len(data),
            })
        return {"frame_id": frame_id, "revisions": items}

    @app.post("/bridge/projects/{project_id}/frames/{frame_id}/revisions/{index}/restore")
    async def bridge_restore_revision(
        project_id: str,
        frame_id: str,
        index: int,
        request: Request,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
        if not owner_user_id:
            raise HTTPException(status_code=401, detail="missing user id")
        if index < 0 or index >= 3:
            raise HTTPException(status_code=400, detail="index must be 0..2")
        project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)
        head_rel = frame_image_path(frame_id)
        result = restore_revision_at_index(project_dir, head_rel, index)
        if result is None:
            raise HTTPException(status_code=404, detail=f"rev_{index} not present")
        await _sync_committed_head(project_dir, head_rel)
        try:
            invalidate_workspace_snapshot_cache(project_dir)
        except Exception:
            pass
        return {
            "frame_id": frame_id,
            "head_rel_path": head_rel,
            "restored_index": index,
        }

    @app.post("/bridge/projects/{project_id}/frames/add")
    async def bridge_add_frame(
        project_id: str,
        request: Request,
        body: AddFrameRequest,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
        if not owner_user_id:
            raise HTTPException(status_code=401, detail="missing user id")
        project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)
        sidecar_url = await _resolve_sidecar_url(project_id, project_dir)
        async with httpx.AsyncClient(timeout=180.0) as http_client:
            result = await run_add_frame(
                inp=AddFrameInput(
                    project_id=project_id,
                    prompt=body.prompt,
                    after_frame_id=body.after_frame_id,
                    before_frame_id=body.before_frame_id,
                    size=body.size,
                ),
                project_dir=project_dir,
                sidecar_url=sidecar_url,
                http_client=http_client,
            )
        await _sync_add_frame_outputs(
            project_dir,
            output_rel_path=result.output_rel_path,
            inserted_in_manifest=result.inserted_in_manifest,
            inserted_in_graph=result.inserted_in_graph,
        )
        return {
            "frame_id": result.frame_id,
            "output_rel_path": result.output_rel_path,
            "sequence_index": result.sequence_index,
            "artifact_id": result.artifact_id,
            "prediction_id": result.prediction_id,
            "model": result.model,
            "after_frame_id": result.after_frame_id,
            "before_frame_id": result.before_frame_id,
            "inserted_in_manifest": result.inserted_in_manifest,
            "inserted_in_graph": result.inserted_in_graph,
        }

    @app.post("/bridge/projects/{project_id}/media/transform")
    async def bridge_transform_media(
        project_id: str,
        request: Request,
        body: TransformMediaRequest,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
        if not owner_user_id:
            raise HTTPException(status_code=401, detail="missing user id")
        project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)

        # Resolve the source ref. Two input modes:
        #   - frame_id + media_kind  → conventional head path
        #   - source_rel_path        → any file under project_dir
        if body.frame_id:
            rel_path = (
                frame_image_path(body.frame_id)
                if body.media_kind == "image"
                else frame_video_path(body.frame_id)
            )
            media_id = f"frame:{body.frame_id}"
            media_kind = body.media_kind
        elif body.source_rel_path:
            rel_path = body.source_rel_path
            media_id = f"path:{body.source_rel_path}"
            media_kind = body.media_kind
        else:
            raise HTTPException(
                status_code=400,
                detail="either frame_id or source_rel_path is required",
            )

        await _require_media_head(project_dir, rel_path, f"source missing: {rel_path}")
        source_ref = MediaRef(
            project_id=project_id,
            media_id=media_id,
            kind=media_kind,
            rel_path=rel_path,
        )
        try:
            result: TransformMediaResult = run_transform_media(
                inp=TransformMediaInput(
                    media_ref=source_ref,
                    kind=body.kind,
                    target_aspect=body.target_aspect,
                    aspect_mode=body.aspect_mode,
                    pad_color=body.pad_color,
                    target_video_codec=body.target_video_codec,
                    keep_audio=body.keep_audio,
                    target_audio_codec=body.target_audio_codec,
                    target_image_format=body.target_image_format,
                    image_quality=body.image_quality,
                    thumbnail_at_seconds=body.thumbnail_at_seconds,
                    thumbnail_width=body.thumbnail_width,
                ),
                project_dir=project_dir,
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=str(exc))
        await _sync_committed_head(project_dir, result.output_rel_path)
        return {
            "kind": result.kind,
            "source_rel_path": source_ref.rel_path,
            "output_rel_path": result.output_rel_path,
            "output_size_bytes": result.output_size_bytes,
            "output_media_id": result.output_media_ref.media_id,
            "output_media_kind": result.output_media_ref.kind,
        }

    @app.post("/bridge/projects/{project_id}/clips/transition")
    async def bridge_transition_clips(
        project_id: str,
        request: Request,
        body: TransitionClipsRequest,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
        if not owner_user_id:
            raise HTTPException(status_code=401, detail="missing user id")
        project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)

        left_rel = frame_video_path(body.left_frame_id)
        right_rel = frame_video_path(body.right_frame_id)
        for rel in (left_rel, right_rel):
            await _require_media_head(project_dir, rel, f"clip missing: {rel}")

        left_ref = MediaRef(
            project_id=project_id, media_id=f"frame:{body.left_frame_id}",
            kind="video", rel_path=left_rel,
        )
        right_ref = MediaRef(
            project_id=project_id, media_id=f"frame:{body.right_frame_id}",
            kind="video", rel_path=right_rel,
        )
        sidecar_url = await _resolve_sidecar_url(project_id, project_dir)
        try:
            async with httpx.AsyncClient(timeout=900.0) as http_client:
                result = await run_transition_clips(
                    inp=TransitionClipsInput(
                        left_clip=left_ref,
                        right_clip=right_ref,
                        duration_seconds=body.duration_seconds,
                        user_prompt=body.user_prompt,
                    ),
                    project_dir=project_dir,
                    sidecar_url=sidecar_url,
                    http_client=http_client,
                )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=str(exc))
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        # Commit both source clips with their woven halves so the
        # transition material now sits in between them in the timeline.
        try:
            outcome = await _commit_and_sync_transition_outputs(
                project_dir,
                left_head_rel_path=left_rel,
                right_head_rel_path=right_rel,
                new_left_rel_path=result.new_left_rel_path,
                new_right_rel_path=result.new_right_rel_path,
                transition_rel_path=result.transition_rel_path,
            )
        except RuntimeError as exc:
            raise HTTPException(
                status_code=500,
                detail=f"transition commit failed: {exc}",
            ) from exc
        # Audit-log both displaced heads — one event per source clip.
        for frame_id, head_rel in (
            (body.left_frame_id, left_rel),
            (body.right_frame_id, right_rel),
        ):
            await record_revision_event(
                project_id=project_id,
                media_id=f"frame:{frame_id}",
                head_rel_path=head_rel,
                owner_user_id=owner_user_id,
                local_rel_path=head_rel,
                prompt=body.user_prompt or None,
                model=result.model,
                prediction_id=result.prediction_id,
                manifest_commit_id=outcome.commit_id,
                origin="media_tools",
            )
        return {
            "output_rel_path": result.transition_rel_path,
            "transition_rel_path": result.transition_rel_path,
            "left_head_rel_path": left_rel,
            "right_head_rel_path": right_rel,
            "new_left_rel_path": result.new_left_rel_path,
            "new_right_rel_path": result.new_right_rel_path,
            "prediction_id": result.prediction_id,
            "model": result.model,
            "duration_seconds_requested": result.duration_seconds_requested,
            "transition_duration_seconds": result.transition_duration_seconds,
            "left_duration_seconds": result.left_duration_seconds,
            "right_duration_seconds": result.right_duration_seconds,
            "manifest_commit_id": outcome.commit_id,
        }
