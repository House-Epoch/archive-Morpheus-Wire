"""Admin Console project directory admin routes."""

from __future__ import annotations

from typing import Any

from fastapi import File, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse

from core.ulid import new_ulid
from web.admin_console.api import router
from web.admin_console.auth import _require_admin_viewer
from web.admin_console.postgrest import _ensure_team_member, _pgrest_service_get, _pgrest_write
from web.admin_console.state import _INTERNAL_GRANT_ROLES, logger
from web.demo_manifest_service import upload_cover_override_storage


FEATURED_DEMO_SELECT = (
    "singleton_key,source_type,project_id,project_ulid,owner_user_id,owner_email,"
    "project_path,title,summary,set_by_user_id,set_by_email,metadata,created_at,updated_at"
)
PLATFORM_PROJECT_SELECT = (
    "id,ulid,name,description,owner_user_id,owner_email,status,progress,current_gate,"
    "cover_image_url,storage_prefix,manifest_summary,created_at,updated_at"
)


async def _owner_role(owner_email: str | None) -> str | None:
    from web.gateway_app import SUPER_ADMIN_EMAILS, fetch_access_grants, normalize_email

    normalized = normalize_email(owner_email)
    if not normalized:
        return None
    if normalized in SUPER_ADMIN_EMAILS:
        return "super_admin"
    try:
        grants = await fetch_access_grants(normalized)
    except Exception as exc:  # noqa: bare-except-ok
        logger.warning("project_owner_role_lookup_failed email=%s error=%s", normalized, exc)
        return None
    return str(grants[0].get("role") or "") if grants else None


def _is_staff_role(role: str | None) -> bool:
    return bool(role and role in _INTERNAL_GRANT_ROLES)


async def _annotate_staff_project_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    role_cache: dict[str, str | None] = {}
    annotated: list[dict[str, Any]] = []
    for row in rows:
        email = str(row.get("owner_email") or "").strip().lower()
        if email and email not in role_cache:
            role_cache[email] = await _owner_role(email)
        owner_role = role_cache.get(email)
        annotated.append({
            **row,
            "owner_role": owner_role,
            "staff_made": _is_staff_role(owner_role),
        })
    return annotated


def _project_summary(row: dict[str, Any]) -> str:
    manifest_summary = row.get("manifest_summary") if isinstance(row.get("manifest_summary"), dict) else {}
    return str(
        row.get("description")
        or manifest_summary.get("coverSummary")
        or manifest_summary.get("description")
        or ""
    )


def _viewer_uuid(viewer: dict[str, Any]) -> str | None:
    raw = str(viewer.get("user_id") or "").strip()
    return raw or None


def _clean_config_id_list(value: Any, *, limit: int = 48) -> list[str]:
    if not isinstance(value, list):
        return []
    ids: list[str] = []
    seen: set[str] = set()
    for item in value:
        item_id = str(item or "").strip()
        if not item_id or item_id in seen:
            continue
        seen.add(item_id)
        ids.append(item_id)
        if len(ids) >= limit:
            break
    return ids


_COVER_OVERRIDE_FILENAME_RE = __import__("re").compile(r"^[A-Za-z0-9._-]+$")


def _clean_cover_override(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if "/" in text or "\\" in text or text.startswith(".."):
        return None
    if not _COVER_OVERRIDE_FILENAME_RE.match(text):
        return None
    return text


def _normalize_walkthrough_config(value: Any) -> dict[str, Any]:
    config = value if isinstance(value, dict) else {}
    return {
        "timelineFrameIds": _clean_config_id_list(config.get("timelineFrameIds")),
        "clipFrameIds": _clean_config_id_list(config.get("clipFrameIds")),
        "referenceCastIds": _clean_config_id_list(config.get("referenceCastIds")),
        "referenceLocationIds": _clean_config_id_list(config.get("referenceLocationIds")),
        "referencePropIds": _clean_config_id_list(config.get("referencePropIds")),
        "coverImageOverride": _clean_cover_override(config.get("coverImageOverride")),
    }


async def _ensure_platform_project_identity(project: dict[str, Any]) -> dict[str, Any]:
    project_id = str(project.get("id") or "").strip()
    owner_user_id = str(project.get("owner_user_id") or "").strip()
    patch: dict[str, Any] = {}
    if not str(project.get("ulid") or "").strip():
        patch["ulid"] = new_ulid()
    if not str(project.get("storage_prefix") or "").strip() and project_id and owner_user_id:
        patch["storage_prefix"] = f"{owner_user_id}/{project_id}"
    if not patch or not project_id:
        return project

    rows = await _pgrest_write(
        "PATCH",
        "user_projects",
        body=patch,
        params={"id": f"eq.{project_id}"},
    )
    if isinstance(rows, list) and rows:
        return rows[0]
    return {**project, **patch}


@router.get("/{team_id}/admin/projects")
async def list_admin_projects(
    team_id: str,
    request: Request,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """List projects visible to team members for admin curation."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    rows = await _pgrest_service_get(
        "projects",
        params={
            "select": "id,slug,title,tagline,summary,cover_path,owner_email,project_kind,demo_token,featured_rank,status,created_at,updated_at",
            "order": "featured_rank.asc,created_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        },
    )
    return JSONResponse({"projects": rows, "limit": limit, "offset": offset})


@router.get("/{team_id}/admin/all-projects")
async def list_all_platform_projects(
    team_id: str,
    request: Request,
    limit: int = Query(500, ge=1, le=2000),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """Every pipeline project on the platform."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    rows = await _pgrest_service_get(
        "user_projects",
        params={
            "select": PLATFORM_PROJECT_SELECT,
            "order": "updated_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        },
    )
    rows = await _annotate_staff_project_rows(rows)
    return JSONResponse({"projects": rows, "limit": limit, "offset": offset})


@router.get("/{team_id}/admin/demo-project")
async def get_demo_project_setting(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """Return the singleton project selected for the public landing demo."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    rows = await _pgrest_service_get(
        "featured_demo_project",
        params={
            "select": FEATURED_DEMO_SELECT,
            "singleton_key": "eq.featured",
            "limit": "1",
        },
    )
    return JSONResponse({"demo_project": rows[0] if rows else None})


@router.get("/{team_id}/admin/demo-project/media")
async def get_demo_project_media_pool(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """Return the unfiltered media pool of the selected demo project.

    The Walkthrough Media tab uses this so admins can pick from every frame,
    clip, cast member, location, and prop the project contains — instead of
    only what the current walkthrough_config would render publicly.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    from web.featured_demo_service import build_admin_demo_media_pool
    from web.gateway_app import _gateway_public_dependencies

    pool = await build_admin_demo_media_pool(deps=_gateway_public_dependencies())
    return JSONResponse(pool)


@router.post("/{team_id}/admin/demo-project/platform")
async def set_platform_demo_project(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """Point the public demo at a staff-owned platform project."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}

    project_id = str((body or {}).get("project_id") or "").strip()
    if not project_id:
        raise HTTPException(status_code=400, detail="project_id_required")

    rows = await _pgrest_service_get(
        "user_projects",
        params={
            "select": PLATFORM_PROJECT_SELECT,
            "id": f"eq.{project_id}",
            "limit": "1",
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="project_not_found")

    project = rows[0]
    owner_role = await _owner_role(str(project.get("owner_email") or ""))
    if not _is_staff_role(owner_role):
        raise HTTPException(status_code=403, detail="staff_project_required")
    project = await _ensure_platform_project_identity(project)

    owner_user_id = str(project.get("owner_user_id") or "")
    project_path = str(project.get("storage_prefix") or "").strip() or f"{owner_user_id}/{project_id}"
    payload = {
        "singleton_key": "featured",
        "source_type": "platform_project",
        "project_id": project_id,
        "project_ulid": project.get("ulid"),
        "owner_user_id": owner_user_id or None,
        "owner_email": project.get("owner_email"),
        "project_path": project_path,
        "title": project.get("name") or project_id,
        "summary": _project_summary(project),
        "set_by_user_id": _viewer_uuid(viewer),
        "set_by_email": viewer.get("email"),
        "metadata": {
            "source": "admin_console_platform_button",
            "owner_role": owner_role,
            "status": project.get("status"),
            "cover_image_url": project.get("cover_image_url"),
        },
    }
    result = await _pgrest_write(
        "POST",
        "featured_demo_project",
        body=payload,
        params={"on_conflict": "singleton_key"},
        prefer="resolution=merge-duplicates,return=representation",
    )
    setting = result[0] if isinstance(result, list) and result else payload
    return JSONResponse({"demo_project": setting})


@router.post("/{team_id}/admin/demo-project/cover-upload")
async def upload_demo_project_cover_override(
    team_id: str,
    request: Request,
    file: UploadFile = File(...),
) -> JSONResponse:
    """Accept an admin-uploaded cover image and stash it under demo_overrides/.

    Returns the sanitized filename and the public serving URL. The caller
    follows up with a PATCH to /walkthrough to set walkthrough_config
    .coverImageOverride to this filename. The underlying project is never
    touched. Production uploads are also persisted to the project-assets
    storage bucket so the override survives redeploys and multi-instance
    gateways.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    if file.content_type and not file.content_type.startswith("image/"):
        raise HTTPException(
            status_code=400, detail=f"cover_must_be_image (got {file.content_type})"
        )
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty_cover_upload")
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="cover_upload_too_large_max_8mb")

    # Derive a safe extension from the upload (default .png if unknown).
    original_name = (file.filename or "").lower()
    suffix = ""
    for candidate in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
        if original_name.endswith(candidate):
            suffix = candidate
            break
    if not suffix and file.content_type:
        ct = file.content_type.lower()
        if ct.endswith("/png"):
            suffix = ".png"
        elif ct.endswith("/jpeg") or ct.endswith("/jpg"):
            suffix = ".jpg"
        elif ct.endswith("/webp"):
            suffix = ".webp"
        elif ct.endswith("/gif"):
            suffix = ".gif"
    if not suffix:
        suffix = ".png"

    filename = f"cover_{new_ulid().lower()}{suffix}"
    try:
        storage = await upload_cover_override_storage(
            filename,
            data,
            content_type=file.content_type,
        )
    except Exception as exc:
        logger.warning(
            "demo_cover_override_storage_upload_failed team=%s by=%s filename=%s error=%s",
            team_id,
            viewer.get("email"),
            filename,
            str(exc)[:300],
        )
        raise HTTPException(status_code=503, detail="cover_storage_upload_failed") from exc

    from core.project_paths import demo_overrides_dir

    local_persisted = True
    try:
        overrides_dir = demo_overrides_dir()
        overrides_dir.mkdir(parents=True, exist_ok=True)
        target = overrides_dir / filename
        target.write_bytes(data)
    except Exception as exc:  # noqa: bare-except-ok
        local_persisted = False
        logger.warning(
            "demo_cover_override_local_write_failed team=%s by=%s filename=%s error=%s",
            team_id,
            viewer.get("email"),
            filename,
            str(exc)[:300],
        )
    if storage is None and not local_persisted:
        raise HTTPException(status_code=500, detail="cover_upload_persistence_failed")

    public_url = f"/api/demo/featured/override/cover/{filename}"
    logger.info(
        "demo_cover_override_uploaded team=%s by=%s bytes=%d filename=%s storage_persisted=%s local_persisted=%s",
        team_id,
        viewer.get("email"),
        len(data),
        filename,
        bool(storage),
        local_persisted,
    )
    return JSONResponse({
        "filename": filename,
        "url": public_url,
        "bytes": len(data),
        "storage_persisted": bool(storage),
        "storage_bucket": (storage or {}).get("storage_bucket"),
        "storage_object_path": (storage or {}).get("storage_object_path"),
        "local_persisted": local_persisted,
    })


@router.patch("/{team_id}/admin/demo-project/walkthrough")
async def update_demo_project_walkthrough_config(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """Persist landing walkthrough media choices on the selected demo project."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}

    rows = await _pgrest_service_get(
        "featured_demo_project",
        params={
            "select": FEATURED_DEMO_SELECT,
            "singleton_key": "eq.featured",
            "limit": "1",
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="demo_project_not_configured")

    current = rows[0]
    metadata = current.get("metadata") if isinstance(current.get("metadata"), dict) else {}
    metadata = dict(metadata)
    metadata["walkthrough_config"] = _normalize_walkthrough_config(
        (body or {}).get("walkthrough_config") or body
    )
    payload = {
        "metadata": metadata,
        "set_by_user_id": _viewer_uuid(viewer),
        "set_by_email": viewer.get("email"),
    }
    result = await _pgrest_write(
        "PATCH",
        "featured_demo_project",
        body=payload,
        params={"singleton_key": "eq.featured"},
    )
    setting = result[0] if isinstance(result, list) and result else {**current, **payload}
    return JSONResponse({"demo_project": setting})


@router.post("/{team_id}/admin/demo-project/external")
async def set_external_demo_project(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """Point the public demo at an externally-added staff project path."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}

    project_path = str(
        (body or {}).get("project_path")
        or (body or {}).get("database_project_path")
        or (body or {}).get("url")
        or ""
    ).strip()
    if not project_path:
        raise HTTPException(status_code=400, detail="project_path_required")

    title = str((body or {}).get("title") or "").strip() or "External staff demo project"
    payload = {
        "singleton_key": "featured",
        "source_type": "external_project",
        "project_id": str((body or {}).get("project_id") or "").strip() or None,
        "project_ulid": str((body or {}).get("project_ulid") or "").strip() or None,
        "owner_user_id": None,
        "owner_email": str((body or {}).get("owner_email") or "").strip() or None,
        "project_path": project_path,
        "title": title,
        "summary": str((body or {}).get("summary") or "").strip(),
        "set_by_user_id": _viewer_uuid(viewer),
        "set_by_email": viewer.get("email"),
        "metadata": {
            "source": "admin_console_external_pointer",
            "manual": True,
        },
    }
    result = await _pgrest_write(
        "POST",
        "featured_demo_project",
        body=payload,
        params={"on_conflict": "singleton_key"},
        prefer="resolution=merge-duplicates,return=representation",
    )
    setting = result[0] if isinstance(result, list) and result else payload
    return JSONResponse({"demo_project": setting})


@router.delete("/{team_id}/admin/demo-project")
async def clear_demo_project_setting(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """Clear the singleton public demo pointer."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    result = await _pgrest_write(
        "DELETE",
        "featured_demo_project",
        params={"singleton_key": "eq.featured"},
        prefer="return=representation",
    )
    return JSONResponse({"demo_project": None, "cleared": bool(result)})


@router.patch("/{team_id}/admin/projects/{project_id}")
async def update_admin_project(
    team_id: str,
    project_id: str,
    request: Request,
) -> JSONResponse:
    """Update project metadata."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}

    allowed_fields = {"title", "tagline", "summary", "featured_rank", "status", "project_kind"}
    patch: dict[str, Any] = {}
    for field in allowed_fields:
        if field in (body or {}):
            patch[field] = body[field]

    if not patch:
        raise HTTPException(status_code=400, detail="no_fields_to_update")

    rows = await _pgrest_write(
        "PATCH",
        "projects",
        body=patch,
        params={"id": f"eq.{project_id}"},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="project_not_found")
    result = rows[0] if isinstance(rows, list) else rows
    return JSONResponse({"project": result})
