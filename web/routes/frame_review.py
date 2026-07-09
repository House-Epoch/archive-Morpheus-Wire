from __future__ import annotations

import json
import re
import tempfile
import zipfile
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask


@dataclass(frozen=True)
class FrameReviewRouteDependencies:
    assert_project: Callable[[str], Path]
    refresh_project_scaffold: Callable[..., Awaitable[None]]
    workspace_snapshot: Callable[[str], dict[str, Any]]
    get_assets_persistence: Callable[[], Any]
    should_persist_rel_path: Callable[[str], bool]
    timeline_image_rel_from_url: Callable[[str | None], str | None]
    continue_workflow_gate: Callable[[str, str], Awaitable[dict[str, Any]]]
    frame_upload_path: Callable[[Path, str, str], Path]
    sync_project_asset_if_needed: Callable[[Path, str | Path], Awaitable[dict[str, Any] | None]]
    mark_frame_regeneration_dirty: Callable[..., Awaitable[None]]
    ensure_pipeline_catchup: Callable[[str], Awaitable[None]]
    project_file_url: Callable[[str | Path], str]
    log_exception: Callable[..., None]


def _zip_safe_name(value: Any, fallback: str) -> str:
    text = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value or "").strip()).strip("._-")
    return (text or fallback)[:90]


def _cleanup_temp_file(path: Path) -> None:
    with suppress(OSError):
        path.unlink(missing_ok=True)


async def _read_project_export_asset(
    project_dir: Path,
    rel_path: str | None,
    persistence: Any,
    *,
    should_persist_rel_path: Callable[[str], bool] | None = None,
    log_exception: Callable[..., None] | None = None,
) -> bytes | None:
    if not rel_path:
        return None
    normalized = Path(str(rel_path).split("?", 1)[0]).as_posix().lstrip("./")
    if not normalized or normalized.startswith(("http://", "https://", "data:", "blob:")):
        return None
    target = (project_dir / normalized).resolve()
    if not str(target).startswith(str(project_dir.resolve())):
        return None
    if target.exists() and target.is_file():
        return target.read_bytes()
    if persistence is None:
        return None
    if should_persist_rel_path is not None and not should_persist_rel_path(normalized):
        return None
    try:
        row = await persistence.get_asset_by_rel_path(project_dir.name, normalized)
        if not row:
            return None
        bucket = str(row.get("storage_bucket") or "").strip()
        object_path = str(row.get("storage_object_path") or "").strip()
        if not bucket or not object_path:
            return None
        return await persistence.download_storage_object(bucket, object_path)
    except Exception as exc:  # noqa: BLE001 - remote export fallback is advisory
        if log_exception is not None:
            log_exception(
                "FrameExport",
                "frame_export_asset_read_failed",
                exc,
                project_id=project_dir.name,
                asset_path=normalized,
            )
        return None


def create_frame_review_router(deps: FrameReviewRouteDependencies) -> APIRouter:
    """Compatibility routes for the Studio Frames tab.

    These endpoints no longer generate storyboard grids or multi-frame
    composite images. They operate on frame review records derived from
    timeline frames while preserving the existing /storyboard URL contract.
    """
    router = APIRouter()

    @router.get("/api/projects/{project_id}/storyboard")
    async def get_project_storyboard(project_id: str) -> Any:
        return deps.workspace_snapshot(project_id)["storyboardFrames"]

    @router.post("/api/projects/{project_id}/frames/{frame_id}/regenerate")
    async def regenerate_project_frame(
        project_id: str,
        frame_id: str,
        body: dict[str, Any] | None = None,
    ) -> Any:
        """G-C5: plan (and mark dirty) single-frame regen from act_frame/FCW only.

        Does **not** call Stage 1 story/bible/stager. Body fields:
          - dirtyKind / dirty_kind: regen_image | regen_act_camera | regen_act_place
          - prompt: optional override
          - planOnly: when true (default), return plan without enqueueing image gen

        Image execution continues via bridge
        ``POST /bridge/projects/{id}/frames/{frame_id}/regenerate`` which uses
        the same plan builder.
        """
        from pipeline.frame_media.regen_frame import build_frame_regen_plan, plan_to_public_dict

        # Accept empty body {} for Studio one-click regen plan.
        payload: dict[str, Any] = body if isinstance(body, dict) else {}
        project_dir = deps.assert_project(project_id)
        dirty_kind = (
            payload.get("dirtyKind")
            or payload.get("dirty_kind")
            or "regen_image"
        )
        override = str(payload.get("prompt") or "").strip()
        plan_only = payload.get("planOnly")
        if plan_only is None:
            plan_only = payload.get("plan_only", True)

        plan = build_frame_regen_plan(
            project_dir,
            frame_id,
            dirty_kind=dirty_kind,
            project_id=project_id,
            override_prompt=override,
        )
        public = plan_to_public_dict(plan)

        # Record dirty marker for pipeline catch-up (kind logged in plan).
        try:
            await deps.mark_frame_regeneration_dirty(
                f"g_c5_{plan.dirty_kind}",
                source="api.frames.regenerate",
                subject_id=frame_id,
            )
        except TypeError:
            # Older dirty-marker signature (reason only).
            try:
                await deps.mark_frame_regeneration_dirty(f"g_c5_{plan.dirty_kind}")
            except Exception as exc:  # noqa: BLE001
                deps.log_exception(
                    "FrameRegen",
                    f"mark dirty failed for {frame_id}: {exc}",
                )
        except Exception as exc:  # noqa: BLE001
            deps.log_exception(
                "FrameRegen",
                f"mark dirty failed for {frame_id}: {exc}",
            )

        return {
            "ok": True,
            "frameId": frame_id,
            "projectId": project_id,
            "dirtyKind": plan.dirty_kind,
            "mode": plan.mode,
            "blocking": False,
            "forbidsStage1": True,
            "planOnly": bool(plan_only),
            "regenPlan": public,
            "message": (
                "regen plan ready (act_frame/FCW; Stage 1 not invoked). "
                + (
                    "planOnly=true — use bridge regenerate to execute image gen."
                    if plan_only
                    else "execute via worker media.regen_frame."
                )
            ),
        }

    @router.get("/api/projects/{project_id}/storyboard/images.zip")
    async def download_project_frame_images(project_id: str) -> FileResponse:
        project_dir = deps.assert_project(project_id)
        await deps.refresh_project_scaffold(project_id, force=True)
        snapshot = deps.workspace_snapshot(project_id)
        frames = sorted(
            [
                frame
                for frame in (snapshot.get("storyboardFrames") or [])
                if isinstance(frame, dict)
            ],
            key=lambda item: int(item.get("sequence") or 0),
        )
        persistence = deps.get_assets_persistence()
        tmp = tempfile.NamedTemporaryFile(
            prefix=f"{_zip_safe_name(project_id, 'project')}_frames_",
            suffix=".zip",
            delete=False,
        )
        tmp_path = Path(tmp.name)
        tmp.close()

        index_rows: list[dict[str, Any]] = []
        missing: list[dict[str, Any]] = []
        image_count = 0
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for idx, frame in enumerate(frames, start=1):
                frame_id = str(frame.get("id") or f"frame_{idx:03d}")
                image_rel = deps.timeline_image_rel_from_url(str(frame.get("imageUrl") or ""))
                data = await _read_project_export_asset(
                    project_dir,
                    image_rel,
                    persistence,
                    should_persist_rel_path=deps.should_persist_rel_path,
                    log_exception=deps.log_exception,
                )
                ext = Path(image_rel or "").suffix.lower()
                if ext not in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}:
                    ext = ".png"
                entry_name = f"frames/{idx:03d}_{_zip_safe_name(frame_id, f'frame_{idx:03d}')}{ext}"
                row = {
                    "sequence": frame.get("sequence") or idx,
                    "frameId": frame_id,
                    "sceneId": frame.get("sceneId") or "",
                    "shotType": frame.get("shotType") or "",
                    "description": frame.get("description") or "",
                    "imagePath": entry_name if data else None,
                    "sourceImageRel": image_rel,
                }
                index_rows.append(row)
                if not data:
                    missing.append(row)
                    continue
                archive.writestr(entry_name, data)
                image_count += 1

            archive.writestr(
                "frame_index.json",
                json.dumps(
                    {
                        "projectId": project_id,
                        "projectName": (snapshot.get("project") or {}).get("name") or project_id,
                        "generatedAt": datetime.now(timezone.utc).isoformat(),
                        "imageCount": image_count,
                        "missingCount": len(missing),
                        "frames": index_rows,
                        "missing": missing,
                    },
                    indent=2,
                    ensure_ascii=False,
                )
                + "\n",
            )

        if image_count <= 0:
            _cleanup_temp_file(tmp_path)
            raise HTTPException(status_code=404, detail="No frame images are available to export yet.")

        project_name = _zip_safe_name((snapshot.get("project") or {}).get("name"), project_id)
        return FileResponse(
            tmp_path,
            media_type="application/zip",
            filename=f"{project_name}_frame_images.zip",
            background=BackgroundTask(_cleanup_temp_file, tmp_path),
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/api/projects/{project_id}/video/clips.zip")
    async def download_project_video_clips(project_id: str) -> FileResponse:
        project_dir = deps.assert_project(project_id)
        await deps.refresh_project_scaffold(project_id, force=True)
        snapshot = deps.workspace_snapshot(project_id)
        frames = sorted(
            [
                frame
                for frame in (snapshot.get("timelineFrames") or [])
                if isinstance(frame, dict)
            ],
            key=lambda item: int(item.get("sequence") or 0),
        )
        persistence = deps.get_assets_persistence()
        tmp = tempfile.NamedTemporaryFile(
            prefix=f"{_zip_safe_name(project_id, 'project')}_clips_",
            suffix=".zip",
            delete=False,
        )
        tmp_path = Path(tmp.name)
        tmp.close()

        seen_sources: set[str] = set()
        index_rows: list[dict[str, Any]] = []
        missing: list[dict[str, Any]] = []
        clip_count = 0
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for idx, frame in enumerate(frames, start=1):
                frame_id = str(frame.get("id") or f"frame_{idx:03d}")
                video_rel = deps.timeline_image_rel_from_url(str(frame.get("videoUrl") or ""))
                if not video_rel or video_rel in seen_sources:
                    continue
                seen_sources.add(video_rel)
                data = await _read_project_export_asset(
                    project_dir,
                    video_rel,
                    persistence,
                    should_persist_rel_path=deps.should_persist_rel_path,
                    log_exception=deps.log_exception,
                )
                ext = Path(video_rel or "").suffix.lower()
                if ext not in {".mp4", ".mov", ".webm", ".m4v"}:
                    ext = ".mp4"
                entry_name = f"clips/{idx:03d}_{_zip_safe_name(frame_id, f'frame_{idx:03d}')}{ext}"
                row = {
                    "sequence": frame.get("sequence") or idx,
                    "frameId": frame_id,
                    "videoPath": entry_name if data else None,
                    "sourceVideoRel": video_rel,
                    "duration": frame.get("duration"),
                }
                index_rows.append(row)
                if not data:
                    missing.append(row)
                    continue
                archive.writestr(entry_name, data)
                clip_count += 1

            archive.writestr(
                "clip_index.json",
                json.dumps(
                    {
                        "projectId": project_id,
                        "projectName": (snapshot.get("project") or {}).get("name") or project_id,
                        "generatedAt": datetime.now(timezone.utc).isoformat(),
                        "clipCount": clip_count,
                        "missingCount": len(missing),
                        "clips": index_rows,
                        "missing": missing,
                    },
                    indent=2,
                    ensure_ascii=False,
                )
                + "\n",
            )

        if clip_count <= 0:
            _cleanup_temp_file(tmp_path)
            raise HTTPException(status_code=404, detail="No video clips are available to export yet.")

        project_name = _zip_safe_name((snapshot.get("project") or {}).get("name"), project_id)
        return FileResponse(
            tmp_path,
            media_type="application/zip",
            filename=f"{project_name}_video_clips.zip",
            background=BackgroundTask(_cleanup_temp_file, tmp_path),
            headers={"Cache-Control": "no-store"},
        )

    @router.post("/api/projects/{project_id}/storyboard/generate")
    async def generate_project_storyboard(project_id: str) -> Any:
        deps.assert_project(project_id)
        await deps.ensure_pipeline_catchup(project_id)
        return deps.workspace_snapshot(project_id)["storyboardFrames"]

    @router.post("/api/projects/{project_id}/storyboard/approve")
    async def approve_project_storyboard(project_id: str) -> Any:
        snapshot = await deps.continue_workflow_gate(project_id, "references")
        return snapshot["storyboardFrames"]

    @router.post("/api/projects/{project_id}/storyboard/{frame_id}/upload")
    async def upload_storyboard_frame(
        project_id: str,
        frame_id: str,
        image: UploadFile = File(...),
    ) -> dict[str, str]:
        project_dir = deps.assert_project(project_id)
        target = deps.frame_upload_path(project_dir, frame_id, image.filename or ".png")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(await image.read())
        await deps.sync_project_asset_if_needed(project_dir, target.relative_to(project_dir))
        await deps.mark_frame_regeneration_dirty(
            "frame_reference_uploaded",
            source="ui_frame_upload",
            subject_id=frame_id,
        )
        await deps.ensure_pipeline_catchup(project_id)
        return {"imageUrl": deps.project_file_url(target.relative_to(project_dir))}

    return router
