from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from web.routes import gateway_bridge_projects


class _MediaMirror:
    def is_available(self) -> bool:
        return False


def _deps(
    tmp_path: Path,
    calls: dict[str, Any],
    *,
    require_authenticated_user=None,
    resolve_authorized_project_dir=None,
    get_projects_persistence=None,
    supabase_rest_write=None,
    supabase_rest_select=None,
    runtime_stop_project=None,
    delete_user_project_row=None,
) -> gateway_bridge_projects.GatewayBridgeProjectDependencies:
    async def default_require_authenticated_user(_request):
        return {"id": "owner_1", "email": "owner@example.com"}

    async def default_resolve_authorized_project_dir(owner_user_id: str, project_id: str):
        calls.setdefault("resolved", []).append((owner_user_id, project_id))
        return tmp_path / owner_user_id / project_id

    async def noop_async(*_args, **_kwargs):
        return None

    async def default_supabase_rest_write(*args, **kwargs):
        calls.setdefault("writes", []).append((args, kwargs))
        return []

    async def default_supabase_rest_select(*args, **kwargs):
        calls.setdefault("selects", []).append((args, kwargs))
        return []

    async def default_runtime_stop_project(project_id: str):
        calls.setdefault("runtime_stops", []).append(project_id)

    async def default_delete_user_project_row(owner_user_id: str, project_id: str):
        calls.setdefault("deleted_user_rows", []).append((owner_user_id, project_id))

    return gateway_bridge_projects.GatewayBridgeProjectDependencies(
        require_authenticated_user=require_authenticated_user or default_require_authenticated_user,
        resolve_authorized_project_dir=resolve_authorized_project_dir or default_resolve_authorized_project_dir,
        fetch_user_projects_rows=lambda _owner_user_id: None,
        user_project_dir=lambda owner_user_id, project_id: tmp_path / owner_user_id / project_id,
        hydrate_project_assets_for_replica=noop_async,
        build_project_summary_scoped=lambda *_args, **_kwargs: {},
        touch_user_project_row=noop_async,
        current_gate_for_status=lambda _status: None,
        get_projects_persistence=get_projects_persistence or (lambda _client: None),
        http_client=object(),
        auth_enabled=lambda: True,
        supabase_rest_write=supabase_rest_write or default_supabase_rest_write,
        supabase_rest_select=supabase_rest_select or default_supabase_rest_select,
        runtime_stop_project=runtime_stop_project or default_runtime_stop_project,
        media_mirror=_MediaMirror(),
        get_http_client=lambda: object(),
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-role",
        delete_user_project_row=delete_user_project_row or default_delete_user_project_row,
        normalize_email=lambda value: str(value or "").strip().lower(),
        super_admin_emails={"admin@example.com"},
        gateway_log=lambda *_args, **_kwargs: None,
    )


def test_bridge_update_project_patches_allowed_name(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}

    class Request:
        async def json(self) -> dict[str, Any]:
            return {"name": "Renamed Project", "status": "ignored"}

    class Persistence:
        async def update_project_listing_fields(self, project_id: str, patch: dict[str, Any]) -> None:
            calls["project_id"] = project_id
            calls["patch"] = patch

    async def require_authenticated_user(_request):
        return {"id": "owner_1"}

    async def resolve_authorized_project_dir(owner_user_id: str, project_id: str):
        calls["resolved"] = [(owner_user_id, project_id)]
        return tmp_path / owner_user_id / project_id

    deps = _deps(
        tmp_path,
        calls,
        require_authenticated_user=require_authenticated_user,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        get_projects_persistence=lambda _client: Persistence(),
    )

    result = asyncio.run(
        gateway_bridge_projects.bridge_update_project(
            "project_1",
            Request(),
            deps=deps,
        )
    )

    assert result == {"updated": "project_1", "patch": {"name": "Renamed Project"}}
    assert calls == {
        "resolved": [("owner_1", "project_1")],
        "project_id": "project_1",
        "patch": {"name": "Renamed Project"},
    }


def test_bridge_delete_project_cascades_when_project_row_missing(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}

    async def resolve_authorized_project_dir(_owner_user_id: str, _project_id: str):
        raise HTTPException(status_code=404, detail="Project not found.")

    deps = _deps(
        tmp_path,
        calls,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
    )

    result = asyncio.run(
        gateway_bridge_projects.bridge_delete_project(
            "project_1",
            object(),
            deps=deps,
        )
    )

    assert result["deleted"] == "project_1"
    assert result["jobs_cancelled"] == {"flagged": 0, "drained": True, "elapsed_ms": 0}
    assert result["backend_stopped"] is True
    assert result["local_dir_removed"] is False
    assert result["user_projects_deleted"] is True
    assert calls["runtime_stops"] == ["project_1"]
    assert calls["deleted_user_rows"] == [("owner_1", "project_1")]
