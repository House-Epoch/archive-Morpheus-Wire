from __future__ import annotations

import asyncio
import logging
import os
import shutil
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel


class BridgeCreateProjectRequest(BaseModel):
    name: str
    description: str = ""
    creativityLevel: str = "balanced"
    frameBudget: str | int = "auto"
    mediaStyle: str = "live_clear"
    seedFile: str | None = None


@dataclass(frozen=True)
class GatewayBridgeProjectDependencies:
    require_authenticated_user: Callable[[Request], Awaitable[dict[str, Any]]]
    resolve_authorized_project_dir: Callable[[str, str], Awaitable[Path]]
    fetch_user_projects_rows: Callable[[str], Awaitable[list[dict[str, Any]]]]
    user_project_dir: Callable[[str, str], Path]
    hydrate_project_assets_for_replica: Callable[..., Awaitable[None]]
    build_project_summary_scoped: Callable[..., dict[str, Any]]
    touch_user_project_row: Callable[..., Awaitable[None]]
    current_gate_for_status: Callable[[str], str | None]
    get_projects_persistence: Callable[[Any], Any]
    http_client: Any
    auth_enabled: Callable[[], bool]
    supabase_rest_write: Callable[..., Awaitable[list[dict[str, Any]]]]
    supabase_rest_select: Callable[..., Awaitable[list[dict[str, Any]]]]
    runtime_stop_project: Callable[[str], Awaitable[None]]
    media_mirror: Any
    get_http_client: Callable[[], Any]
    supabase_url: str
    supabase_service_role_key: str
    should_force_cloud_scaffold: Callable[[], bool]
    ensure_runtime_backend: Callable[..., Awaitable[int]]
    current_correlation_id: Callable[[], str | None]
    projects_root: Path
    app_dir: Path
    template_root: Path
    create_project_script: Path
    slugify_project_id: Callable[[str], str]
    normalize_creativity: Callable[[str | None], str]
    update_onboarding_description: Callable[[Path, str], None]
    upsert_user_project_row: Callable[..., Awaitable[dict[str, Any]]]
    read_json_if_exists: Callable[[Path, Any], Any]
    get_assets_persistence: Callable[[Any], Any]
    delete_user_project_row: Callable[[str, str], Awaitable[None]]
    normalize_email: Callable[[str | None], str]
    super_admin_emails: set[str]
    gateway_log: Callable[..., None]


def summary_from_row(
    row: dict[str, Any],
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """Synthesize a project summary when on-disk artifacts are unavailable."""
    summary = row.get("manifest_summary") or {}
    project_id = str(row.get("id") or "")
    cover_image_url = row.get("cover_image_url")
    if not cover_image_url and project_id:
        cover_image_url = f"/bridge/projects/{project_id}/cover?v=remote"
    manifest_summary = summary if isinstance(summary, dict) else {}
    return {
        "id": project_id or row.get("id"),
        "name": row.get("name") or row.get("id"),
        "description": (
            manifest_summary.get("description")
            or manifest_summary.get("worldDescription")
            or row.get("description")
            or ""
        ),
        "status": row.get("status") or "onboarding",
        "createdAt": row.get("created_at"),
        "updatedAt": row.get("updated_at"),
        "creativityLevel": (row.get("concept") or {}).get("creativeFreedom") or "balanced",
        "generationMode": "assisted",
        "progress": int(row.get("progress") or 0),
        "currentGate": row.get("current_gate") or deps.current_gate_for_status(str(row.get("status") or "")),
        "coverImageUrl": cover_image_url,
        "coverSummary": manifest_summary.get("coverSummary"),
    }


async def bridge_create_project(
    payload: BridgeCreateProjectRequest,
    request: Request,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """Create a project owned by the authenticated user."""
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    owner_email = str(user.get("email") or "")

    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="Project name is required.")

    project_id = deps.slugify_project_id(payload.name)
    owner_root = (deps.projects_root / owner_user_id).resolve()
    owner_root.mkdir(parents=True, exist_ok=True)

    args = [
        sys.executable,
        str(deps.create_project_script),
        "--name",
        payload.name.strip(),
        "--id",
        project_id,
        "--creative-freedom",
        deps.normalize_creativity(payload.creativityLevel),
        "--frame-budget",
        str(payload.frameBudget or "auto"),
        "--media-style",
        payload.mediaStyle or "live_clear",
    ]
    if payload.seedFile:
        args.extend(["--seed", payload.seedFile])

    process = await asyncio.create_subprocess_exec(
        *args,
        cwd=str(deps.app_dir),
        env={
            **os.environ,
            "SCREENWIRE_APP_ROOT": str(deps.app_dir),
            "SCREENWIRE_PROJECTS_ROOT": str(owner_root),
            "SCREENWIRE_TEMPLATE_ROOT": str(deps.template_root),
            "PYTHONPATH": os.pathsep.join(
                value for value in [str(deps.app_dir), os.environ.get("PYTHONPATH", "")] if value
            ),
        },
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await process.communicate()
    if process.returncode != 0:
        detail = stderr.decode("utf-8", errors="ignore").strip() or stdout.decode("utf-8", errors="ignore").strip()
        raise HTTPException(status_code=500, detail=detail or "Project creation failed.")

    project_dir = deps.user_project_dir(owner_user_id, project_id)
    if payload.description.strip():
        deps.update_onboarding_description(project_dir, payload.description)

    summary = deps.build_project_summary_scoped(owner_user_id, project_id)
    await deps.upsert_user_project_row(
        owner_user_id,
        owner_email,
        project_id,
        name=summary["name"],
        description=summary["description"],
        status=summary["status"],
        progress=int(summary["progress"] or 0),
        concept=deps.read_json_if_exists(project_dir / "source_files" / "onboarding_config.json", {}),
        manifest_summary={"coverSummary": summary.get("coverSummary")},
        cover_image_url=summary.get("coverImageUrl"),
        current_gate=summary.get("currentGate"),
    )

    required_rel_paths = {"project_manifest.json", "source_files/onboarding_config.json"}
    if deps.media_mirror.is_available():
        try:
            mirror_result = await deps.media_mirror.upload_project_tree(
                owner_user_id, project_id, project_dir
            )
            failed_rel_paths = {
                item.split(":", 1)[0] if isinstance(item, str) else ""
                for item in (mirror_result.get("failed") or [])
            }
            required_missing = required_rel_paths & failed_rel_paths
            if required_missing:
                deps.gateway_log(
                    logging.ERROR,
                    "mirror_create_required_file_missing",
                    project_id=project_id,
                    missing=sorted(required_missing),
                )
                raise HTTPException(
                    status_code=502,
                    detail=(
                        "Project scaffold did not fully sync to storage; the worker "
                        f"will not be able to claim this project (missing: {', '.join(sorted(required_missing))}). "
                        "Retry the create to regenerate the tree."
                    ),
                )
            deps.gateway_log(
                logging.INFO,
                "mirror_create_complete",
                project_id=project_id,
                uploaded=mirror_result["uploaded"],
                failed=len(mirror_result["failed"]),
                bytes=mirror_result["bytes"],
            )
        except HTTPException:
            raise
        except Exception as exc:
            deps.gateway_log(
                logging.WARNING,
                "mirror_create_failed",
                project_id=project_id,
                error_type=type(exc).__name__,
                error=str(exc),
            )

    persistence = deps.get_assets_persistence(None)
    if persistence is not None:
        for rel_path in sorted(required_rel_paths):
            local_path = project_dir / rel_path
            if local_path.is_file():
                try:
                    await persistence.ensure_asset_synced(project_dir, rel_path, local_path=local_path)
                except Exception as exc:
                    deps.gateway_log(
                        logging.WARNING,
                        "required_asset_sync_failed",
                        project_id=project_id,
                        rel_path=rel_path,
                        error_type=type(exc).__name__,
                        error=str(exc),
                    )
    return summary


async def bridge_list_projects(
    request: Request,
    *,
    limit: int = 20,
    offset: int = 0,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """List only the authenticated user's projects, paginated."""
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    limit = max(1, min(int(limit), 100))
    offset = max(0, int(offset))

    try:
        all_rows = await deps.fetch_user_projects_rows(owner_user_id)
    except HTTPException as exc:
        deps.gateway_log(
            logging.WARNING,
            "bridge_list_projects_cloud_lookup_failed",
            owner_user_id=owner_user_id,
            status_code=exc.status_code,
            error=str(exc.detail),
        )
        raise

    total = len(all_rows)
    page_rows = all_rows[offset : offset + limit]

    hydrate_targets = [
        (str(row.get("id") or ""), deps.user_project_dir(owner_user_id, str(row.get("id") or "")))
        for row in page_rows
        if row.get("id")
    ]
    if hydrate_targets:
        await asyncio.gather(
            *(
                deps.hydrate_project_assets_for_replica(
                    project_id,
                    owner_user_id,
                    project_dir,
                    force=False,
                )
                for project_id, project_dir in hydrate_targets
            ),
            return_exceptions=True,
        )

    summaries: list[dict[str, Any]] = []
    for row in page_rows:
        project_id = str(row.get("id") or "")
        if not project_id:
            continue
        project_dir = deps.user_project_dir(owner_user_id, project_id)
        if project_dir.exists() and project_dir.is_dir():
            try:
                summary = deps.build_project_summary_scoped(
                    owner_user_id,
                    project_id,
                    user_project_row=row,
                )
            except HTTPException:
                summary = summary_from_row(row, deps=deps)
        else:
            summary = summary_from_row(row, deps=deps)
        summaries.append(summary)
        if project_dir.exists() and project_dir.is_dir():
            try:
                await deps.touch_user_project_row(
                    owner_user_id,
                    project_id,
                    description=str(summary.get("description") or ""),
                    status=str(summary.get("status") or "onboarding"),
                    progress=int(summary.get("progress") or 0),
                    current_gate=summary.get("currentGate"),
                    manifest_summary={
                        **((row.get("manifest_summary") or {}) if isinstance(row.get("manifest_summary"), dict) else {}),
                        "description": str(summary.get("description") or ""),
                        "coverSummary": summary.get("coverSummary"),
                    },
                )
            except Exception as exc:
                deps.gateway_log(
                    logging.WARNING,
                    "user_project_checkpoint_summary_patch_failed",
                    project_id=project_id,
                    error=str(exc)[:300],
                )

    next_offset = offset + limit if offset + limit < total else None
    return {
        "items": summaries,
        "total": total,
        "limit": limit,
        "offset": offset,
        "nextOffset": next_offset,
    }


async def bridge_update_project(
    project_id: str,
    request: Request,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """Patch display fields on a project the caller owns."""
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    await deps.resolve_authorized_project_dir(owner_user_id, project_id)

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Body must be JSON")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Body must be a JSON object")

    allowed = {"name"}
    patch = {key: value for key, value in body.items() if key in allowed and isinstance(value, str) and value.strip()}
    if not patch:
        raise HTTPException(status_code=400, detail=f"No allowed fields in payload (allowed: {sorted(allowed)})")

    persistence = deps.get_projects_persistence(deps.http_client)
    if persistence is None:
        raise HTTPException(status_code=503, detail="Supabase persistence not configured")

    try:
        await persistence.update_project_listing_fields(project_id, patch)
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "bridge_project_update_failed",
            project_id=project_id,
            owner_user_id=owner_user_id,
            error=str(exc)[:200],
        )
        raise HTTPException(status_code=502, detail=f"Persistence update failed: {exc}")

    deps.gateway_log(
        logging.INFO,
        "bridge_project_updated",
        project_id=project_id,
        owner_user_id=owner_user_id,
        patched=list(patch.keys()),
    )
    return {"updated": project_id, "patch": patch}


async def bridge_select_project(
    project_id: str,
    request: Request,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    project_dir = await deps.resolve_authorized_project_dir(owner_user_id, project_id)
    manifest_path = project_dir / "project_manifest.json"
    manifest_missing = not manifest_path.exists()
    force_cloud_refresh = deps.should_force_cloud_scaffold()
    if manifest_missing or force_cloud_refresh:
        if deps.media_mirror.is_available():
            try:
                project_dir.mkdir(parents=True, exist_ok=True)
                result = await deps.media_mirror.download_project_tree(
                    owner_user_id,
                    project_id,
                    project_dir,
                    scaffold_only=True,
                    skip_if_local_newer=(force_cloud_refresh and not manifest_missing),
                )
                deps.gateway_log(
                    logging.INFO,
                    "mirror_rehydrate_complete",
                    project_id=project_id,
                    downloaded=result["downloaded"],
                    missing=result["missing"],
                    skipped_media=result.get("skipped_media", 0),
                    skipped_stale=result.get("skipped_stale", 0),
                    failed=len(result["failed"]),
                    bytes=result["bytes"],
                    scaffold_only=True,
                    forced=force_cloud_refresh,
                    manifest_missing=manifest_missing,
                )
            except deps.media_mirror.MediaMirrorUnavailable as exc:
                cid = deps.current_correlation_id()
                deps.gateway_log(
                    logging.ERROR if manifest_missing else logging.WARNING,
                    "mirror_rehydrate_unavailable",
                    project_id=project_id,
                    error_type=type(exc).__name__,
                    error=str(exc)[:500],
                    correlation_id=cid,
                    forced=force_cloud_refresh,
                    manifest_missing=manifest_missing,
                )
                if manifest_missing:
                    raise HTTPException(
                        status_code=503,
                        detail="Storage rehydration unavailable.",
                        headers={"x-correlation-id": cid},
                    )
            except Exception as exc:
                cid = deps.current_correlation_id()
                deps.gateway_log(
                    logging.ERROR if manifest_missing else logging.WARNING,
                    "mirror_rehydrate_failed",
                    project_id=project_id,
                    error_type=type(exc).__name__,
                    error=str(exc)[:500],
                    correlation_id=cid,
                    forced=force_cloud_refresh,
                    manifest_missing=manifest_missing,
                )
                if manifest_missing:
                    raise HTTPException(
                        status_code=502,
                        detail="Storage rehydration failed.",
                        headers={"x-correlation-id": cid},
                    )
        if not manifest_path.exists():
            raise HTTPException(
                status_code=409,
                detail=(
                    "Project artifacts are not present on this replica and "
                    "no Storage mirror exists yet. Wait a few seconds for "
                    "initial files to be written, then retry."
                ),
            )

    await deps.ensure_runtime_backend(project_id, project_dir, owner_user_id=owner_user_id, force_hydrate=True)
    try:
        await deps.touch_user_project_row(owner_user_id, project_id, mark_opened=True)
    except HTTPException as exc:
        if exc.status_code < 500:
            raise
        deps.gateway_log(
            logging.WARNING,
            "touch_user_project_row_failed",
            owner_user_id=owner_user_id,
            project_id=project_id,
            error=str(exc.detail),
        )
    return {
        "projectId": project_id,
        "apiBaseUrl": f"/runtime/{project_id}",
    }


async def cancel_and_drain_project_jobs(
    project_id: str,
    *,
    timeout_seconds: float = 15.0,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """Set cancel_requested on queued/running jobs and wait for running jobs to exit."""
    if not deps.auth_enabled():
        raise HTTPException(status_code=503, detail="auth_not_configured")

    try:
        queued_rows = await deps.supabase_rest_write(
            "PATCH",
            "screenwire_pipeline_jobs",
            params={
                "project_id": f"eq.{project_id}",
                "status": "eq.queued",
            },
            body={
                "status": "cancel_requested",
                "cancel_requested": True,
                "message": "Cancellation requested before project deletion",
            },
        )
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "cancel_and_drain_patch_queued_failed",
            project_id=project_id,
            error=str(exc)[:200],
        )
        queued_rows = []

    try:
        running_rows = await deps.supabase_rest_write(
            "PATCH",
            "screenwire_pipeline_jobs",
            params={
                "project_id": f"eq.{project_id}",
                "status": "eq.running",
            },
            body={
                "cancel_requested": True,
                "message": "Cancellation requested before project deletion",
            },
        )
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "cancel_and_drain_patch_running_failed",
            project_id=project_id,
            error=str(exc)[:200],
        )
        running_rows = []

    queued_flagged = len(queued_rows) if isinstance(queued_rows, list) else 0
    running_flagged = len(running_rows) if isinstance(running_rows, list) else 0
    flagged = queued_flagged + running_flagged
    if running_flagged == 0:
        return {"flagged": flagged, "drained": True, "elapsed_ms": 0}

    start = time.monotonic()
    drained = False
    while time.monotonic() - start < timeout_seconds:
        try:
            running = await deps.supabase_rest_select(
                "screenwire_pipeline_jobs",
                params={
                    "project_id": f"eq.{project_id}",
                    "status": "eq.running",
                    "select": "job_key",
                },
            )
        except Exception as exc:
            deps.gateway_log(
                logging.DEBUG,
                "cancel_and_drain_select_transient",
                project_id=project_id,
                error_type=type(exc).__name__,
                error=str(exc)[:200],
            )
            running = None
        if running == []:
            drained = True
            break
        await asyncio.sleep(1.0)

    elapsed_ms = int((time.monotonic() - start) * 1000)
    return {
        "flagged": flagged,
        "drained": drained,
        "elapsed_ms": elapsed_ms,
    }


async def cascade_delete_project_state(
    owner_user_id: str,
    project_id: str,
    project_dir: Path | None,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """Wipe project state across jobs, storage, local disk, and SQL rows."""
    result: dict[str, Any] = {
        "project_id": project_id,
        "owner_user_id": owner_user_id,
        "rows_cleared": {},
        "storage_objects_cleared": {},
        "local_dir_removed": False,
        "jobs_cancelled": {},
        "backend_stopped": False,
    }

    result["jobs_cancelled"] = await cancel_and_drain_project_jobs(project_id, deps=deps)

    try:
        await deps.runtime_stop_project(project_id)
        result["backend_stopped"] = True
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "delete_project_backend_stop_failed",
            project_id=project_id,
            error=str(exc)[:200],
        )

    if project_dir is not None and project_dir.exists() and project_dir.is_dir():
        shutil.rmtree(project_dir, ignore_errors=True)
        result["local_dir_removed"] = True

    if deps.media_mirror.is_available():
        client = deps.get_http_client()
        for bucket in ("user-media", "project-assets"):
            for prefix in (
                f"{owner_user_id}/{project_id}/",
                f"{project_id}/",
            ):
                keys: list[str] = []
                offset = 0
                try:
                    while True:
                        resp = await client.post(
                            f"{deps.supabase_url}/storage/v1/object/list/{bucket}",
                            headers={
                                "apikey": deps.supabase_service_role_key,
                                "Authorization": f"Bearer {deps.supabase_service_role_key}",
                                "Content-Type": "application/json",
                            },
                            json={"prefix": prefix, "limit": 1000, "offset": offset},
                            timeout=30.0,
                        )
                        if resp.status_code >= 400:
                            break
                        page = resp.json() or []
                        if not isinstance(page, list) or not page:
                            break
                        keys.extend(
                            f"{prefix}{item['name']}"
                            for item in page
                            if isinstance(item, dict) and item.get("name") and item.get("id") is not None
                        )
                        subfolders = [
                            item["name"]
                            for item in page
                            if isinstance(item, dict) and item.get("id") is None and item.get("name")
                        ]
                        for sub in subfolders:
                            sub_offset = 0
                            while True:
                                sub_resp = await client.post(
                                    f"{deps.supabase_url}/storage/v1/object/list/{bucket}",
                                    headers={
                                        "apikey": deps.supabase_service_role_key,
                                        "Authorization": f"Bearer {deps.supabase_service_role_key}",
                                        "Content-Type": "application/json",
                                    },
                                    json={"prefix": f"{prefix}{sub}/", "limit": 1000, "offset": sub_offset},
                                    timeout=30.0,
                                )
                                if sub_resp.status_code >= 400:
                                    break
                                sub_page = sub_resp.json() or []
                                if not isinstance(sub_page, list) or not sub_page:
                                    break
                                keys.extend(
                                    f"{prefix}{sub}/{item['name']}"
                                    for item in sub_page
                                    if isinstance(item, dict) and item.get("name") and item.get("id") is not None
                                )
                                if len(sub_page) < 1000:
                                    break
                                sub_offset += 1000
                        if len(page) < 1000:
                            break
                        offset += 1000
                except Exception as exc:
                    deps.gateway_log(
                        logging.WARNING,
                        "delete_project_storage_list_failed",
                        owner_user_id=owner_user_id,
                        project_id=project_id,
                        bucket=bucket,
                        prefix=prefix,
                        error=str(exc)[:300],
                    )
                    continue

                if not keys:
                    continue

                deleted = 0
                for chunk_start in range(0, len(keys), 200):
                    chunk = keys[chunk_start : chunk_start + 200]
                    try:
                        del_resp = await client.request(
                            "DELETE",
                            f"{deps.supabase_url}/storage/v1/object/{bucket}",
                            headers={
                                "apikey": deps.supabase_service_role_key,
                                "Authorization": f"Bearer {deps.supabase_service_role_key}",
                                "Content-Type": "application/json",
                            },
                            json={"prefixes": chunk},
                            timeout=30.0,
                        )
                        if del_resp.status_code < 400:
                            deleted += len(chunk)
                    except Exception as exc:
                        deps.gateway_log(
                            logging.WARNING,
                            "delete_project_storage_chunk_failed",
                            owner_user_id=owner_user_id,
                            project_id=project_id,
                            bucket=bucket,
                            chunk_size=len(chunk),
                            error=str(exc)[:300],
                        )
                result["storage_objects_cleared"].setdefault(bucket, 0)
                result["storage_objects_cleared"][bucket] += deleted

    tables_to_clear = [
        ("screenwire_pipeline_events", "project_id"),
        ("screenwire_pipeline_jobs", "project_id"),
        ("screenwire_project_graph_ops", "project_id"),
        ("screenwire_project_graph_snapshots", "project_id"),
        ("screenwire_project_exports", "project_id"),
        ("screenwire_project_memberships", "project_id"),
        ("screenwire_project_assets", "project_id"),
        ("screenwire_projects", "id"),
    ]
    for table, key_col in tables_to_clear:
        try:
            rows = await deps.supabase_rest_write(
                "DELETE",
                table,
                params={f"{key_col}": f"eq.{project_id}"},
                prefer="return=representation",
            )
            result["rows_cleared"][table] = len(rows) if isinstance(rows, list) else 0
        except HTTPException as exc:
            if exc.status_code == 404:
                result["rows_cleared"][table] = 0
            else:
                deps.gateway_log(
                    logging.WARNING,
                    "delete_project_table_failed",
                    owner_user_id=owner_user_id,
                    project_id=project_id,
                    table=table,
                    error=str(exc.detail)[:300],
                )
                result["rows_cleared"][table] = None

    await deps.delete_user_project_row(owner_user_id, project_id)
    result["user_projects_deleted"] = True

    deps.gateway_log(
        logging.INFO,
        "project_deleted",
        owner_user_id=owner_user_id,
        project_id=project_id,
        rows_cleared=result["rows_cleared"],
        storage_objects_cleared=result["storage_objects_cleared"],
    )
    return result


async def bridge_delete_project(
    project_id: str,
    request: Request,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    try:
        project_dir: Path | None = await deps.resolve_authorized_project_dir(owner_user_id, project_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            project_dir = None
        else:
            raise
    return {
        "deleted": project_id,
        **await cascade_delete_project_state(owner_user_id, project_id, project_dir, deps=deps),
    }


async def bridge_cleanup_orphan_projects(
    request: Request,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """Super-admin-only sweep for rows whose project_id has no user_projects row."""
    user = await deps.require_authenticated_user(request)
    email = deps.normalize_email(str(user.get("email") or ""))
    if email not in deps.super_admin_emails:
        raise HTTPException(status_code=403, detail="Super-admin only.")

    live_rows = await deps.supabase_rest_select(
        "user_projects",
        {"select": "id"},
    )
    live_ids = {row["id"] for row in live_rows if row.get("id")}

    orphan_ids: set[str] = set()
    for table, key_col in [
        ("screenwire_projects", "id"),
        ("screenwire_project_assets", "project_id"),
        ("screenwire_project_graph_snapshots", "project_id"),
        ("screenwire_project_graph_ops", "project_id"),
        ("screenwire_pipeline_jobs", "project_id"),
        ("screenwire_pipeline_events", "project_id"),
        ("screenwire_project_exports", "project_id"),
        ("screenwire_project_memberships", "project_id"),
    ]:
        try:
            rows = await deps.supabase_rest_select(
                table,
                {"select": key_col, "limit": "5000"},
            )
        except HTTPException:
            continue
        for row in rows:
            pid = row.get(key_col)
            if pid and pid not in live_ids:
                orphan_ids.add(pid)

    report: list[dict[str, Any]] = []
    for pid in sorted(orphan_ids):
        cleared = await cascade_delete_project_state(
            owner_user_id="",
            project_id=pid,
            project_dir=None,
            deps=deps,
        )
        report.append(cleared)
    return {"orphan_count": len(orphan_ids), "cleared": report}


def register_gateway_bridge_project_routes(
    app: FastAPI,
    deps_factory: Callable[[], GatewayBridgeProjectDependencies],
) -> None:
    @app.get("/bridge/projects")
    async def bridge_list_projects_route(
        request: Request,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        return await bridge_list_projects(
            request,
            limit=limit,
            offset=offset,
            deps=deps_factory(),
        )

    @app.post("/bridge/projects")
    async def bridge_create_project_route(
        payload: BridgeCreateProjectRequest,
        request: Request,
    ) -> dict[str, Any]:
        return await bridge_create_project(payload, request, deps=deps_factory())

    @app.patch("/bridge/projects/{project_id}")
    async def bridge_update_project_route(project_id: str, request: Request) -> dict[str, Any]:
        return await bridge_update_project(project_id, request, deps=deps_factory())

    @app.post("/bridge/projects/{project_id}/select")
    async def bridge_select_project_route(project_id: str, request: Request) -> dict[str, Any]:
        return await bridge_select_project(project_id, request, deps=deps_factory())

    @app.delete("/bridge/projects/{project_id}")
    async def bridge_delete_project_route(project_id: str, request: Request) -> dict[str, Any]:
        return await bridge_delete_project(project_id, request, deps=deps_factory())

    @app.post("/bridge/projects/cleanup-orphans")
    async def bridge_cleanup_orphan_projects_route(request: Request) -> dict[str, Any]:
        return await bridge_cleanup_orphan_projects(request, deps=deps_factory())
