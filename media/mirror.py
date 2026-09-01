"""Supabase Storage mirror for per-user project media.

Background
----------
Every project on disk lives under PROJECTS_ROOT/{owner_user_id}/{project_id}/
with subdirectories `cast/`, `locations/`, `props/`, `frames/composed/`,
`video/clips/`, `video/export/`, and `reports/` (for the project cover). The
pipeline writes those files directly; this module mirrors each media write to
the Supabase Storage bucket `user-media` so the browser can stream them from
the Supabase CDN via short-lived signed URLs instead of proxying through the
Railway origin.

Responsibilities kept small:
- `upload_media_file(...)` uploads a single local file to the per-user prefix.
- `create_signed_url(...)` issues a signed URL (default 1 hour TTL) for a given
  stored object.
- `relative_storage_path(...)` maps an on-disk file under PROJECTS_ROOT to the
  `{user_id}/{project_id}/{kind}/{filename}` layout used inside the bucket.

The module is intentionally decoupled from FastAPI so the same helpers can be
called from the reconciler watcher loop (added in a follow-up commit) without
pulling a request context through.
"""
from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
from typing import Any

import httpx
from core.logging import configure_logging, log_event
from core.windows_path import path_for_io, path_is_dir
from media.paths import (
    KIND_BY_PREFIX,
    MIRRORABLE_SUFFIXES,
    cast_composites_dir,
    cast_variants_dir,
    canonical_relative_media_path,
    frame_composed_dir,
    location_primary_dir,
    media_content_type,
    prop_generated_dir,
    relative_media_path_candidates,
    storage_kind_for_relative_path,
    video_clips_dir,
)

SUPABASE_URL = (os.getenv("SUPABASE_URL") or os.getenv("VITE_SUPABASE_URL") or "").rstrip("/")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or ""

USER_MEDIA_BUCKET = "user-media"
DEFAULT_SIGNED_URL_TTL_SECONDS = 60 * 60  # 1 hour — refreshed on demand by UI

_KIND_BY_PREFIX = KIND_BY_PREFIX
_MIRRORABLE_SUFFIXES = MIRRORABLE_SUFFIXES
_HTTP_CLIENTS_BY_LOOP: dict[int, httpx.AsyncClient] = {}
_LOGGER = configure_logging("morpheuswire-media-mirror")


class MediaMirrorUnavailable(RuntimeError):
    """Raised when Supabase Storage is not configured or reachable."""


def is_available() -> bool:
    return bool(SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY)


def _storage_client() -> httpx.AsyncClient:
    """Return a pooled Supabase Storage client scoped to the running event loop."""
    loop_id = id(asyncio.get_running_loop())
    client = _HTTP_CLIENTS_BY_LOOP.get(loop_id)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(
            timeout=httpx.Timeout(60.0, connect=10.0),
            limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
        )
        _HTTP_CLIENTS_BY_LOOP[loop_id] = client
    return client


async def close_storage_clients() -> None:
    """Close shared Storage clients, primarily for tests and graceful shutdown."""
    clients = list(_HTTP_CLIENTS_BY_LOOP.values())
    _HTTP_CLIENTS_BY_LOOP.clear()
    for client in clients:
        if not client.is_closed:
            await client.aclose()


def object_path(owner_user_id: str, project_id: str, kind: str, filename: str) -> str:
    """Compose the bucket object key. The first segment MUST be the owner's
    auth.uid() so the RLS policies in 20260415090000_user_media_bucket.sql
    accept reads/writes."""
    if not owner_user_id or not project_id or not kind or not filename:
        raise ValueError("owner_user_id, project_id, kind, and filename are required")
    safe_filename = Path(filename).name  # strip any directory traversal
    return f"{owner_user_id}/{project_id}/{kind}/{safe_filename}"


def local_media_path(project_dir: Path, kind: str, filename: str) -> Path | None:
    """Return the best local file path for a signed-url request."""
    candidates = relative_media_path_candidates(kind, filename)
    if not candidates:
        return None
    base_dir = project_dir.resolve()
    fallback: Path | None = None
    for relative in candidates:
        target = (base_dir / relative).resolve()
        try:
            target.relative_to(base_dir)
        except ValueError:
            continue
        fallback = fallback or target
        if target.exists() and target.is_file():
            return target
    return fallback


# CONCURRENCY_ROADMAP B1 — kinds whose object key is content-addressed
# (frame_id, run_id, sha-suffixed filename) so the bytes never change in
# place. Safe to mark immutable + serve out of CDN cache for a year.
# Mutable kinds (cover, manifest) keep the 1-hour default so a cover
# regen actually shows up in the next signed URL fetch.
_IMMUTABLE_KIND_PREFIXES = (
    "cast",
    "locations",
    "props",
    "frames",
    "clips",
)
_IMMUTABLE_CACHE_CONTROL = "public, max-age=31536000, immutable"
_DEFAULT_CACHE_CONTROL = "public, max-age=3600"


def _cache_control_for_kind(kind: str) -> str:
    """Pick the cache-control header for an upload by `kind`.

    Kinds whose filenames are content-addressed (frame_id + sequence,
    sha-suffixed composites) get a 1-year immutable header so the
    Supabase Smart CDN keeps the asset at the edge until evicted by
    LRU. Mutable kinds (covers, exports re-renders, misc) get the
    1-hour default so the next round-trip picks up regenerated bytes.
    """
    norm = (kind or "").strip().lower()
    if any(norm.startswith(prefix) for prefix in _IMMUTABLE_KIND_PREFIXES):
        return _IMMUTABLE_CACHE_CONTROL
    return _DEFAULT_CACHE_CONTROL


# Image optimization on upload — strip metadata and re-compress PNGs > 512 KB
# to WebP (quality 90) for significant storage/egress savings. Only affects
# PNG files above the threshold; JPEGs/WebPs pass through unchanged since
# they're already compressed. Pillow is an existing dependency.
_IMAGE_OPTIMIZE_THRESHOLD = 512 * 1024  # 512 KB
_IMAGE_OPTIMIZE_QUALITY = 90
_IMAGE_OPTIMIZE_MAX_DIMENSION = 4096  # don't upscale, just cap


def _maybe_optimize_image(data: bytes, mime: str, local_path: Path) -> tuple[bytes, str]:
    """Optionally compress large PNGs to WebP. Returns (data, mime)."""
    if len(data) < _IMAGE_OPTIMIZE_THRESHOLD:
        return data, mime
    suffix = local_path.suffix.lower()
    if suffix != ".png":
        return data, mime
    try:
        from PIL import Image
        import io
        img = Image.open(io.BytesIO(data))
        w, h = img.size
        if w > _IMAGE_OPTIMIZE_MAX_DIMENSION or h > _IMAGE_OPTIMIZE_MAX_DIMENSION:
            img.thumbnail((_IMAGE_OPTIMIZE_MAX_DIMENSION, _IMAGE_OPTIMIZE_MAX_DIMENSION), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="WEBP", quality=_IMAGE_OPTIMIZE_QUALITY, method=4)
        webp_data = buf.getvalue()
        if len(webp_data) < len(data):
            return webp_data, "image/webp"
        return data, mime
    except Exception:  # noqa: bare-except-ok
        return data, mime


async def upload_media_file(
    owner_user_id: str,
    project_id: str,
    kind: str,
    local_path: Path,
    *,
    filename: str | None = None,
    content_type: str | None = None,
    upsert: bool = True,
    cache_control: str | None = None,
) -> dict[str, Any]:
    """Upload a local file to user-media/{user_id}/{project_id}/{kind}/{filename}.

    Uses the service-role key (RLS is bypassed on the backend). Returns a dict
    with the stored `path`, `size`, and `contentType`. Raises
    MediaMirrorUnavailable if Supabase credentials are missing, or
    httpx.HTTPError for network failures so callers can decide whether to fail
    the pipeline phase or log-and-continue.

    `cache_control` overrides the kind-derived default for callers that
    know better (e.g. a temporary preview overlay). Passing None
    selects the per-kind default via _cache_control_for_kind.
    """
    if not is_available():
        raise MediaMirrorUnavailable("Supabase Storage is not configured.")
    if not local_path.exists() or not local_path.is_file():
        raise FileNotFoundError(f"Local media file missing: {local_path}")

    path = object_path(owner_user_id, project_id, kind, filename or local_path.name)
    mime = content_type or media_content_type(local_path)
    cache_directive = cache_control or _cache_control_for_kind(kind)
    url = f"{SUPABASE_URL}/storage/v1/object/{USER_MEDIA_BUCKET}/{path}"
    headers = {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        "Content-Type": mime,
        # Storage requires explicit upsert=true to overwrite; without it, a
        # repeat render of the same frame would 409 and stall the pipeline.
        "x-upsert": "true" if upsert else "false",
        # Smart CDN reads this on insert and propagates to every
        # downstream signed URL response. Setting it once on upload
        # avoids hitting the per-URL cache override path.
        "Cache-Control": cache_directive,
    }
    data = local_path.read_bytes()
    original_size = len(data)
    data, mime = _maybe_optimize_image(data, mime, local_path)
    headers["Content-Type"] = mime
    response = await _storage_client().post(url, headers=headers, content=data)
    if response.status_code >= 400:
        raise httpx.HTTPStatusError(
            f"Storage upload failed for {path}: HTTP {response.status_code} {response.text[:200]}",
            request=response.request,
            response=response,
        )
    return {
        "path": path,
        "size": len(data),
        "originalSize": original_size,
        "contentType": mime,
        "bucket": USER_MEDIA_BUCKET,
        "cacheControl": cache_directive,
    }


# Supabase Storage's image transformation gateway lives under
# /storage/v1/render/image/sign/{bucket}/{path} and accepts width/height/
# resize/quality/format query strings. We use it for thumbnails so the browser
# pulls a resized JPEG over the CDN instead of the full-res original. Anything
# the gateway doesn't understand as an image (mp4, webm, mov, gif on some
# tiers) just falls through to the regular signed URL path.
_TRANSFORMABLE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
_TRANSFORM_RESIZE_MODES = {"cover", "contain", "fill"}


def _supports_image_transform(object_key: str) -> bool:
    suffix = Path(object_key).suffix.lower()
    return suffix in _TRANSFORMABLE_SUFFIXES


def _build_transform_payload(
    *,
    width: int | None,
    height: int | None,
    resize: str | None,
    quality: int | None,
    output_format: str | None,
) -> dict[str, Any]:
    """Match Supabase's /render/image/sign request schema."""
    transform: dict[str, Any] = {}
    if isinstance(width, int) and width > 0:
        transform["width"] = max(16, min(width, 2048))
    if isinstance(height, int) and height > 0:
        transform["height"] = max(16, min(height, 2048))
    if isinstance(resize, str) and resize.lower() in _TRANSFORM_RESIZE_MODES:
        transform["resize"] = resize.lower()
    if isinstance(quality, int) and 1 <= quality <= 100:
        transform["quality"] = quality
    if isinstance(output_format, str) and output_format.lower() in {"jpeg", "png", "webp"}:
        transform["format"] = output_format.lower()
    return transform


async def create_signed_url(
    object_key: str,
    *,
    ttl_seconds: int = DEFAULT_SIGNED_URL_TTL_SECONDS,
    width: int | None = None,
    height: int | None = None,
    resize: str | None = None,
    quality: int | None = None,
    output_format: str | None = None,
) -> dict[str, Any]:
    """Issue a time-limited CDN URL for a stored object.

    When width/height are provided we sign against Supabase Storage's image
    transformation endpoint so the browser receives a resized image directly
    from the Supabase CDN. The resulting URL can be handed to <img src=...> or
    <video src=...> directly; Supabase Storage honors HTTP range requests for
    video playback.
    """
    if not is_available():
        raise MediaMirrorUnavailable("Supabase Storage is not configured.")

    transform = _build_transform_payload(
        width=width,
        height=height,
        resize=resize,
        quality=quality,
        output_format=output_format,
    )
    use_transform = bool(transform) and _supports_image_transform(object_key)

    if use_transform:
        url = f"{SUPABASE_URL}/storage/v1/render/image/sign/{USER_MEDIA_BUCKET}/{object_key}"
        body: dict[str, Any] = {"expiresIn": int(ttl_seconds), "transform": transform}
    else:
        url = f"{SUPABASE_URL}/storage/v1/object/sign/{USER_MEDIA_BUCKET}/{object_key}"
        body = {"expiresIn": int(ttl_seconds)}

    headers = {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        "Content-Type": "application/json",
    }
    response = await _storage_client().post(url, headers=headers, json=body)

    if use_transform and response.status_code >= 400:
        # Image transforms are an opt-in Supabase feature; if the project
        # hasn't enabled it the endpoint 400s (404 in practice — the whole
        # /render/image/ route is absent, confirmed live 2026-07-01). Fall
        # back to a plain signed URL so the browser still gets *something*
        # renderable instead of a 502 -- but log it, because this fallback
        # silently serves full-resolution originals for every thumbnail/
        # preview request in the app with zero signal that resizing never
        # actually happened. Every timeline frame, entity card, and cover
        # image goes through this path, so a permanently-disabled transform
        # add-on is a standing, invisible bandwidth/load-time cost, not a
        # one-off hiccup.
        log_event(
            _LOGGER,
            logging.WARNING,
            "media_mirror_transform_unavailable_fallback_to_original",
            object_key=object_key,
            transform=transform,
            status_code=response.status_code,
        )
        response = await _storage_client().post(
            f"{SUPABASE_URL}/storage/v1/object/sign/{USER_MEDIA_BUCKET}/{object_key}",
            headers=headers,
            json={"expiresIn": int(ttl_seconds)},
        )

    if response.status_code >= 400:
        raise httpx.HTTPStatusError(
            f"Storage sign failed for {object_key}: HTTP {response.status_code} {response.text[:200]}",
            request=response.request,
            response=response,
        )
    payload = response.json() or {}
    signed = str(payload.get("signedURL") or payload.get("signedUrl") or "").lstrip("/")
    if not signed:
        raise RuntimeError(f"Storage sign response missing signedURL: {payload}")
    # The REST response returns either a full URL or a path fragment under
    # /storage/v1/. Normalize to an absolute URL we can hand to the browser.
    if signed.startswith("http://") or signed.startswith("https://"):
        absolute = signed
    else:
        absolute = f"{SUPABASE_URL}/storage/v1/{signed}" if signed.startswith("object/") else f"{SUPABASE_URL}/{signed}"
    return {
        "signedUrl": absolute,
        "objectKey": object_key,
        "bucket": USER_MEDIA_BUCKET,
        "ttlSeconds": int(ttl_seconds),
        "transform": transform if use_transform else None,
    }


# ---------------------------------------------------------------------------
# Project-tree rehydration: mirror the FULL project directory (not just
# media artifacts) so a cold Railway replica can rebuild a project's local
# filesystem from Supabase Storage. Without this, redeploys that wipe the
# ephemeral /data layer leave Postgres rows with no on-disk backing and
# every /runtime/{id}/* call 404s.
#
# Layout inside the bucket: {user_id}/{project_id}/_fs/{relative_path}
# The _fs/ prefix separates the filesystem mirror from the media mirror
# (covers/, cast/, etc. at the top level) so listing / download / cleanup
# can target one or the other independently.
# ---------------------------------------------------------------------------

_TREE_PREFIX = "_fs"

# Files we skip when mirroring: ephemeral caches, runtime queues, and logs
# that don't need to survive a redeploy. Keep this conservative so the
# pipeline can resume after rehydration without chasing missing state.
_TREE_IGNORE_NAMES = {
    ".cache",
    "dispatch",
    "thumbnails",
    "__pycache__",
}
_TREE_IGNORE_SUFFIXES = {
    ".tmp",
    ".partial",
    ".lock",
}

# Scaffold rehydration: the minimum set of files the web backend needs on
# disk to render a project's workspace view. Everything else (frame PNGs,
# video clips, location grids, etc.) loads lazily via signed URLs from the
# browser or on-demand through mirror_remote_asset_to_cache when a server
# endpoint truly needs the bytes. This keeps the web service's local
# footprint under ~500 KB per project regardless of how many frames were
# generated, which is the enabling condition for retiring the Railway
# volume on web entirely.
_SCAFFOLD_TOP_LEVEL_FILES = frozenset({
    "project_manifest.json",
    "creative_output.md",
    "outline_skeleton.md",
})
_SCAFFOLD_PREFIXES = (
    "source_files/",
    "creative_output/",
    "bible/",
    "scene_packs/",
    "logs/workspace/",
    "logs/pipeline/",
    "graph/",
    "story_atom/",
    "dispatch/manifest_queue/",
)
# Anything under these prefixes is bulk media — skip on scaffold-only
# hydrate even though mirror does upload them. The frontend loads each
# frame/clip via a signed URL direct from Supabase Storage.
_SCAFFOLD_SKIP_PREFIXES = (
    f"{frame_composed_dir()}/",
    f"{video_clips_dir()}/",
    "video/export/",
    f"{cast_variants_dir()}/",
    f"{cast_composites_dir()}/",
    "locations/grids/",
    "locations/variants/",
    f"{location_primary_dir()}/",
    f"{prop_generated_dir()}/",
    "props/composites/",
    "storyboard/",
    "variants/",
    "reference_pack/",
    "reports/",
)


def _is_scaffold_rel_path(rel: str) -> bool:
    """Return True if `rel` is a small, fast-to-download coordination file
    that the web backend actually reads synchronously."""
    if not rel:
        return False
    if rel in _SCAFFOLD_TOP_LEVEL_FILES:
        return True
    for prefix in _SCAFFOLD_SKIP_PREFIXES:
        if rel.startswith(prefix):
            return False
    for prefix in _SCAFFOLD_PREFIXES:
        if rel.startswith(prefix):
            return True
    # Small JSON/MD top-level files (workspace_state.json, etc.) — include.
    if "/" not in rel and rel.endswith((".json", ".md", ".yaml", ".yml", ".txt")):
        return True
    return False


def _iter_project_files(local_dir: Path) -> list[tuple[Path, str]]:
    """Yield (absolute_path, relative_posix_path) for every mirrorable file
    under `local_dir`, respecting the ignore lists above."""
    out: list[tuple[Path, str]] = []
    local_dir = local_dir.resolve()
    if not path_is_dir(local_dir):
        return out

    def visit(directory: Path) -> None:
        # pathlib.rglob normalizes its recursive child paths, which loses the
        # Win32 extended namespace even when the project root was valid.
        # Apply it at each scan boundary instead.
        with os.scandir(path_for_io(directory)) as entries:
            for entry in entries:
                path = directory / entry.name
                if entry.is_dir(follow_symlinks=False):
                    visit(path)
                    continue
                if not entry.is_file(follow_symlinks=False):
                    continue
                rel = path.relative_to(local_dir)
                parts = set(rel.parts[:-1])
                if parts & _TREE_IGNORE_NAMES:
                    continue
                if path.suffix.lower() in _TREE_IGNORE_SUFFIXES:
                    continue
                out.append((path, rel.as_posix()))

    visit(local_dir)
    return out


async def _storage_upload_raw(object_key: str, data: bytes, content_type: str) -> None:
    """Low-level POST to Supabase Storage with x-upsert=true.

    Pulls cache-control from the third path component (the kind segment
    of `{owner}/{project}/{kind}/{filename}`) so this raw uploader
    inherits the same immutable-vs-mutable policy as upload_media_file.
    """
    if not is_available():
        raise MediaMirrorUnavailable("Supabase Storage is not configured.")
    url = f"{SUPABASE_URL}/storage/v1/object/{USER_MEDIA_BUCKET}/{object_key}"
    parts = object_key.split("/")
    kind_segment = parts[2] if len(parts) >= 4 else ""
    cache_directive = _cache_control_for_kind(kind_segment)
    headers = {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        "Content-Type": content_type,
        "x-upsert": "true",
        "Cache-Control": cache_directive,
    }
    response = await _storage_client().post(url, headers=headers, content=data)
    if response.status_code >= 400:
        raise httpx.HTTPStatusError(
            f"Storage upload failed for {object_key}: HTTP {response.status_code} {response.text[:200]}",
            request=response.request,
            response=response,
        )


async def _storage_list_prefix(prefix: str) -> list[dict[str, Any]]:
    """List every object under a bucket prefix. Paginates until exhausted."""
    if not is_available():
        return []
    url = f"{SUPABASE_URL}/storage/v1/object/list/{USER_MEDIA_BUCKET}"
    headers = {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        "Content-Type": "application/json",
    }
    out: list[dict[str, Any]] = []
    offset = 0
    # Supabase Storage list is shallow by default; we pass sortBy + limit and
    # iterate manually until the response is shorter than the limit.
    page_limit = 1000
    client = _storage_client()
    while True:
        resp = await client.post(
            url,
            headers=headers,
            json={
                "prefix": prefix,
                "limit": page_limit,
                "offset": offset,
                "sortBy": {"column": "name", "order": "asc"},
            },
        )
        if resp.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"Storage list failed for {prefix}: HTTP {resp.status_code} {resp.text[:200]}",
                request=resp.request,
                response=resp,
            )
        items = resp.json() or []
        if not isinstance(items, list):
            break
        out.extend(items)
        if len(items) < page_limit:
            break
        offset += page_limit
    return out


async def _storage_download_raw(object_key: str) -> bytes | None:
    if not is_available():
        return None
    url = f"{SUPABASE_URL}/storage/v1/object/{USER_MEDIA_BUCKET}/{object_key}"
    headers = {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
    }
    resp = await _storage_client().get(url, headers=headers)
    if resp.status_code == 404:
        return None
    if resp.status_code >= 400:
        raise httpx.HTTPStatusError(
            f"Storage download failed for {object_key}: HTTP {resp.status_code} {resp.text[:200]}",
            request=resp.request,
            response=resp,
        )
    return resp.content


async def upload_project_tree(
    owner_user_id: str,
    project_id: str,
    local_dir: Path,
) -> dict[str, Any]:
    """Mirror every mirrorable file under local_dir to
    user-media/{user_id}/{project_id}/_fs/{rel_path}.

    Returns { uploaded, skipped, failed, bytes }. Does not raise on single-file
    failures; the caller gets a summary and can decide whether to retry.
    """
    if not is_available():
        raise MediaMirrorUnavailable("Supabase Storage is not configured.")
    if not owner_user_id or not project_id:
        raise ValueError("owner_user_id and project_id are required")
    files = _iter_project_files(local_dir)
    uploaded = 0
    skipped = 0
    failed: list[str] = []
    total_bytes = 0
    # Upload in parallel but capped — Supabase Storage starts 429ing beyond
    # ~20 concurrent uploads on the free tier.
    import asyncio as _asyncio

    semaphore = _asyncio.Semaphore(8)
    prefix = f"{owner_user_id}/{project_id}/{_TREE_PREFIX}"

    async def _upload_one(abs_path: Path, rel_path: str) -> None:
        nonlocal uploaded, skipped, total_bytes
        object_key = f"{prefix}/{rel_path}"
        try:
            data = path_for_io(abs_path).read_bytes()
        except FileNotFoundError:
            skipped += 1
            return
        content_type = media_content_type(abs_path)
        async with semaphore:
            try:
                await _storage_upload_raw(object_key, data, content_type)
                uploaded += 1
                total_bytes += len(data)
            except Exception as exc:  # noqa: bare-except-ok
                failed.append(f"{rel_path}: {type(exc).__name__}: {exc}")

    await _asyncio.gather(*(_upload_one(a, r) for a, r in files))
    return {
        "uploaded": uploaded,
        "skipped": skipped,
        "failed": failed,
        "bytes": total_bytes,
        "bucket": USER_MEDIA_BUCKET,
        "prefix": prefix,
    }


def _object_updated_at_epoch(obj: dict[str, Any]) -> float | None:
    """Extract Supabase Storage object's updated_at as a unix epoch float.

    Supabase Storage lists return ISO-8601 timestamps in `updated_at` and
    `last_accessed_at`; `created_at` is the original write. We prefer
    `updated_at` since that reflects the most recent write.
    """
    from datetime import datetime as _dt, timezone as _tz
    for key in ("updated_at", "created_at", "last_accessed_at"):
        raw = obj.get(key)
        if not raw:
            continue
        try:
            # Supabase emits `YYYY-MM-DDTHH:MM:SS[.fffffff]+TZ` — fromisoformat
            # handles the common shapes; normalise 'Z' to '+00:00' first.
            normalised = str(raw).replace("Z", "+00:00")
            parsed = _dt.fromisoformat(normalised)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=_tz.utc)
            return parsed.timestamp()
        except (ValueError, TypeError):
            continue
    return None


async def download_project_tree(
    owner_user_id: str,
    project_id: str,
    local_dir: Path,
    *,
    scaffold_only: bool = False,
    skip_if_local_newer: bool = False,
) -> dict[str, Any]:
    """Rebuild local_dir from user-media/{user_id}/{project_id}/_fs/.

    Files are written atomically (download to .part then rename) so an
    interrupted rehydrate doesn't leave truncated manifest.json behind.
    Returns { downloaded, missing, failed, bytes, skipped_media, skipped_stale }.

    When `scaffold_only=True` (the default on project-open in
    web_gateway.bridge_select_project), only small coordination files
    (project_manifest, onboarding_config, graph snapshots, workspace
    state JSONs) are downloaded. Frame PNGs, video clips, and every
    other bulk-media asset are skipped — the UI loads those via signed
    URLs direct from Supabase Storage, so there is no reason to cache
    them on the web pod. This is what lets the Railway `/data` volume
    stay empty and eventually get detached.

    When `skip_if_local_newer=True`, each target file's local mtime is
    compared against the Supabase object's `updated_at` before download.
    If the local file exists and is newer or equal, the download is
    skipped — this is the safe default for project-open rehydrate while
    a pipeline may be actively writing to the project (e.g. Phase 2
    enriching `narrative_graph.json`); without the guard, an in-flight
    rehydrate races with the writer and the slightly-older cloud copy
    clobbers fresh local writes, causing the graph to appear to thrash.
    """
    if not is_available():
        raise MediaMirrorUnavailable("Supabase Storage is not configured.")
    if not owner_user_id or not project_id:
        raise ValueError("owner_user_id and project_id are required")

    prefix = f"{owner_user_id}/{project_id}/{_TREE_PREFIX}"
    objects = await _storage_list_prefix(prefix + "/")
    if not objects:
        # Fall back to recursive listing via a probing manifest — Storage's
        # list endpoint is shallow (only direct children). Walk down.
        objects = await _storage_walk(prefix)

    local_dir.mkdir(parents=True, exist_ok=True)
    downloaded = 0
    missing = 0
    failed: list[str] = []
    total_bytes = 0
    skipped_media = 0
    skipped_stale = 0

    import asyncio as _asyncio
    semaphore = _asyncio.Semaphore(8)

    # Build lookup of each object's remote updated_at for the stale-skip check
    # below. Tolerates objects without a parseable timestamp — those always
    # download (safer than silently skipping).
    remote_mtimes: dict[str, float | None] = {}
    for obj in objects:
        if not isinstance(obj, dict):
            continue
        name = obj.get("name") or ""
        if not name:
            continue
        key = name if name.startswith(prefix + "/") else f"{prefix}/{name}"
        remote_mtimes[key] = _object_updated_at_epoch(obj)

    async def _download_one(object_key: str) -> None:
        nonlocal downloaded, missing, total_bytes, skipped_media, skipped_stale
        if not object_key.startswith(prefix + "/"):
            return
        rel = object_key[len(prefix) + 1 :]
        if not rel or rel.endswith("/"):
            return
        if scaffold_only and not _is_scaffold_rel_path(rel):
            # Media files load via signed URLs direct from the browser; no
            # reason to cache them on the web pod.
            skipped_media += 1
            return
        target = (local_dir / rel).resolve()
        if not str(target).startswith(str(local_dir.resolve())):
            failed.append(f"{rel}: escapes project dir")
            return
        if skip_if_local_newer and target.exists():
            remote_ts = remote_mtimes.get(object_key)
            if remote_ts is not None:
                try:
                    local_ts = target.stat().st_mtime
                except OSError:
                    local_ts = None
                if local_ts is not None and local_ts >= remote_ts:
                    # Local file is at or ahead of the cloud copy — a concurrent
                    # pipeline writer already produced fresher state; don't
                    # clobber it with a slightly-older Storage object.
                    skipped_stale += 1
                    return
        async with semaphore:
            try:
                data = await _storage_download_raw(object_key)
            except Exception as exc:  # noqa: bare-except-ok
                failed.append(f"{rel}: {type(exc).__name__}: {exc}")
                return
            if data is None:
                missing += 1
                return
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(target.suffix + ".part")
            try:
                tmp.write_bytes(data)
                os.replace(tmp, target)
                downloaded += 1
                total_bytes += len(data)
            except Exception as exc:  # noqa: bare-except-ok
                failed.append(f"{rel}: write failed {type(exc).__name__}: {exc}")

    keys = [obj.get("name") or "" for obj in objects if isinstance(obj, dict)]
    keys = [k if k.startswith(prefix + "/") else f"{prefix}/{k}" for k in keys if k]
    await _asyncio.gather(*(_download_one(k) for k in keys))
    return {
        "downloaded": downloaded,
        "missing": missing,
        "skipped_media": skipped_media,
        "skipped_stale": skipped_stale,
        "failed": failed,
        "bytes": total_bytes,
        "bucket": USER_MEDIA_BUCKET,
        "prefix": prefix,
    }


async def _storage_walk(prefix: str) -> list[dict[str, Any]]:
    """Recursive listing — Supabase Storage `list` is shallow, so we walk
    folders ourselves. Returns a flat list of object-name entries."""
    out: list[dict[str, Any]] = []
    stack = [prefix]
    while stack:
        cur = stack.pop()
        page = await _storage_list_prefix(cur + "/") if not cur.endswith("/") else await _storage_list_prefix(cur)
        for item in page:
            if not isinstance(item, dict):
                continue
            name = item.get("name") or ""
            if not name:
                continue
            full = f"{cur.rstrip('/')}/{name}"
            # Folders come back with id == None; files have a metadata dict
            if item.get("id") is None:
                stack.append(full)
            else:
                out.append({"name": full, "metadata": item.get("metadata")})
    return out


async def ensure_bucket_exists() -> None:
    """Idempotently create the bucket. Called on startup so we never fail on a
    cold Supabase project that hasn't run the SQL migration yet."""
    if not is_available():
        return
    url = f"{SUPABASE_URL}/storage/v1/bucket"
    headers = {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        "Content-Type": "application/json",
    }
    response = await _storage_client().post(
        url,
        headers=headers,
        json={"id": USER_MEDIA_BUCKET, "name": USER_MEDIA_BUCKET, "public": False},
    )
    # Supabase normally returns HTTP 409 for an existing bucket, but some
    # Storage releases wrap that conflict in an HTTP 400 response whose JSON
    # body still carries statusCode=409/code=BucketAlreadyExists. Both are the
    # same idempotent success condition.
    duplicate_bucket = response.status_code == 409
    if response.status_code >= 400 and not duplicate_bucket:
        try:
            problem = response.json()
        except (TypeError, ValueError):
            problem = {}
        duplicate_bucket = (
            str(problem.get("statusCode") or "") == "409"
            or str(problem.get("code") or "") == "BucketAlreadyExists"
        )
    if response.status_code >= 400 and not duplicate_bucket:
        raise httpx.HTTPStatusError(
            f"Storage ensure-bucket failed: HTTP {response.status_code} {response.text[:200]}",
            request=response.request,
            response=response,
        )
