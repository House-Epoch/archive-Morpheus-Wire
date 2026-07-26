from __future__ import annotations

import hashlib
import logging
import mimetypes
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from fastapi.responses import FileResponse, RedirectResponse
from PIL import Image, ImageOps, UnidentifiedImageError


MEDIA_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mov"}
THUMBNAIL_CACHE_DIR = ".cache/thumbnails"
THUMBNAIL_SUPPORTED_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
THUMBNAIL_FORMAT_MAP = {
    "webp": ("WEBP", ".webp"),
    "jpg": ("JPEG", ".jpg"),
    "jpeg": ("JPEG", ".jpg"),
    "png": ("PNG", ".png"),
}


@dataclass(frozen=True)
class ProjectFileResponseDependencies:
    get_assets_persistence: Callable[[Any], Any | None]
    http_client: Any
    should_persist_rel_path: Callable[[str], bool]
    log_exception: Callable[..., None]
    logger: logging.Logger = logging.getLogger(__name__)


async def project_file_response(
    project_dir: Path,
    requested_path: str,
    *,
    deps: ProjectFileResponseDependencies,
) -> FileResponse | RedirectResponse:
    from core.storage_policy import require_cloud_project_storage

    normalized = Path(requested_path).as_posix().lstrip("./")
    target = (project_dir / normalized).resolve()
    if not str(target).startswith(str(project_dir.resolve())):
        raise HTTPException(status_code=403, detail="Requested path escapes project root")

    persistence = deps.get_assets_persistence(deps.http_client)
    is_media = Path(normalized).suffix.lower() in MEDIA_SUFFIXES
    cloud_required = require_cloud_project_storage()
    persistable = deps.should_persist_rel_path(normalized)

    if cloud_required and persistence is None and (is_media or persistable):
        raise HTTPException(
            status_code=503,
            detail="Cloud storage is required for web project assets but is not configured",
        )

    if persistence is not None and persistable:
        try:
            signed_url = await persistence.get_signed_url_for_rel_path(project_dir, normalized)
            return RedirectResponse(
                signed_url,
                status_code=307,
                headers={
                    "Cache-Control": "no-store, no-cache, max-age=0, must-revalidate",
                    "Pragma": "no-cache",
                    "Expires": "0",
                },
            )
        except FileNotFoundError:
            if target.exists() and target.is_file():
                try:
                    await persistence.ensure_asset_synced(project_dir, normalized, local_path=target)
                    signed_url = await persistence.get_signed_url_for_rel_path(project_dir, normalized)
                    return RedirectResponse(signed_url, status_code=307)
                except Exception as sync_exc:
                    deps.log_exception(
                        "SupabasePersistence",
                        "project_file_sync_then_sign_failed",
                        sync_exc,
                        level=logging.WARNING,
                        project_id=project_dir.name,
                        asset_path=normalized,
                    )
                    raise HTTPException(
                        status_code=502,
                        detail="Storage sync failed for project asset",
                    )
            if is_media or cloud_required:
                raise HTTPException(status_code=404, detail="Project asset not found in cloud storage")
        except Exception as exc:
            deps.log_exception(
                "SupabasePersistence",
                "signed_url_resolution_failed",
                exc,
                level=logging.WARNING,
                project_id=project_dir.name,
                asset_path=normalized,
            )
            if is_media or cloud_required:
                raise HTTPException(
                    status_code=502,
                    detail="Storage sign failed for project asset",
                )

    if not target.exists() or not target.is_file():
        deps.logger.warning(
            "project_file_404 project_id=%s rel_path=%s",
            project_dir.name,
            normalized,
        )
        raise HTTPException(status_code=404, detail="Project file not found")

    if is_media and target.stat().st_size == 0:
        deps.logger.warning(
            "project_file_empty project_id=%s rel_path=%s",
            project_dir.name,
            normalized,
        )
        raise HTTPException(status_code=404, detail="Media asset is empty")

    # Web role (and explicit cloud-required mode): never serve project assets
    # from the runtime filesystem as authority — only signed cloud URLs.
    if cloud_required or (persistence is not None and is_media):
        deps.logger.warning(
            "project_file_local_fallback_blocked project_id=%s rel_path=%s cloud_required=%s",
            project_dir.name,
            normalized,
            cloud_required,
        )
        raise HTTPException(
            status_code=404,
            detail="Project asset must be served from cloud storage",
        )

    suffix = Path(target).suffix.lower()
    media_type = "video/mp4" if suffix == ".mp4" else mimetypes.guess_type(str(target))[0] or "application/octet-stream"
    return FileResponse(
        target,
        media_type=media_type,
        headers={
            "Cache-Control": "no-store, no-cache, max-age=0, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


def sanitize_thumbnail_dimension(value: int | None, fallback: int) -> int:
    if value is None:
        return fallback
    return max(64, min(2048, int(value)))


def thumbnail_media_type(fmt: str) -> str:
    if fmt == "png":
        return "image/png"
    if fmt in {"jpg", "jpeg"}:
        return "image/jpeg"
    return "image/webp"


def thumbnail_cache_path(
    project_dir: Path,
    target: Path,
    width: int,
    height: int,
    fit: str,
    fmt: str,
    quality: int,
) -> Path:
    rel = target.relative_to(project_dir).as_posix()
    signature = f"{rel}|{target.stat().st_mtime_ns}|{width}|{height}|{fit}|{fmt}|{quality}"
    digest = hashlib.sha1(signature.encode("utf-8")).hexdigest()
    _, suffix = THUMBNAIL_FORMAT_MAP[fmt]
    return project_dir / THUMBNAIL_CACHE_DIR / digest[:2] / f"{digest}{suffix}"


def render_thumbnail(
    project_dir: Path,
    target: Path,
    width: int,
    height: int,
    fit: str,
    fmt: str,
    quality: int = 84,
) -> Path:
    target_suffix = target.suffix.lower()
    if target_suffix not in THUMBNAIL_SUPPORTED_SUFFIXES:
        raise HTTPException(status_code=415, detail="Thumbnail proxy only supports image assets")

    cache_path = thumbnail_cache_path(project_dir, target, width, height, fit, fmt, quality)
    if cache_path.exists() and cache_path.stat().st_size > 0:
        return cache_path

    try:
        source_image = Image.open(target)
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(status_code=415, detail=f"Unable to decode image asset: {exc}") from exc

    resampling = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.LANCZOS)
    image = ImageOps.exif_transpose(source_image)
    if fit == "contain":
        thumb = ImageOps.contain(image, (width, height), method=resampling)
    elif fit == "inside":
        thumb = image.copy()
        thumb.thumbnail((width, height), resampling)
    else:
        thumb = ImageOps.fit(image, (width, height), method=resampling)

    pil_format, _ = THUMBNAIL_FORMAT_MAP[fmt]
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    save_kwargs: dict[str, Any] = {"optimize": True}
    if pil_format == "WEBP":
        save_kwargs.update({"quality": quality, "method": 6})
    elif pil_format == "JPEG":
        thumb = thumb.convert("RGB")
        save_kwargs.update({"quality": 86, "progressive": True})
    elif thumb.mode not in {"RGB", "RGBA"}:
        thumb = thumb.convert("RGBA")

    thumb.save(cache_path, pil_format, **save_kwargs)
    return cache_path


def thumbnail_response(
    project_dir: Path,
    requested_path: str,
    *,
    width: int | None,
    height: int | None,
    fit: str,
    fmt: str,
    quality: int | None = None,
) -> FileResponse:
    target = (project_dir / requested_path).resolve()
    if not str(target).startswith(str(project_dir.resolve())):
        raise HTTPException(status_code=403, detail="Requested path escapes project root")
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Project file not found")

    normalized_fit = str(fit or "cover").strip().lower()
    if normalized_fit not in {"cover", "contain", "inside"}:
        raise HTTPException(status_code=400, detail="Unsupported thumbnail fit mode")

    normalized_fmt = str(fmt or "webp").strip().lower()
    if normalized_fmt not in THUMBNAIL_FORMAT_MAP:
        raise HTTPException(status_code=400, detail="Unsupported thumbnail format")

    clamped_quality = 84 if quality is None else max(50, min(95, int(quality)))

    thumb_width = sanitize_thumbnail_dimension(width, 640)
    thumb_height = sanitize_thumbnail_dimension(height, 360)
    thumb_path = render_thumbnail(
        project_dir,
        target,
        thumb_width,
        thumb_height,
        normalized_fit,
        normalized_fmt,
        quality=clamped_quality,
    )
    return FileResponse(
        thumb_path,
        media_type=thumbnail_media_type(normalized_fmt),
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
        },
    )
