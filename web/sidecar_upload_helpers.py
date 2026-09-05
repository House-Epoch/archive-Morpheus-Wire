from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

from core.storage_policy import require_cloud_project_storage
from media.paths import entity_image_candidates
from pipeline.media.operator_lock import lock_path_for, write_operator_lock
from web.workspace_assets import entity_upload_path


_ENTITY_UPLOAD_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")

# Handle size for reference uploads. Anything longer than 2K is scaled to
# fit before it is written. Matches prepareImageUpload.ts — a large still
# is resized, never refused.
UPLOAD_HANDLE_MAX_EDGE = 2048


@dataclass(frozen=True)
class AssetPersistenceDependencies:
    get_assets_persistence: Callable[[Any], Any]
    http_client: Any
    should_persist_rel_path: Callable[[str], bool]
    log_exception: Callable[..., None]


def entity_image_candidate_rels(entity_type: str, entity_id: str) -> list[str]:
    rels: list[str] = []
    seen: set[str] = set()
    for candidate in entity_image_candidates(entity_type, entity_id):
        normalized = Path(candidate).as_posix().lstrip("./")
        if not normalized:
            continue
        if any(token in normalized for token in ("*", "?", "[")):
            if normalized.endswith(".*"):
                expanded = [
                    f"{normalized[:-2]}{suffix}"
                    for suffix in _ENTITY_UPLOAD_IMAGE_SUFFIXES
                ]
            else:
                expanded = []
        else:
            expanded = [normalized]
        for rel in expanded:
            if rel and rel not in seen:
                rels.append(rel)
                seen.add(rel)
    return rels


def remove_stale_entity_image_files(
    project_dir: Path,
    entity_type: str,
    entity_id: str,
    *,
    keep: Path,
    log_exception: Callable[..., None],
) -> list[str]:
    keep_resolved = keep.resolve()
    removed: list[str] = []
    for rel in entity_image_candidate_rels(entity_type, entity_id):
        candidate = project_dir / rel
        if candidate.suffix.lower() not in _ENTITY_UPLOAD_IMAGE_SUFFIXES:
            continue
        try:
            if candidate.resolve() == keep_resolved:
                continue
            if not candidate.exists() or not candidate.is_file():
                continue
            candidate.unlink()
            removed.append(rel)
        except OSError as exc:
            log_exception(
                "EntityUpload",
                "stale_entity_image_unlink_failed",
                exc,
                level=logging.WARNING,
                project_id=project_dir.name,
                entity_id=entity_id,
                rel_path=rel,
            )
    return removed


def normalize_uploaded_image(raw_bytes: bytes) -> Image.Image:
    """Decode an upload and downsize anything above 2K.

    This is the first handling step. The browser usually already did the
    same resize; we do it again so a direct API call cannot sneak a 4K
    plate into the rest of the pipeline. There is no refuse ceiling.
    """
    try:
        with Image.open(BytesIO(raw_bytes)) as source:
            if getattr(source, "is_animated", False):
                source.seek(0)
            image = ImageOps.exif_transpose(source)
            has_alpha = image.mode in {"RGBA", "LA"} or "transparency" in image.info
            if image.mode not in {"RGB", "RGBA"}:
                image = image.convert("RGBA" if has_alpha else "RGB")
            else:
                image = image.copy()
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        OSError,
        ValueError,
    ) as exc:
        raise HTTPException(status_code=415, detail=f"Unable to decode uploaded image: {exc}") from exc

    width, height = image.size
    long_edge = max(width, height)
    if long_edge > UPLOAD_HANDLE_MAX_EDGE:
        scale = UPLOAD_HANDLE_MAX_EDGE / float(long_edge)
        image = image.resize(
            (max(1, round(width * scale)), max(1, round(height * scale))),
            Image.Resampling.LANCZOS,
        )
    return image


def _write_upload_png(target: Path, raw_bytes: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    image = normalize_uploaded_image(raw_bytes)
    image.save(target, format="PNG", optimize=True)


def save_entity_upload_as_png(
    project_dir: Path,
    entity_id: str,
    entity_type: str,
    raw_bytes: bytes,
    *,
    log_exception: Callable[..., None],
    cast_id: str = "",
) -> tuple[Path, list[str]]:
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded image is empty")

    target = entity_upload_path(
        project_dir, entity_id, entity_type, ".png", cast_id=cast_id
    )
    stale_rel_paths = [
        rel
        for rel in entity_image_candidate_rels(entity_type, entity_id)
        if rel != target.relative_to(project_dir).as_posix()
    ]

    write_operator_lock(target)
    try:
        _write_upload_png(target, raw_bytes)
    except Exception:
        lock_path_for(target).unlink(missing_ok=True)
        raise

    remove_stale_entity_image_files(
        project_dir,
        entity_type,
        entity_id,
        keep=target,
        log_exception=log_exception,
    )
    return target, stale_rel_paths


def save_entity_state_upload_as_png(
    project_dir: Path,
    rel_path: str,
    raw_bytes: bytes,
) -> Path:
    """Normalize an uploaded per-state reference to PNG at its canonical path.

    ``rel_path`` must already be the renderer's canonical variant path for the
    targeted entity state (resolved from the graph), so the reference render
    skips it instead of regenerating over it.
    """
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded image is empty")
    normalized = str(rel_path or "").strip().replace("\\", "/").lstrip("/")
    if not normalized or ".." in normalized.split("/"):
        raise HTTPException(status_code=400, detail="Invalid upload target path")
    target = project_dir / normalized
    write_operator_lock(target)
    try:
        _write_upload_png(target, raw_bytes)
    except Exception:
        lock_path_for(target).unlink(missing_ok=True)
        raise
    return target


def save_cover_upload_as_png(project_dir: Path, raw_bytes: bytes) -> Path:
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Empty upload")
    target = project_dir / "reports" / "project_cover.png"
    _write_upload_png(target, raw_bytes)
    return target


def record_cover_upload_meta(project_dir: Path) -> None:
    reports_dir = project_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat()
    summary_path = reports_dir / "project_cover_summary.md"
    meta_path = reports_dir / "project_cover_meta.json"
    summary = "User uploaded project cover."
    summary_path.write_text(
        "\n".join(
            [
                "# Project Cover Summary",
                "",
                f"- Project: `{project_dir.name}`",
                "",
                summary,
                "",
            ]
        ),
        encoding="utf-8",
    )
    meta_path.write_text(
        json.dumps(
            {
                "projectName": project_dir.name,
                "summary": summary,
                "imagePath": "reports/project_cover.png",
                "summaryPath": "reports/project_cover_summary.md",
                "model": "user-upload",
                "generationStatus": "uploaded",
                "generatedAt": now,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    manifest_path = project_dir / "project_manifest.json"
    if not manifest_path.exists():
        return
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(manifest, dict):
        return
    project = manifest.setdefault("project", {})
    if not isinstance(project, dict):
        project = {}
        manifest["project"] = project
    cover = {
        "imagePath": "reports/project_cover.png",
        "summaryPath": "reports/project_cover_summary.md",
        "metaPath": "reports/project_cover_meta.json",
        "summary": summary,
        "generationStatus": "uploaded",
        "generatedAt": now,
    }
    project["cover"] = cover
    project["coverImagePath"] = cover["imagePath"]
    project["coverSummaryPath"] = cover["summaryPath"]
    project["coverMetaPath"] = cover["metaPath"]
    tmp_path = manifest_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, manifest_path)


async def delete_stale_project_assets_if_needed(
    project_dir: Path,
    rel_paths: list[str],
    *,
    deps: AssetPersistenceDependencies,
) -> None:
    if not rel_paths:
        return
    persistence = deps.get_assets_persistence(deps.http_client)
    delete_asset = getattr(persistence, "delete_asset_by_rel_path", None) if persistence is not None else None
    if delete_asset is None:
        return
    for rel in rel_paths:
        if not deps.should_persist_rel_path(rel):
            continue
        try:
            await delete_asset(project_dir.name, rel)
        except Exception as exc:
            deps.log_exception(
                "SupabasePersistence",
                "stale_entity_asset_row_delete_failed",
                exc,
                level=logging.WARNING,
                project_id=project_dir.name,
                asset_path=rel,
            )


async def sync_project_asset_if_needed(
    project_dir: Path,
    rel_path: str | Path,
    *,
    deps: AssetPersistenceDependencies,
) -> dict[str, Any] | None:
    # Missing credentials must not turn a required cloud write into a local
    # success. The persistence check below reports the configuration failure.
    cloud_required = require_cloud_project_storage()
    candidate = Path(rel_path)
    target = candidate.resolve() if candidate.is_absolute() else (project_dir / candidate).resolve()
    try:
        normalized = target.relative_to(project_dir.resolve()).as_posix()
    except ValueError as exc:
        raise ValueError(f"project asset path escapes project root: {rel_path}") from exc
    if not normalized or not deps.should_persist_rel_path(normalized):
        return None
    persistence = deps.get_assets_persistence(deps.http_client)
    if persistence is None:
        if cloud_required:
            raise RuntimeError("Supabase persistence is required for web project writes")
        return None
    from persistence.assets.core import _path_exists, _path_is_file

    # Path.exists() is false at the Windows 260-char MAX_PATH ceiling, which
    # spend-auth files hit (owner uuid + project id + 64-char plan hash).
    # The local write already uses a long-path prefix; the publish check
    # must too, or the voucher never reaches Storage.
    if not _path_exists(target) or not _path_is_file(target):
        if cloud_required:
            raise FileNotFoundError(
                f"required project asset is missing before publish: {normalized}"
            )
        return None
    try:
        return await persistence.ensure_asset_synced(project_dir, normalized, local_path=target)
    except Exception as exc:
        deps.log_exception(
            "SupabasePersistence",
            "asset_sync_failed",
            exc,
            level=logging.WARNING,
            project_id=project_dir.name,
            asset_path=normalized,
        )
        if cloud_required:
            raise
    return None
