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

import mimetypes
import os
from pathlib import Path
from typing import Any

import httpx

SUPABASE_URL = (os.getenv("SUPABASE_URL") or os.getenv("VITE_SUPABASE_URL") or "").rstrip("/")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or ""

USER_MEDIA_BUCKET = "user-media"
DEFAULT_SIGNED_URL_TTL_SECONDS = 60 * 60  # 1 hour — refreshed on demand by UI

# Maps the on-disk subdirectory (first relevant path component) to a stable
# "kind" label inside the bucket. Prefixes are narrowed to the *canonical*
# output directories (mirroring `canonical_relative_media_path` below), so
# sibling folders like `cast/grids/` or `locations/references/` don't slip
# in and collide on basename with the real composites. Archive subtrees
# under these canonical dirs are additionally filtered out in the walker.
_KIND_BY_PREFIX: tuple[tuple[str, str], ...] = (
    ("reports/project_cover", "covers"),
    ("cast/composites/", "cast"),
    ("locations/primary/", "locations"),
    ("props/generated/", "props"),
    ("frames/composed/", "frames"),
    ("video/clips/", "clips"),
    ("video/export/", "exports"),
)

# Which suffixes are worth mirroring — everything else (JSON, markdown,
# YAML) stays local because the browser never fetches it as media.
_MIRRORABLE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mov"}

_CANONICAL_REL_PATH_BY_KIND: dict[str, str] = {
    "covers": "reports/project_cover.png",
}


class MediaMirrorUnavailable(RuntimeError):
    """Raised when Supabase Storage is not configured or reachable."""


def is_available() -> bool:
    return bool(SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY)


def storage_kind_for_relative_path(relative_path: str) -> str | None:
    """Return the bucket "kind" for an on-disk relative path, or None if the
    file is not a media artifact worth mirroring."""
    normalized = relative_path.replace("\\", "/").lstrip("/")
    suffix = Path(normalized).suffix.lower()
    if suffix not in _MIRRORABLE_SUFFIXES:
        return None
    for prefix, kind in _KIND_BY_PREFIX:
        if normalized.startswith(prefix):
            return kind
    return None


def object_path(owner_user_id: str, project_id: str, kind: str, filename: str) -> str:
    """Compose the bucket object key. The first segment MUST be the owner's
    auth.uid() so the RLS policies in 20260415090000_user_media_bucket.sql
    accept reads/writes."""
    if not owner_user_id or not project_id or not kind or not filename:
        raise ValueError("owner_user_id, project_id, kind, and filename are required")
    safe_filename = Path(filename).name  # strip any directory traversal
    return f"{owner_user_id}/{project_id}/{kind}/{safe_filename}"


def canonical_relative_media_path(kind: str, filename: str) -> str | None:
    """Resolve a signed-url media request to its canonical on-disk relative path.

    The browser signs by logical kind + basename, while the project tree stores
    assets under deeper canonical directories such as `cast/composites/` and
    `locations/primary/`. This mapping lets the gateway backfill a missing
    Storage object from the local project copy on demand.
    """
    kind_norm = str(kind or "").strip().lower()
    safe_filename = Path(filename).name
    if not safe_filename:
        return None
    if kind_norm in _CANONICAL_REL_PATH_BY_KIND:
        return _CANONICAL_REL_PATH_BY_KIND[kind_norm]
    if kind_norm == "cast":
        return f"cast/composites/{safe_filename}"
    if kind_norm == "locations":
        return f"locations/primary/{safe_filename}"
    if kind_norm == "props":
        return f"props/generated/{safe_filename}"
    if kind_norm == "frames":
        return f"frames/composed/{safe_filename}"
    if kind_norm == "clips":
        return f"video/clips/{safe_filename}"
    if kind_norm == "exports":
        return f"video/export/{safe_filename}"
    return None


def local_media_path(project_dir: Path, kind: str, filename: str) -> Path | None:
    """Return the canonical local file path for a signed-url request."""
    relative = canonical_relative_media_path(kind, filename)
    if not relative:
        return None
    base_dir = project_dir.resolve()
    target = (base_dir / relative).resolve()
    try:
        target.relative_to(base_dir)
    except ValueError:
        return None
    return target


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
    mime = (
        content_type
        or mimetypes.guess_type(str(local_path))[0]
        or "application/octet-stream"
    )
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
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(url, headers=headers, content=data)
    if response.status_code >= 400:
        raise httpx.HTTPStatusError(
            f"Storage upload failed for {path}: HTTP {response.status_code} {response.text[:200]}",
            request=response.request,
            response=response,
        )
    return {
        "path": path,
        "size": len(data),
        "contentType": mime,
        "bucket": USER_MEDIA_BUCKET,
        "cacheControl": cache_directive,
    }


async def mirror_project_media(
    owner_user_id: str,
    project_id: str,
    project_dir: Path,
) -> dict[str, Any]:
    """Walk project_dir and push every mirrorable media artifact to
    user-media/{owner_user_id}/{project_id}/{kind}/{filename}.

    Uploads in parallel (bounded by a semaphore) and returns a summary so
    callers can log/metric the outcome without raising on single-file
    failures. Safe to call repeatedly — `upload_media_file` does an upsert.

    This is the companion to `upload_media_file`: whereas that function
    mirrors one file at a time (the gateway's on-demand backfill path),
    this one sweeps the entire project tree for the worker's post-phase
    sync so the browser's signed-url requests resolve without needing
    the worker's local disk to still hold the files.
    """
    if not is_available():
        raise MediaMirrorUnavailable("Supabase Storage is not configured.")
    if not owner_user_id or not project_id:
        raise ValueError("owner_user_id and project_id are required")
    if not project_dir.exists() or not project_dir.is_dir():
        return {
            "uploaded": 0,
            "skipped": 0,
            "failed": [],
            "bytes": 0,
            "bucket": USER_MEDIA_BUCKET,
        }

    import asyncio as _asyncio

    uploaded = 0
    skipped = 0
    failed: list[str] = []
    total_bytes = 0
    semaphore = _asyncio.Semaphore(8)

    async def _upload_one(abs_path: Path, kind: str) -> None:
        nonlocal uploaded, skipped, total_bytes
        async with semaphore:
            try:
                result = await upload_media_file(
                    owner_user_id,
                    project_id,
                    kind,
                    abs_path,
                    filename=abs_path.name,
                )
                uploaded += 1
                total_bytes += int(result.get("size") or 0)
            except FileNotFoundError:
                skipped += 1
            except Exception as exc:  # pragma: no cover - network best-effort
                try:
                    rel = abs_path.relative_to(project_dir).as_posix()
                except ValueError:
                    rel = abs_path.name
                failed.append(f"{rel}: {type(exc).__name__}: {exc}")

    tasks: list[Any] = []
    for path in sorted(project_dir.rglob("*")):
        if not path.is_file():
            continue
        try:
            rel = path.relative_to(project_dir).as_posix()
        except ValueError:
            continue
        # Skip archive subtrees (e.g. `cast/composites/archive/v1_.../cast_001_ref.png`
        # from `sw_archive_cast`) — they share basenames with live composites
        # and the bucket key is basename-only, so mirroring them races with
        # the current version and can overwrite it with a stale copy.
        if "/archive/" in f"/{rel}":
            continue
        kind = storage_kind_for_relative_path(rel)
        if kind is None:
            continue
        tasks.append(_upload_one(path, kind))

    if tasks:
        await _asyncio.gather(*tasks)

    return {
        "uploaded": uploaded,
        "skipped": skipped,
        "failed": failed,
        "bytes": total_bytes,
        "bucket": USER_MEDIA_BUCKET,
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
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(url, headers=headers, json=body)

    if use_transform and response.status_code >= 400:
        # Image transforms are an opt-in Supabase feature; if the project
        # hasn't enabled it the endpoint 400s. Fall back to a plain signed URL
        # so the browser still gets *something* renderable instead of a 502.
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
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
    "logs/workspace/",
    "logs/pipeline/",
    "graph/",
    "dispatch/manifest_queue/",
)
# Anything under these prefixes is bulk media — skip on scaffold-only
# hydrate even though mirror does upload them. The frontend loads each
# frame/clip via a signed URL direct from Supabase Storage.
_SCAFFOLD_SKIP_PREFIXES = (
    "frames/composed/",
    "video/clips/",
    "video/export/",
    "cast/composites/",
    "locations/grids/",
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
    if not local_dir.exists() or not local_dir.is_dir():
        return out
    for path in local_dir.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(local_dir)
        parts = set(rel.parts[:-1])
        if parts & _TREE_IGNORE_NAMES:
            continue
        if path.suffix.lower() in _TREE_IGNORE_SUFFIXES:
            continue
        out.append((path, rel.as_posix()))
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
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(url, headers=headers, content=data)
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
    async with httpx.AsyncClient(timeout=30.0) as client:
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
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.get(url, headers=headers)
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
            data = abs_path.read_bytes()
        except FileNotFoundError:
            skipped += 1
            return
        content_type = mimetypes.guess_type(str(abs_path))[0] or "application/octet-stream"
        async with semaphore:
            try:
                await _storage_upload_raw(object_key, data, content_type)
                uploaded += 1
                total_bytes += len(data)
            except Exception as exc:  # pragma: no cover - network best-effort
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


async def download_project_tree(
    owner_user_id: str,
    project_id: str,
    local_dir: Path,
    *,
    scaffold_only: bool = False,
) -> dict[str, Any]:
    """Rebuild local_dir from user-media/{user_id}/{project_id}/_fs/.

    Files are written atomically (download to .part then rename) so an
    interrupted rehydrate doesn't leave truncated manifest.json behind.
    Returns { downloaded, missing, failed, bytes, skipped_media }.

    When `scaffold_only=True` (the default on project-open in
    web_gateway.bridge_select_project), only small coordination files
    (project_manifest, onboarding_config, graph snapshots, workspace
    state JSONs) are downloaded. Frame PNGs, video clips, and every
    other bulk-media asset are skipped — the UI loads those via signed
    URLs direct from Supabase Storage, so there is no reason to cache
    them on the web pod. This is what lets the Railway `/data` volume
    stay empty and eventually get detached.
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

    import asyncio as _asyncio
    semaphore = _asyncio.Semaphore(8)

    async def _download_one(object_key: str) -> None:
        nonlocal downloaded, missing, total_bytes, skipped_media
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
        async with semaphore:
            try:
                data = await _storage_download_raw(object_key)
            except Exception as exc:  # pragma: no cover - network best-effort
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
            except Exception as exc:  # pragma: no cover - defensive
                failed.append(f"{rel}: write failed {type(exc).__name__}: {exc}")

    keys = [obj.get("name") or "" for obj in objects if isinstance(obj, dict)]
    keys = [k if k.startswith(prefix + "/") else f"{prefix}/{k}" for k in keys if k]
    await _asyncio.gather(*(_download_one(k) for k in keys))
    return {
        "downloaded": downloaded,
        "missing": missing,
        "skipped_media": skipped_media,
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
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            url,
            headers=headers,
            json={"id": USER_MEDIA_BUCKET, "name": USER_MEDIA_BUCKET, "public": False},
        )
    # 200/201 = created, 409 = already exists, both fine. 4xx/5xx surface.
    if response.status_code >= 400 and response.status_code != 409:
        raise httpx.HTTPStatusError(
            f"Storage ensure-bucket failed: HTTP {response.status_code} {response.text[:200]}",
            request=response.request,
            response=response,
        )
