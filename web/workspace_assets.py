from __future__ import annotations

from pathlib import Path

from media.paths import entity_upload_media_path, frame_image_path


_VERSIONED_ASSET_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".bmp",
    ".svg",
    ".mp4",
    ".mov",
    ".webm",
}


def project_file_url(project_dir: Path, rel_path: str | Path | None) -> str | None:
    if not rel_path:
        return None
    rel = Path(rel_path).as_posix().lstrip("./")
    if not rel:
        return None
    project_id = project_dir.name
    url = f"/api/projects/{project_id}/file/{rel}"
    target = (project_dir / rel).resolve()
    if target.exists() and target.is_file() and target.suffix.lower() in _VERSIONED_ASSET_SUFFIXES:
        stat = target.stat()
        return f"{url}?v={stat.st_mtime_ns}"
    return url


def project_thumbnail_url(
    project_dir: Path,
    rel_path: str | Path | None,
    *,
    width: int = 200,
    height: int = 113,
    fit: str = "inside",
    fmt: str = "webp",
    quality: int = 82,
) -> str | None:
    """Build a resized-thumbnail URL via the existing /thumbnail/ route.

    Frame composites are rendered at 4K (~18MB PNG each — see
    pipeline/handlers/frame.py); serving that directly into a ~200px
    timeline tile means every visible frame pays for a full-res
    download it never displays at full size. The gateway's thumbnail
    route (web/routes/project_files.py) already resizes + caches
    (Cache-Control: immutable) — this just points frame tiles at it,
    same pattern as media_tools.py:_reference_asset_thumbnail_url.
    Defaults are a 200x113 maximum bounding box. ``inside`` keeps the source
    aspect ratio and never upscales; the dimensions size the download rather
    than imposing a crop on the authored media.
    """
    if not rel_path:
        return None
    rel = Path(rel_path).as_posix().lstrip("./")
    if not rel:
        return None
    project_id = project_dir.name
    url = (
        f"/api/projects/{project_id}/thumbnail/{rel}"
        f"?w={width}&h={height}&fit={fit}&format={fmt}&q={quality}"
    )
    target = (project_dir / rel).resolve()
    if target.exists() and target.is_file() and target.suffix.lower() in _VERSIONED_ASSET_SUFFIXES:
        stat = target.stat()
        return f"{url}&v={stat.st_mtime_ns}"
    return url


def entity_upload_path(
    project_dir: Path,
    entity_id: str,
    entity_type: str,
    filename_suffix: str,
    *,
    cast_id: str = "",
) -> Path:
    raw = str(filename_suffix or "").strip()
    ext = raw.lower() if raw.startswith(".") and "/" not in raw and "\\" not in raw else Path(raw).suffix.lower()
    ext = ext or ".png"
    return project_dir / entity_upload_media_path(
        entity_type, entity_id, ext, cast_id=cast_id
    )


def frame_upload_path(project_dir: Path, frame_id: str, filename_suffix: str) -> Path:
    raw = str(filename_suffix or "").strip()
    ext = raw.lower() if raw.startswith(".") and "/" not in raw and "\\" not in raw else Path(raw).suffix.lower()
    ext = ext or ".png"
    return project_dir / frame_image_path(frame_id, ext)
