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

import asyncio
import base64
import mimetypes
import re
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any, Literal
from uuid import uuid4

import httpx
from fastapi import FastAPI, File, HTTPException, Request, UploadFile, status
from PIL import Image as PILImage
from pydantic import BaseModel, ConfigDict, Field, model_validator

from media.paths import frame_image_path, frame_video_path, safe_media_filename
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
    sync_media_commit_to_cloud,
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
from pipeline.agent.skills.media_tools.reframe_media import (
    ReframeMediaInput,
    ReframeMediaResult,
    run_reframe_media,
)
from pipeline.ensemble.edit_presets import preset_catalogue, preset_template, render_preset
from pipeline.storyatom.graph_handle import open_story_atom_graph
from pipeline.storyatom.production_state import artifact_rel
from web.media_tools_service import (
    get_assets_persistence,
    list_revision_events,
    record_revision_event,
)
from web.workspace_assets import project_file_url
from web.workspace_state import invalidate_workspace_snapshot_cache


_REFERENCE_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
_REFERENCE_ASSET_DIRS = (
    "cast",
    "locations",
    "props",
    "frames/composed",
    "media_tools/references",
)
_REFERENCE_REMOTE_ASSET_KINDS = (
    "cast_asset",
    "location_asset",
    "prop_asset",
    "frame_image",
    "project_file",
)
_REFERENCE_ASSET_SKIP_PARTS = {
    ".cache",
    ".revisions",
    "__pycache__",
    "node_modules",
}
_MEDIA_SIZE_RATIO_TARGETS = {
    "square": 1.0,
    "landscape_4_3": 4 / 3,
    "landscape_3_2": 3 / 2,
    "landscape_16_9": 16 / 9,
    "portrait_3_4": 3 / 4,
    "portrait_2_3": 2 / 3,
    "portrait_9_16": 9 / 16,
}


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


def _normalize_reference_rel_path(raw: str) -> str:
    text = str(raw or "").strip().replace("\\", "/")
    if not text or text.startswith("/") or "://" in text:
        raise HTTPException(status_code=400, detail=f"invalid reference path: {raw!r}")
    pure = PurePosixPath(text)
    if any(part in {"", ".", ".."} for part in pure.parts):
        raise HTTPException(status_code=400, detail=f"invalid reference path: {raw!r}")
    rel = pure.as_posix()
    if Path(rel).suffix.lower() not in _REFERENCE_IMAGE_SUFFIXES:
        raise HTTPException(status_code=400, detail=f"unsupported reference media type: {raw!r}")
    if rel.startswith("cast/") and not _is_state_targeted_cast_reference_rel_path(rel):
        raise HTTPException(status_code=400, detail=f"cast reference must target a non-base state asset: {raw!r}")
    return rel


def _reference_media_refs(project_id: str, rel_paths: list[str]) -> list[MediaRef]:
    refs: list[MediaRef] = []
    seen: set[str] = set()
    for raw in rel_paths:
        rel = _normalize_reference_rel_path(raw)
        if rel in seen:
            continue
        seen.add(rel)
        refs.append(
            MediaRef(
                project_id=project_id,
                media_id=f"reference:{rel}",
                kind="image",
                rel_path=rel,
            )
        )
    return refs


def _project_child_path(project_dir: Path, rel_path: str) -> Path:
    root = project_dir.resolve()
    target = (root / rel_path).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"invalid reference path: {rel_path!r}") from exc
    return target


def _reference_asset_kind(rel_path: str) -> str:
    if rel_path.startswith("cast/"):
        return "cast"
    if rel_path.startswith("locations/"):
        return "location"
    if rel_path.startswith("props/"):
        return "prop"
    if rel_path.startswith("frames/composed/"):
        return "frame"
    if rel_path.startswith("media_tools/references/"):
        return "custom"
    return "image"


def _reference_asset_label(rel_path: str) -> str:
    stem = Path(rel_path).stem
    cleaned = re.sub(r"[_-]+", " ", stem).strip()
    return cleaned or Path(rel_path).name


def _is_reference_asset_rel_path(rel_path: str) -> bool:
    rel = str(rel_path or "").strip().replace("\\", "/").lstrip("./")
    if not rel or rel.startswith("/") or "://" in rel:
        return False
    pure = PurePosixPath(rel)
    if any(part in {"", ".", ".."} for part in pure.parts):
        return False
    if Path(pure.as_posix()).suffix.lower() not in _REFERENCE_IMAGE_SUFFIXES:
        return False
    if any(part in _REFERENCE_ASSET_SKIP_PARTS for part in pure.parts):
        return False
    normalized = pure.as_posix()
    if normalized.startswith("cast/") and not _is_state_targeted_cast_reference_rel_path(normalized):
        return False
    for prefix in _REFERENCE_ASSET_DIRS:
        prefix_norm = prefix.rstrip("/")
        if normalized == prefix_norm or normalized.startswith(f"{prefix_norm}/"):
            return True
    return False


def _is_state_targeted_cast_reference_rel_path(rel_path: str) -> bool:
    normalized = str(rel_path or "").strip().replace("\\", "/").lstrip("./")
    if not normalized.startswith(("cast/variants/", "cast/states/")):
        return False
    stem = Path(normalized).stem.lower()
    if stem.endswith("_base") or stem.endswith("_default") or stem.endswith("_default_base"):
        return False
    return True


def _media_size_for_dimensions(width: int, height: int, *, fallback: str = "landscape_16_9") -> str:
    if width <= 0 or height <= 0:
        return fallback
    ratio = width / height
    return min(
        _MEDIA_SIZE_RATIO_TARGETS,
        key=lambda name: abs(ratio - _MEDIA_SIZE_RATIO_TARGETS[name]) / _MEDIA_SIZE_RATIO_TARGETS[name],
    )


def _media_size_for_image_path(path: Path, *, fallback: str = "landscape_16_9") -> str:
    try:
        with PILImage.open(path) as image:
            width, height = image.size
    except Exception:  # noqa: bare-except-ok
        return fallback
    return _media_size_for_dimensions(int(width), int(height), fallback=fallback)


def _reference_asset_thumbnail_url(project_dir: Path, rel_path: str) -> str:
    rel = PurePosixPath(str(rel_path or "").replace("\\", "/").lstrip("./")).as_posix()
    url = f"/api/projects/{project_dir.name}/thumbnail/{rel}?w=180&h=120&fit=contain&format=webp&q=82"
    target = (project_dir / rel).resolve()
    try:
        target.relative_to(project_dir.resolve())
    except ValueError:
        return url
    if target.exists() and target.is_file():
        return f"{url}&v={target.stat().st_mtime_ns}"
    return url


def _reference_frame_segment(frame_id: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", str(frame_id or "").strip()).strip("_") or "frame"


def _add_frame_reference_context(after_frame_id: str | None, before_frame_id: str | None) -> str:
    after = _reference_frame_segment(after_frame_id or "start")
    before = _reference_frame_segment(before_frame_id or "end")
    return f"add_{after}_to_{before}"


async def _reference_asset_image_url(project_dir: Path, rel_path: str, *, persistence: Any | None = None) -> str:
    assets = persistence or get_assets_persistence(None)
    if assets is not None:
        try:
            row = await assets.get_asset_by_rel_path(project_dir.name, rel_path)
            if row and row.get("storage_bucket") and row.get("storage_object_path"):
                return await assets.create_signed_url(
                    str(row["storage_bucket"]),
                    str(row["storage_object_path"]),
                    expires_in=3600,
                    response_content_type=str(row.get("content_type") or "") or None,
                    width=360,
                    height=240,
                    resize="contain",
                    quality=82,
                    output_format="webp",
                )
        except Exception:  # noqa: bare-except-ok
            pass
    return _reference_asset_thumbnail_url(project_dir, rel_path)


async def _reference_asset_payload(
    project_dir: Path,
    rel_path: str,
    *,
    active: bool = False,
    persistence: Any | None = None,
) -> dict[str, Any]:
    return {
        "id": rel_path,
        "rel_path": rel_path,
        "image_url": await _reference_asset_image_url(project_dir, rel_path, persistence=persistence),
        "thumbnail_url": _reference_asset_thumbnail_url(project_dir, rel_path),
        "full_image_url": project_file_url(project_dir, rel_path),
        "label": _reference_asset_label(rel_path),
        "kind": _reference_asset_kind(rel_path),
        "active": active,
    }


async def _reference_asset_payloads(
    project_dir: Path,
    rel_paths: list[str],
    *,
    active_set: set[str],
) -> list[dict[str, Any]]:
    persistence = get_assets_persistence(None)
    return await asyncio.gather(
        *[
            _reference_asset_payload(
                project_dir,
                rel,
                active=rel in active_set,
                persistence=persistence,
            )
            for rel in rel_paths
        ]
    )


async def _active_reference_rel_paths(project_dir: Path, frame_id: str) -> list[str]:
    rels: list[str] = []
    root = project_dir.resolve()
    head_rel = frame_image_path(frame_id)
    try:
        await ensure_media_head_local(project_dir, head_rel)
    except FileNotFoundError:
        pass
    else:
        rels.append(head_rel)

    # Graph open and reference resolution off the loop (AGENTS.md rule 7;
    # 2026-09-04 audit S-3: these ran on the gateway loop per frame panel).
    paths: list[Path] = await asyncio.to_thread(
        _under_read_scope, _reference_paths_from_graph, project_dir, frame_id
    )

    for path in paths:
        try:
            rel = path.resolve().relative_to(root).as_posix()
        except ValueError:
            continue
        if Path(rel).suffix.lower() not in _REFERENCE_IMAGE_SUFFIXES:
            continue
        if not _is_reference_asset_rel_path(rel):
            continue
        try:
            await ensure_media_head_local(project_dir, rel)
        except FileNotFoundError:
            continue
        if rel not in rels:
            rels.append(rel)

    for rel in await asyncio.to_thread(_custom_reference_rel_paths, project_dir, frame_id):
        if rel not in rels:
            rels.append(rel)
    return rels


def _under_read_scope(fn: Any, *args: Any) -> Any:
    """Run one synchronous Story Atom read under a single graph scope (thread-side)."""
    from pipeline.storyatom.v15_graph import story_atom_graph_read_scope

    with story_atom_graph_read_scope():
        return fn(*args)


def _reference_paths_from_graph(project_dir: Path, frame_id: str) -> list[Path]:
    """Reference image paths the graph binds to one frame. Synchronous; thread-side."""
    story_atom = open_story_atom_graph(project_dir)
    paths: list[Path] = []
    if not story_atom.ready:
        return paths
    picture = next(
        (item for item in story_atom.pictures() if item.cid == frame_id),
        None,
    )
    if picture is None:
        return paths
    refs = story_atom.frame_reference_ids(picture)
    cids: list[str] = []
    for cast in refs.get("cast") or []:
        if isinstance(cast, dict):
            cids.extend(
                str(cast.get(key) or "").strip()
                for key in ("state_id", "age_id", "cast_id")
            )
    cids.extend(str(item or "").strip() for item in refs.get("props") or [])
    cids.extend(str(item or "").strip() for item in refs.get("prop_modes") or [])
    cids.append(str(refs.get("location") or "").strip())
    for cid in dict.fromkeys(item for item in cids if item):
        rel = artifact_rel(story_atom.production, cid, "image")
        if rel:
            paths.append(project_dir / rel)
    return paths


def _custom_reference_rel_paths(project_dir: Path, context_id: str) -> list[str]:
    rels: list[str] = []
    root = project_dir.resolve()
    custom_dir = root / "media_tools" / "references" / _reference_frame_segment(context_id)
    if custom_dir.exists():
        for path in sorted(custom_dir.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in _REFERENCE_IMAGE_SUFFIXES:
                continue
            try:
                rel = path.resolve().relative_to(root).as_posix()
            except ValueError:
                continue
            if rel not in rels:
                rels.append(rel)
    return rels


async def _add_frame_default_reference_rel_paths(
    project_dir: Path,
    *,
    after_frame_id: str | None,
    before_frame_id: str | None,
) -> list[str]:
    rels: list[str] = []
    for frame_id in (after_frame_id, before_frame_id):
        if not frame_id:
            continue
        head_rel = frame_image_path(frame_id)
        try:
            await ensure_media_head_local(project_dir, head_rel)
        except FileNotFoundError:
            pass
        else:
            rels.append(head_rel)
        for rel in await _active_reference_rel_paths(project_dir, frame_id):
            if rel not in rels:
                rels.append(rel)

    context_id = _add_frame_reference_context(after_frame_id, before_frame_id)
    for rel in await asyncio.to_thread(_custom_reference_rel_paths, project_dir, context_id):
        if rel not in rels:
            rels.append(rel)
    return rels


def _local_reference_rel_paths(project_dir: Path) -> list[str]:
    rels: list[str] = []
    root = project_dir.resolve()
    for folder in _REFERENCE_ASSET_DIRS:
        base = root / folder
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix.lower() not in _REFERENCE_IMAGE_SUFFIXES:
                continue
            try:
                rel = path.resolve().relative_to(root).as_posix()
            except ValueError:
                continue
            if not _is_reference_asset_rel_path(rel):
                continue
            if rel not in rels:
                rels.append(rel)
    return rels


async def _remote_reference_rel_paths(project_dir: Path) -> list[str]:
    persistence = get_assets_persistence(None)
    if persistence is None:
        return []
    try:
        rows = await persistence.list_project_assets(
            project_dir.name,
            asset_kinds=list(_REFERENCE_REMOTE_ASSET_KINDS),
        )
    except TypeError:
        rows = []
        for asset_kind in _REFERENCE_REMOTE_ASSET_KINDS:
            try:
                rows.extend(
                    await persistence.list_project_assets(
                        project_dir.name,
                        asset_kind=asset_kind,
                        limit=5000,
                    )
                )
            except Exception:  # noqa: bare-except-ok
                continue
    except Exception:  # noqa: bare-except-ok
        return []

    rels: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        rel = str(row.get("logical_path") or "").strip().replace("\\", "/").lstrip("./")
        if not _is_reference_asset_rel_path(rel):
            continue
        if rel not in rels:
            rels.append(rel)
    return rels


async def _available_reference_rel_paths(project_dir: Path) -> list[str]:
    rels: list[str] = []
    for rel in await asyncio.to_thread(_local_reference_rel_paths, project_dir):
        if rel not in rels:
            rels.append(rel)
    for rel in await _remote_reference_rel_paths(project_dir):
        if rel not in rels:
            rels.append(rel)
    return sorted(rels, key=lambda item: (_reference_asset_kind(item), _reference_asset_label(item), item))


async def _store_reference_upload(project_dir: Path, context_id: str, image: UploadFile) -> dict[str, Any]:
    raw_name = safe_media_filename(image.filename or "reference.png")
    suffix = Path(raw_name).suffix.lower()
    if suffix not in _REFERENCE_IMAGE_SUFFIXES:
        guessed = mimetypes.guess_extension(image.content_type or "") or ""
        suffix = ".jpg" if guessed == ".jpe" else guessed.lower()
    if suffix not in _REFERENCE_IMAGE_SUFFIXES:
        raise HTTPException(status_code=400, detail="upload must be an image reference")

    stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(raw_name).stem).strip("_") or "reference"
    rel_path = f"media_tools/references/{_reference_frame_segment(context_id)}/{stem}_{uuid4().hex[:10]}{suffix}"
    target = _project_child_path(project_dir, rel_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    data = await image.read()
    if not data:
        raise HTTPException(status_code=400, detail="uploaded reference image is empty")
    target.write_bytes(data)
    await sync_media_head_to_cloud(project_dir, rel_path, local_path=target)
    return await _reference_asset_payload(project_dir, rel_path, active=True)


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


def _frame_mutation_response(
    *,
    project_dir: Path,
    frame_id: str,
    head_rel: str,
    artifact_id: str,
    prediction_id: str | None,
    model: str | None,
    manifest_commit_id: str,
    prompt_used: str | None = None,
) -> dict[str, Any]:
    image_url = project_file_url(project_dir, head_rel)
    payload: dict[str, Any] = {
        "frame_id": frame_id,
        "head_rel_path": head_rel,
        "artifact_id": artifact_id,
        "prediction_id": prediction_id,
        "model": model,
        "manifest_commit_id": manifest_commit_id,
        "image_url": image_url,
        "thumbnail_url": image_url,
    }
    if prompt_used is not None:
        payload["prompt_used"] = prompt_used
    return payload


async def _sync_add_frame_outputs(
    project_dir: Path,
    *,
    output_rel_path: str,
    inserted_in_manifest: bool,
) -> None:
    await _sync_committed_head(project_dir, output_rel_path)
    if inserted_in_manifest:
        await _sync_committed_head(project_dir, "project_manifest.json")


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
    await sync_media_commit_to_cloud(project_dir, outcome.committed_pairs)
    await _sync_transition_output(project_dir, transition_rel_path)
    return outcome


class MassEditBridgeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["all_frames"] | FrameScope = "all_frames"
    chunk_size: int = Field(default=8, ge=1, le=8)


class EditFrameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_prompt: str = Field(min_length=1)
    reference_rel_paths: list[str] = Field(default_factory=list, max_length=12)


class RegenerateFrameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str | None = None
    reuse_seed: bool = False
    seed: int | None = None
    reference_rel_paths: list[str] = Field(default_factory=list, max_length=12)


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
    reference_rel_paths: list[str] = Field(default_factory=list, max_length=12)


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


class ReframeMediaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    frame_id: str = Field(min_length=1)
    pan_degrees: float = Field(default=0.0, ge=-180.0, le=180.0)
    tilt_degrees: float = Field(default=0.0, ge=-89.0, le=89.0)
    zoom_factor: float = Field(default=1.0, gt=0.0, le=8.0)
    target_aspect: str | None = None
    # ``resolve`` is retired with the narrative graphs whose previs it re-solved.
    mode: Literal["auto", "crop", "outpaint"] = "auto"


def _edit_preset_payloads(project_dir: Path, frame_id: str | None) -> list[dict[str, Any]]:
    """Preset catalogue with server-resolved placeholder candidates.

    ``replace_entity`` resolves one rendered candidate per entity visible in
    the requested frame; text-difference/outpaint presets ship the template
    for the client to prefill. Chips are prefills — free text stays primary.
    """
    entities: list[dict[str, str]] = []
    story_atom = open_story_atom_graph(project_dir)
    if story_atom.ready and frame_id:
        picture = next((item for item in story_atom.pictures() if item.cid == frame_id), None)
        if picture is not None:
            refs = story_atom.frame_reference_ids(picture)
            entity_ids: list[str] = []
            for cast in refs.get("cast") or []:
                if isinstance(cast, dict):
                    entity_ids.append(str(cast.get("cast_id") or ""))
            entity_ids.extend(str(item or "") for item in refs.get("props") or [])
            entity_ids.append(str(refs.get("location") or ""))
            for entity_id in dict.fromkeys(item for item in entity_ids if item):
                node = story_atom.node(entity_id) or {}
                name = str(node.get("name") or node.get("title") or entity_id)
                prior = str(
                    node.get("description")
                    or node.get("appearance")
                    or node.get("station")
                    or name
                )
                entities.append(
                    {"entity_id": entity_id, "entity_name": name, "prior_description": prior}
                )
    payloads: list[dict[str, Any]] = []
    for preset in preset_catalogue():
        item: dict[str, Any] = {
            "preset_id": preset.preset_id,
            "mode": preset.mode,
            "scope": preset.scope,
            "placeholders": list(preset.placeholders),
            "requires_reference": preset.requires_reference,
            "template": preset_template(preset.preset_id),
        }
        if preset.preset_id == "replace_entity":
            item["prompt_candidates"] = [
                {
                    **entity,
                    "prompt": render_preset(
                        "replace_entity",
                        prior_description=entity["prior_description"],
                        entity_name=entity["entity_name"],
                    ),
                }
                for entity in entities
            ]
        elif not preset.placeholders:
            item["prompt_candidates"] = [{"prompt": render_preset(preset.preset_id)}]
        else:
            item["prompt_candidates"] = []
        payloads.append(item)
    return payloads


def register_media_tools_routes(app: FastAPI, *, checkpoint_edits: Any = None) -> None:
    # Imports are local to dodge gateway_app ↔ routes circular-import risk
    # during module load. Resolved at registration time.
    from web.gateway_app import (
        require_authenticated_user,
        resolve_authorized_project_dir,
    )

    @app.get("/bridge/projects/{project_id}/edit-workspace")
    async def bridge_edit_workspace(project_id: str, request: Request) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        actor = str(user.get("id") or "")
        if not actor:
            raise HTTPException(401, detail={"code": "human_edit_authenticated_actor_required"})
        if checkpoint_edits is None:
            raise HTTPException(409, detail={"code": "human_edit_publication_unavailable"})
        project_dir = await resolve_authorized_project_dir(actor, project_id)
        return await checkpoint_edits.paired_workspace(project_id=project_id, actor_user_id=actor,
            project_dir=project_dir)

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
        if not user.get("id"):
            raise HTTPException(401, detail={"code": "human_edit_authenticated_actor_required"})
        raise HTTPException(409, detail={"code": "human_edit_paid_execution_binding_required",
            "message": "This mutation requires registered publication or an admitted compiler job with a held execution fence."})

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

    @app.get("/bridge/projects/{project_id}/frames/{frame_id}/reference-assets")
    async def bridge_list_frame_reference_assets(
        project_id: str,
        frame_id: str,
        request: Request,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
        if not owner_user_id:
            raise HTTPException(status_code=401, detail="missing user id")
        project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)

        active_rels = await _active_reference_rel_paths(project_dir, frame_id)
        active_set = set(active_rels)
        available_rels = await _available_reference_rel_paths(project_dir)
        for rel in active_rels:
            if rel not in available_rels:
                available_rels.append(rel)

        return {
            "frame_id": frame_id,
            "active": await _reference_asset_payloads(
                project_dir,
                active_rels,
                active_set=active_set,
            ),
            "available": await _reference_asset_payloads(
                project_dir,
                available_rels,
                active_set=active_set,
            ),
        }

    @app.post("/bridge/projects/{project_id}/frames/{frame_id}/reference-assets/upload")
    async def bridge_upload_frame_reference_asset(
        project_id: str,
        frame_id: str,
        request: Request,
        image: UploadFile = File(...),
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        if not user.get("id"):
            raise HTTPException(401, detail={"code": "human_edit_authenticated_actor_required"})
        raise HTTPException(409, detail={"code": "human_edit_paid_execution_binding_required",
            "message": "This mutation requires registered publication or an admitted compiler job with a held execution fence."})

    @app.get("/bridge/projects/{project_id}/add-frame/reference-assets")
    async def bridge_list_add_frame_reference_assets(
        project_id: str,
        request: Request,
        after_frame_id: str | None = None,
        before_frame_id: str | None = None,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
        if not owner_user_id:
            raise HTTPException(status_code=401, detail="missing user id")
        project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)

        active_rels = await _add_frame_default_reference_rel_paths(
            project_dir,
            after_frame_id=after_frame_id,
            before_frame_id=before_frame_id,
        )
        active_set = set(active_rels)
        available_rels = await _available_reference_rel_paths(project_dir)
        for rel in active_rels:
            if rel not in available_rels:
                available_rels.append(rel)

        return {
            "context_id": _add_frame_reference_context(after_frame_id, before_frame_id),
            "after_frame_id": after_frame_id,
            "before_frame_id": before_frame_id,
            "active": await _reference_asset_payloads(
                project_dir,
                active_rels,
                active_set=active_set,
            ),
            "available": await _reference_asset_payloads(
                project_dir,
                available_rels,
                active_set=active_set,
            ),
        }

    @app.post("/bridge/projects/{project_id}/add-frame/reference-assets/upload")
    async def bridge_upload_add_frame_reference_asset(
        project_id: str,
        request: Request,
        after_frame_id: str | None = None,
        before_frame_id: str | None = None,
        image: UploadFile = File(...),
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        if not user.get("id"):
            raise HTTPException(401, detail={"code": "human_edit_authenticated_actor_required"})
        raise HTTPException(409, detail={"code": "human_edit_paid_execution_binding_required",
            "message": "This mutation requires registered publication or an admitted compiler job with a held execution fence."})

    @app.post("/bridge/projects/{project_id}/frames/{frame_id}/edit")
    async def bridge_edit_frame(
        project_id: str,
        frame_id: str,
        request: Request,
        body: EditFrameRequest,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        if not user.get("id"):
            raise HTTPException(401, detail={"code": "human_edit_authenticated_actor_required"})
        raise HTTPException(409, detail={"code": "human_edit_paid_execution_binding_required",
            "message": "This mutation requires registered publication or an admitted compiler job with a held execution fence."})

    @app.post("/bridge/projects/{project_id}/frames/{frame_id}/regenerate")
    async def bridge_regenerate_frame(
        project_id: str,
        frame_id: str,
        request: Request,
        body: RegenerateFrameRequest,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        if not user.get("id"):
            raise HTTPException(401, detail={"code": "human_edit_authenticated_actor_required"})
        raise HTTPException(409, detail={"code": "human_edit_paid_execution_binding_required",
            "message": "This mutation requires registered publication or an admitted compiler job with a held execution fence."})

    @app.post("/bridge/projects/{project_id}/frames/{frame_id}/revert")
    async def bridge_revert_frame(
        project_id: str,
        frame_id: str,
        request: Request,
        body: RevertFrameRequest,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        if not user.get("id"):
            raise HTTPException(401, detail={"code": "human_edit_authenticated_actor_required"})
        raise HTTPException(409, detail={"code": "human_edit_paid_execution_binding_required",
            "message": "This mutation requires registered publication or an admitted compiler job with a held execution fence."})

    @app.post("/bridge/projects/{project_id}/clips/{frame_id}/extend")
    async def bridge_extend_clip(
        project_id: str,
        frame_id: str,
        request: Request,
        body: ExtendClipRequest,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        if not user.get("id"):
            raise HTTPException(401, detail={"code": "human_edit_authenticated_actor_required"})
        raise HTTPException(409, detail={"code": "human_edit_paid_execution_binding_required",
            "message": "This mutation requires registered publication or an admitted compiler job with a held execution fence."})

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
        # Fall back to Supabase audit trail when local revisions are empty
        # (e.g. ephemeral filesystem between deploys).
        audit_events: list[dict[str, Any]] = []
        if not items:
            audit_events = await list_revision_events(
                project_id, f"frame:{frame_id}", limit=12,
            )
        return {
            "frame_id": frame_id,
            "revisions": items,
            "audit_history": audit_events,
        }

    @app.post("/bridge/projects/{project_id}/frames/{frame_id}/revisions/{index}/restore")
    async def bridge_restore_revision(
        project_id: str,
        frame_id: str,
        index: int,
        request: Request,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        if not user.get("id"):
            raise HTTPException(401, detail={"code": "human_edit_authenticated_actor_required"})
        raise HTTPException(409, detail={"code": "human_edit_paid_execution_binding_required",
            "message": "This mutation requires registered publication or an admitted compiler job with a held execution fence."})

    @app.post("/bridge/projects/{project_id}/frames/{frame_id}/upload")
    async def bridge_upload_frame_image(
        project_id: str,
        frame_id: str,
        request: Request,
        image: UploadFile = File(...),
    ) -> dict[str, Any]:
        from web.checkpoint_edit_publication import require_edit_command, require_edit_authority
        user = await require_authenticated_user(request)
        actor = str(user.get("id") or "")
        if not actor:
            raise HTTPException(401, detail={"code": "human_edit_authenticated_actor_required"})
        command = require_edit_command(request.headers.get("X-Morpheus-Command-Id"))
        authority = require_edit_authority(request.headers.get("X-Morpheus-Edit-Authority"))
        if checkpoint_edits is None:
            raise HTTPException(409, detail={"code": "human_edit_publication_unavailable"})
        project_dir = await resolve_authorized_project_dir(actor, project_id)
        from web.gateway_write_leases import (
            implicit_session_id, session_id_from_request, upsert_write_lease,
            writer_lease_conflict_response,
        )
        session_id = session_id_from_request(request) or implicit_session_id(actor)
        lease = upsert_write_lease(project_id, actor, str(user.get("email") or ""),
            session_id, claim_if_missing=True, renew=True)
        if lease is not None and not lease.is_owned_by(actor, session_id):
            return writer_lease_conflict_response(project_id, actor, session_id, lease)
        result = await checkpoint_edits.publish(project_id=project_id, actor_user_id=actor,
            project_dir=project_dir, command_id=command, operation="upload",
            payload={"frameId": frame_id, "filename": image.filename or ".png"},
            expected_authority=authority, content=await image.read())
        image_url = result["value"]["imageUrl"]
        # The immutable SQL publication receipt identifies the edit. It is
        # never presented as a legacy local manifest/archive commit.
        return {"frame_id": frame_id, "image_url": image_url, "thumbnail_url": image_url,
            "command_id": command, "publication_receipt": result["receipt"]}

    @app.post("/bridge/projects/{project_id}/frames/add")
    async def bridge_add_frame(
        project_id: str,
        request: Request,
        body: AddFrameRequest,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        if not user.get("id"):
            raise HTTPException(401, detail={"code": "human_edit_authenticated_actor_required"})
        raise HTTPException(409, detail={"code": "human_edit_paid_execution_binding_required",
            "message": "This mutation requires registered publication or an admitted compiler job with a held execution fence."})

    @app.post("/bridge/projects/{project_id}/media/transform")
    async def bridge_transform_media(
        project_id: str,
        request: Request,
        body: TransformMediaRequest,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        if not user.get("id"):
            raise HTTPException(401, detail={"code": "human_edit_authenticated_actor_required"})
        raise HTTPException(409, detail={"code": "human_edit_paid_execution_binding_required",
            "message": "This mutation requires registered publication or an admitted compiler job with a held execution fence."})

    @app.get("/bridge/projects/{project_id}/media/edit-presets")
    async def bridge_list_edit_presets(
        project_id: str,
        request: Request,
        frame_id: str | None = None,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
        if not owner_user_id:
            raise HTTPException(status_code=401, detail="missing user id")
        project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)
        presets = await asyncio.to_thread(
            _under_read_scope, _edit_preset_payloads, project_dir, frame_id
        )
        return {
            "frame_id": frame_id or "",
            "presets": presets,
        }

    @app.post("/bridge/projects/{project_id}/media/reframe")
    async def bridge_reframe_media(
        project_id: str,
        request: Request,
        body: ReframeMediaRequest,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        if not user.get("id"):
            raise HTTPException(401, detail={"code": "human_edit_authenticated_actor_required"})
        raise HTTPException(409, detail={"code": "human_edit_paid_execution_binding_required",
            "message": "This mutation requires registered publication or an admitted compiler job with a held execution fence."})

    @app.post("/bridge/projects/{project_id}/clips/transition")
    async def bridge_transition_clips(
        project_id: str,
        request: Request,
        body: TransitionClipsRequest,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        if not user.get("id"):
            raise HTTPException(401, detail={"code": "human_edit_authenticated_actor_required"})
        raise HTTPException(409, detail={"code": "human_edit_paid_execution_binding_required",
            "message": "This mutation requires registered publication or an admitted compiler job with a held execution fence."})
