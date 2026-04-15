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
# "kind" label inside the bucket. Keeping the set tight so we don't accidentally
# upload prompts, logs, or other non-media files.
_KIND_BY_PREFIX: tuple[tuple[str, str], ...] = (
    ("reports/project_cover", "covers"),
    ("cast/", "cast"),
    ("locations/", "locations"),
    ("props/", "props"),
    ("frames/composed/", "frames"),
    ("video/clips/", "clips"),
    ("video/export/", "exports"),
)

# Which suffixes are worth mirroring — everything else (JSON, markdown,
# YAML) stays local because the browser never fetches it as media.
_MIRRORABLE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mov"}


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


async def upload_media_file(
    owner_user_id: str,
    project_id: str,
    kind: str,
    local_path: Path,
    *,
    filename: str | None = None,
    content_type: str | None = None,
    upsert: bool = True,
) -> dict[str, Any]:
    """Upload a local file to user-media/{user_id}/{project_id}/{kind}/{filename}.

    Uses the service-role key (RLS is bypassed on the backend). Returns a dict
    with the stored `path`, `size`, and `contentType`. Raises
    MediaMirrorUnavailable if Supabase credentials are missing, or
    httpx.HTTPError for network failures so callers can decide whether to fail
    the pipeline phase or log-and-continue.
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
    url = f"{SUPABASE_URL}/storage/v1/object/{USER_MEDIA_BUCKET}/{path}"
    headers = {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        "Content-Type": mime,
        # Storage requires explicit upsert=true to overwrite; without it, a
        # repeat render of the same frame would 409 and stall the pipeline.
        "x-upsert": "true" if upsert else "false",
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
    }


async def create_signed_url(
    object_key: str,
    *,
    ttl_seconds: int = DEFAULT_SIGNED_URL_TTL_SECONDS,
) -> dict[str, Any]:
    """Issue a time-limited CDN URL for a stored object.

    The resulting URL can be handed to <img src=...> or <video src=...>
    directly; Supabase Storage honors HTTP range requests for video playback.
    """
    if not is_available():
        raise MediaMirrorUnavailable("Supabase Storage is not configured.")
    url = f"{SUPABASE_URL}/storage/v1/object/sign/{USER_MEDIA_BUCKET}/{object_key}"
    headers = {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            url,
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
    }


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
