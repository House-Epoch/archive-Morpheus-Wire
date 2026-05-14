from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from web.routes import gateway_bridge_projects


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
        calls["resolved"] = (owner_user_id, project_id)
        return tmp_path / owner_user_id / project_id

    deps = gateway_bridge_projects.GatewayBridgeProjectDependencies(
        require_authenticated_user=require_authenticated_user,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        fetch_user_projects_rows=lambda _owner_user_id: None,
        user_project_dir=lambda owner_user_id, project_id: tmp_path / owner_user_id / project_id,
        hydrate_project_assets_for_replica=lambda *_args, **_kwargs: None,
        build_project_summary_scoped=lambda *_args, **_kwargs: {},
        touch_user_project_row=lambda *_args, **_kwargs: None,
        current_gate_for_status=lambda _status: None,
        get_projects_persistence=lambda _client: Persistence(),
        http_client=object(),
        gateway_log=lambda *_args, **_kwargs: None,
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
        "resolved": ("owner_1", "project_1"),
        "project_id": "project_1",
        "patch": {"name": "Renamed Project"},
    }
