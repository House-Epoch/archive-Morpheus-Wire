from __future__ import annotations

import asyncio
import shutil
import tempfile
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from web.checkpoint_authority import CheckpointCommand

from pipeline.export_archives import (
    IMAGE_EXTENSIONS,
    VIDEO_EXTENSIONS,
    ArchiveEntry,
    ExportArchiveError,
    StoryboardPanel,
    assemble_export_archive,
    entity_reference_entries,
    frame_prompt_entry_name,
    frame_prompt_sidecar_text,
    is_renderable_image,
    read_project_export_asset,
    write_frame_storyboard_pdf,
    zip_safe_name,
)
from pipeline.export_archives import _load_graph as _load_story_atom_graph
from pipeline.storyatom.production_state import load_production_state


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
    production_output: Callable[[str], Awaitable[dict[str, Any] | None]] | None = None
    production_export: Callable[[str, str, str | None], Awaitable[dict[str, Any] | None]] | None = None
    assert_edit_authority: Callable[[str], Awaitable[None]] | None = None


# Retained aliases: the zip assembly moved to pipeline/export_archives.py so
# the terminal CLI shares it; existing imports of these names keep working.
_zip_safe_name = zip_safe_name
_read_project_export_asset = read_project_export_asset


def _cleanup_temp_file(path: Path) -> None:
    with suppress(OSError):
        path.unlink(missing_ok=True)


def _cleanup_temp_tree(path: Path) -> None:
    with suppress(OSError):
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)


def _ordered_snapshot_frames(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """Frame-review records in story order — the order both exports ship in."""
    return sorted(
        [
            frame
            for frame in (snapshot.get("storyboardFrames") or [])
            if isinstance(frame, dict)
        ],
        key=lambda item: int(item.get("sequence") or 0),
    )


def _frame_prompt_text(frame: dict[str, Any]) -> str:
    """The prompt the Frames tab shows, minus its UI placeholder.

    Mirrors DetailPanel's prompt/image toggle so an exported ``.txt`` says
    exactly what the card said.
    """
    for key in ("prompt", "shotDescription", "description"):
        text = str(frame.get(key) or "").strip()
        if text:
            return text
    return ""


def _production_entity_entries(project_dir: Path) -> list[ArchiveEntry]:
    """Entity reference archive rows from Morpheus production state."""
    entries: list[ArchiveEntry] = []
    seen: set[str] = set()
    production = load_production_state(project_dir)
    for cid, record in sorted((production.get("artifacts") or {}).items()):
        if not isinstance(record, dict):
            continue
        kind = str(record.get("kind") or "").lower()
        family = next(
            (name for name in ("cast", "location", "prop") if name in kind),
            "",
        )
        source_rel = str(record.get("image_artifact_id") or "").strip()
        if not family or not source_rel or source_rel in seen:
            continue
        seen.add(source_rel)
        ext = Path(source_rel).suffix.lower()
        if ext not in IMAGE_EXTENSIONS:
            ext = ".png"
        entries.append(
            ArchiveEntry(
                entry_name=f"{family}/{zip_safe_name(str(cid), family)}{ext}",
                source_rel=source_rel,
                row={
                    "cid": str(cid),
                    "kind": kind,
                    "imagePath": None,
                    "sourceImageRel": source_rel,
                },
                path_key="imagePath",
            )
        )
    return entries


def create_frame_review_router(deps: FrameReviewRouteDependencies) -> APIRouter:
    """Compatibility routes for the Studio Frames tab.

    These endpoints no longer generate storyboard grids or multi-frame
    composite images. They operate on frame review records derived from
    timeline frames while preserving the existing /storyboard URL contract.
    """
    router = APIRouter()

    async def production_export(project_id: str, kind: str, scope: str | None = None):
        if deps.production_export is None:
            return None
        try:
            result = await deps.production_export(project_id, kind, scope)
        except ValueError as exc:
            raise HTTPException(409, str(exc)[:800]) from exc
        if result is None:
            return None
        return FileResponse(result['path'], media_type=result['media_type'], filename=result['filename'],
            background=BackgroundTask(_cleanup_temp_tree, result['directory']), headers={
                'Cache-Control': 'no-store', 'X-Morpheus-Artifact-Id': result['artifact']['artifact_id']})

    def _snapshot_asset_reader(project_dir: Path):
        persistence = deps.get_assets_persistence()

        async def read_asset(rel_path: str | None) -> bytes | None:
            return await read_project_export_asset(
                project_dir,
                rel_path,
                persistence,
                should_persist_rel_path=deps.should_persist_rel_path,
                log_exception=deps.log_exception,
            )

        return read_asset

    @router.get("/api/projects/{project_id}/storyboard")
    async def get_project_storyboard(project_id: str) -> Any:
        if deps.production_output:
            projection = await deps.production_output(project_id)
            if projection is not None:
                from pipeline.production.output import apply_production_projection
                return apply_production_projection({}, projection)['storyboardFrames']
        return deps.workspace_snapshot(project_id)["storyboardFrames"]

    @router.get("/api/projects/{project_id}/storyboard/images.zip")
    async def download_project_frame_images(project_id: str) -> FileResponse:
        result = await production_export(project_id, 'images')
        if result is not None:
            return result
        project_dir = deps.assert_project(project_id)
        await deps.refresh_project_scaffold(project_id)
        snapshot = deps.workspace_snapshot(project_id)
        frames = _ordered_snapshot_frames(snapshot)
        entries: list[ArchiveEntry] = []
        for idx, frame in enumerate(frames, start=1):
            frame_id = str(frame.get("id") or f"frame_{idx:03d}")
            image_rel = deps.timeline_image_rel_from_url(str(frame.get("imageUrl") or ""))
            ext = Path(image_rel or "").suffix.lower()
            if ext not in IMAGE_EXTENSIONS:
                ext = ".png"
            entry_name = f"frames/{idx:03d}_{zip_safe_name(frame_id, f'frame_{idx:03d}')}{ext}"
            prompt_name = frame_prompt_entry_name(entry_name)
            entries.append(
                ArchiveEntry(
                    entry_name=entry_name,
                    source_rel=image_rel,
                    row={
                        "sequence": frame.get("sequence") or idx,
                        "frameId": frame_id,
                        "sceneId": frame.get("sceneId") or "",
                        "shotType": frame.get("shotType") or "",
                        "description": frame.get("description") or "",
                        "imagePath": None,
                        "promptPath": prompt_name,
                        "sourceImageRel": image_rel,
                    },
                    path_key="imagePath",
                    sidecar_name=prompt_name,
                    sidecar_text=frame_prompt_sidecar_text(
                        {
                            "Frame": f"{idx:03d}",
                            "Frame ID": frame_id,
                            "Scene": frame.get("sceneId") or "",
                            "Beat": frame.get("beatId") or "",
                            "Shot": frame.get("shotType") or "",
                            "Image": entry_name,
                        },
                        _frame_prompt_text(frame),
                    ),
                    sidecar_key="promptPath",
                )
            )
        tmp = tempfile.NamedTemporaryFile(
            prefix=f"{zip_safe_name(project_id, 'project')}_frames_",
            suffix=".zip",
            delete=False,
        )
        tmp_path = Path(tmp.name)
        tmp.close()

        assembly = await assemble_export_archive(
            tmp_path,
            entries,
            index_name="frame_index.json",
            index_meta={
                "projectId": project_id,
                "projectName": (snapshot.get("project") or {}).get("name") or project_id,
            },
            count_key="imageCount",
            rows_key="frames",
            read_asset=_snapshot_asset_reader(project_dir),
        )

        if assembly.written <= 0:
            _cleanup_temp_file(tmp_path)
            raise HTTPException(status_code=404, detail="No frame images are available to export yet.")

        project_name = zip_safe_name((snapshot.get("project") or {}).get("name"), project_id)
        return FileResponse(
            tmp_path,
            media_type="application/zip",
            filename=f"{project_name}_frame_images.zip",
            background=BackgroundTask(_cleanup_temp_file, tmp_path),
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/api/projects/{project_id}/storyboard/storyboard.pdf")
    async def download_project_frame_storyboard_pdf(project_id: str) -> FileResponse:
        """Second Frames-tab export style: a paged board, six frames per sheet.

        The images zip ships the assets; this ships the read. Frames without a
        rendered image are skipped rather than drawn as holes — a board is for
        reading the story, and the zip's index is where missing renders are
        already accounted for.
        """
        result = await production_export(project_id, 'storyboard')
        if result is not None:
            return result
        project_dir = deps.assert_project(project_id)
        await deps.refresh_project_scaffold(project_id)
        snapshot = deps.workspace_snapshot(project_id)
        frames = _ordered_snapshot_frames(snapshot)
        read_asset = _snapshot_asset_reader(project_dir)
        panels: list[StoryboardPanel] = []
        for idx, frame in enumerate(frames, start=1):
            image_rel = deps.timeline_image_rel_from_url(str(frame.get("imageUrl") or ""))
            data = await read_asset(image_rel)
            # An unreadable asset costs its own panel, not the whole board: the
            # writer is strict for direct callers, so handing it corrupt bytes
            # would 422 an export whose other frames are all fine.
            if not is_renderable_image(data):
                continue
            shot = str(frame.get("shotType") or "").replace("_", " ").strip()
            scene = str(frame.get("sceneId") or "").strip()
            heading = f"#{frame.get('sequence') or idx}"
            if shot:
                heading += f"  {shot}"
            if scene:
                heading += f"  -  {scene}"
            panels.append(
                StoryboardPanel(
                    image=data,
                    heading=heading,
                    caption=str(frame.get("description") or "").strip()
                    or _frame_prompt_text(frame),
                )
            )
        if not panels:
            raise HTTPException(
                status_code=404, detail="No frame images are available to export yet."
            )

        project_label = (snapshot.get("project") or {}).get("name") or project_id
        tmp = tempfile.NamedTemporaryFile(
            prefix=f"{zip_safe_name(project_id, 'project')}_storyboard_",
            suffix=".pdf",
            delete=False,
        )
        tmp_path = Path(tmp.name)
        tmp.close()
        try:
            # Decoding and re-encoding every frame is CPU-bound and scales with
            # the board; off the event loop so a long project's export does not
            # stall every other request on this worker.
            await asyncio.to_thread(
                write_frame_storyboard_pdf,
                panels,
                tmp_path,
                title=f"{project_label} - Storyboard",
            )
        except ExportArchiveError as exc:
            _cleanup_temp_file(tmp_path)
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception:
            _cleanup_temp_file(tmp_path)
            raise

        project_name = zip_safe_name((snapshot.get("project") or {}).get("name"), project_id)
        return FileResponse(
            tmp_path,
            media_type="application/pdf",
            filename=f"{project_name}_storyboard.pdf",
            background=BackgroundTask(_cleanup_temp_file, tmp_path),
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/api/projects/{project_id}/bible/entities.zip")
    async def download_project_entity_references(project_id: str) -> FileResponse:
        """Every rendered reference the bible holds, foldered by entity kind.

        Cast wardrobe and age variants, location states and camera views, prop
        states — all of it media the project already paid to render, and all of
        it previously reachable only one image at a time through the entity
        tabs.
        """
        project_dir = deps.assert_project(project_id)
        await deps.refresh_project_scaffold(project_id)
        snapshot = deps.workspace_snapshot(project_id)
        entries = _production_entity_entries(project_dir)
        if not entries:
            try:
                entries = entity_reference_entries(_load_story_atom_graph(project_dir))
            except ExportArchiveError:
                entries = []
        if not entries:
            raise HTTPException(
                status_code=404,
                detail="No entity reference images are available to export yet.",
            )
        tmp = tempfile.NamedTemporaryFile(
            prefix=f"{zip_safe_name(project_id, 'project')}_entities_",
            suffix=".zip",
            delete=False,
        )
        tmp_path = Path(tmp.name)
        tmp.close()

        assembly = await assemble_export_archive(
            tmp_path,
            entries,
            index_name="entity_index.json",
            index_meta={
                "projectId": project_id,
                "projectName": (snapshot.get("project") or {}).get("name") or project_id,
            },
            count_key="imageCount",
            rows_key="entities",
            read_asset=_snapshot_asset_reader(project_dir),
        )
        if assembly.written <= 0:
            _cleanup_temp_file(tmp_path)
            raise HTTPException(
                status_code=404,
                detail="No entity reference images are available to export yet.",
            )

        project_name = zip_safe_name((snapshot.get("project") or {}).get("name"), project_id)
        return FileResponse(
            tmp_path,
            media_type="application/zip",
            filename=f"{project_name}_entity_references.zip",
            background=BackgroundTask(_cleanup_temp_file, tmp_path),
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/api/projects/{project_id}/comic/pages.zip")
    async def download_project_comic_pages(project_id: str) -> FileResponse:
        """The issue's drawn pages in reading order, assembled per request.

        The export pass also writes this archive and uploads it, and that is
        where it died: a page renders at 3584x4800 and ~20 MB, so a 30-page
        issue is ~600 MB against a 50 MB Storage object cap and the PUT came
        back 413 EntityTooLarge — taking the whole export with it, including
        the PDF beside it (live 2026-08-05).

        Every other archive the studio offers — frame images, video clips,
        bible media — is built on demand and streamed, never stored, and has
        no size ceiling for exactly this reason. This is the comic's page zip
        on that same footing; downsampling was the alternative and it is the
        wrong one, because individual full-resolution pages are the point of
        this deliverable.
        """
        project_dir = deps.assert_project(project_id)
        await deps.refresh_project_scaffold(project_id)
        snapshot = deps.workspace_snapshot(project_id)
        pages = sorted(
            [
                page
                for page in (snapshot.get("comicPages") or [])
                if isinstance(page, dict) and page.get("imageUrl")
            ],
            key=lambda page: int(page.get("number") or page.get("sequence") or 0),
        )
        entries: list[ArchiveEntry] = []
        for index, page in enumerate(pages, start=1):
            page_id = str(page.get("id") or f"page_{index:03d}")
            source_rel = str(page.get("imagePath") or "").strip() or deps.timeline_image_rel_from_url(
                str(page.get("imageUrl") or "")
            )
            ext = Path(source_rel or "").suffix.lower()
            if ext not in IMAGE_EXTENSIONS:
                ext = ".png"
            entries.append(
                ArchiveEntry(
                    entry_name=f"pages/{index:03d}_{zip_safe_name(page_id, f'page_{index:03d}')}{ext}",
                    source_rel=source_rel,
                    row={
                        "sequence": index,
                        "pageId": page_id,
                        "number": page.get("number") or index,
                        "frameIds": list(page.get("frameIds") or []),
                        "pagePath": None,
                        "sourcePageRel": source_rel,
                    },
                    path_key="pagePath",
                )
            )
        if not entries:
            raise HTTPException(
                status_code=404, detail="No comic pages have been drawn yet."
            )
        tmp = tempfile.NamedTemporaryFile(
            prefix=f"{zip_safe_name(project_id, 'project')}_pages_",
            suffix=".zip",
            delete=False,
        )
        tmp_path = Path(tmp.name)
        tmp.close()

        assembly = await assemble_export_archive(
            tmp_path,
            entries,
            index_name="page_index.json",
            index_meta={
                "projectId": project_id,
                "projectName": (snapshot.get("project") or {}).get("name") or project_id,
            },
            count_key="pageCount",
            rows_key="pages",
            read_asset=_snapshot_asset_reader(project_dir),
        )
        if assembly.written <= 0:
            _cleanup_temp_file(tmp_path)
            raise HTTPException(
                status_code=404, detail="No comic pages have been drawn yet."
            )

        project_name = zip_safe_name((snapshot.get("project") or {}).get("name"), project_id)
        return FileResponse(
            tmp_path,
            media_type="application/zip",
            filename=f"{project_name}_comic_pages.zip",
            background=BackgroundTask(_cleanup_temp_file, tmp_path),
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/api/projects/{project_id}/script.md")
    async def download_project_script(project_id: str) -> Response:
        """The script as the Script tab renders it, as a file.

        Read straight off the snapshot rather than re-derived, so the download
        and the tab can never disagree about what the script says.
        """
        deps.assert_project(project_id)
        snapshot = deps.workspace_snapshot(project_id)
        script_text = str(snapshot.get("scriptText") or "").strip()
        if not script_text:
            raise HTTPException(status_code=404, detail="No script has been authored yet.")
        project_name = zip_safe_name((snapshot.get("project") or {}).get("name"), project_id)
        return Response(
            content=script_text + "\n",
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{project_name}_script.md"',
                "Cache-Control": "no-store",
            },
        )

    @router.get("/api/projects/{project_id}/video/export.mp4")
    async def download_project_video_export(
        project_id: str,
        scope: str | None = None,
    ) -> FileResponse:
        result = await production_export(project_id, 'film', scope)
        if result is not None:
            return result
        from pipeline.ensemble.export_runtime import ExportRuntimeError
        from pipeline.media.export import write_ephemeral_video_export
        from pipeline.project_runtime_config import (
            project_scopes_from_config,
            read_onboarding_config,
        )

        project_dir = deps.assert_project(project_id)
        # Output polling already keeps the scaffold fresh. Forcing another
        # cloud hydrate here added up to 25 seconds before ffmpeg even began;
        # write_ephemeral_video_export fetches any clip files that are actually
        # missing from the local tree.
        await deps.refresh_project_scaffold(project_id)
        video_scopes = [
            item
            for item in project_scopes_from_config(read_onboarding_config(project_dir))
            if item in {"film", "short_story", "trailer"}
        ]
        chosen = str(scope or "").strip() or (video_scopes[0] if video_scopes else "film")
        if chosen not in {"film", "short_story", "trailer"}:
            raise HTTPException(status_code=400, detail="unknown export scope")
        dest_dir = Path(tempfile.mkdtemp(prefix=f"{zip_safe_name(project_id, 'project')}_export_"))
        try:
            final_path = await write_ephemeral_video_export(
                project_dir,
                dest_dir,
                scope=chosen,
            )
        except ExportRuntimeError as exc:
            _cleanup_temp_tree(dest_dir)
            raise HTTPException(status_code=409, detail=str(exc)[:800]) from exc
        except RuntimeError as exc:
            _cleanup_temp_tree(dest_dir)
            raise HTTPException(status_code=404, detail=str(exc)[:800]) from exc
        snapshot = deps.workspace_snapshot(project_id)
        project_name = zip_safe_name((snapshot.get("project") or {}).get("name"), project_id)
        return FileResponse(
            final_path,
            media_type="video/mp4",
            filename=f"{project_name}_{chosen}.mp4",
            background=BackgroundTask(_cleanup_temp_tree, dest_dir),
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/api/projects/{project_id}/video/clips.zip")
    async def download_project_video_clips(project_id: str) -> FileResponse:
        result = await production_export(project_id, 'clips')
        if result is not None:
            return result
        project_dir = deps.assert_project(project_id)
        await deps.refresh_project_scaffold(project_id)
        snapshot = deps.workspace_snapshot(project_id)
        frames = sorted(
            [
                frame
                for frame in (snapshot.get("timelineFrames") or [])
                if isinstance(frame, dict)
            ],
            key=lambda item: int(item.get("sequence") or 0),
        )
        seen_sources: set[str] = set()
        entries: list[ArchiveEntry] = []
        for idx, frame in enumerate(frames, start=1):
            frame_id = str(frame.get("id") or f"frame_{idx:03d}")
            video_rel = deps.timeline_image_rel_from_url(str(frame.get("videoUrl") or ""))
            if not video_rel or video_rel in seen_sources:
                continue
            seen_sources.add(video_rel)
            ext = Path(video_rel or "").suffix.lower()
            if ext not in VIDEO_EXTENSIONS:
                ext = ".mp4"
            entries.append(
                ArchiveEntry(
                    entry_name=f"clips/{idx:03d}_{zip_safe_name(frame_id, f'frame_{idx:03d}')}{ext}",
                    source_rel=video_rel,
                    row={
                        "sequence": frame.get("sequence") or idx,
                        "frameId": frame_id,
                        "videoPath": None,
                        "sourceVideoRel": video_rel,
                        "duration": frame.get("duration"),
                    },
                    path_key="videoPath",
                )
            )
        tmp = tempfile.NamedTemporaryFile(
            prefix=f"{zip_safe_name(project_id, 'project')}_clips_",
            suffix=".zip",
            delete=False,
        )
        tmp_path = Path(tmp.name)
        tmp.close()

        assembly = await assemble_export_archive(
            tmp_path,
            entries,
            index_name="clip_index.json",
            index_meta={
                "projectId": project_id,
                "projectName": (snapshot.get("project") or {}).get("name") or project_id,
            },
            count_key="clipCount",
            rows_key="clips",
            read_asset=_snapshot_asset_reader(project_dir),
        )

        if assembly.written <= 0:
            _cleanup_temp_file(tmp_path)
            raise HTTPException(status_code=404, detail="No video clips are available to export yet.")

        project_name = zip_safe_name((snapshot.get("project") or {}).get("name"), project_id)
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
    async def approve_project_storyboard(project_id: str, command: CheckpointCommand | None = None) -> Any:
        kwargs = {"command": command} if command is not None else {}
        snapshot = await deps.continue_workflow_gate(project_id, "references", **kwargs)
        return snapshot["storyboardFrames"]

    @router.post("/api/projects/{project_id}/storyboard/{frame_id}/upload")
    async def upload_storyboard_frame(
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
        await deps.mark_frame_regeneration_dirty(
            "frame_reference_uploaded",
            source="ui_frame_upload",
            subject_id=frame_id,
        )
        await deps.ensure_pipeline_catchup(project_id)
        return {"imageUrl": deps.project_file_url(target.relative_to(project_dir))}

    return router
