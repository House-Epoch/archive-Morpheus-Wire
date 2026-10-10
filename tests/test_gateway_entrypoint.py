from __future__ import annotations

import web.gateway
import web.gateway_app as web_gateway


def test_web_gateway_entrypoint_reexports_fastapi_app() -> None:
    assert web.gateway.app is web_gateway.app


def test_web_gateway_offline_mode_omits_cloud_and_auth_routes() -> None:
    paths = {getattr(route, "path", "") for route in web_gateway.app.routes}

    # Cloud & auth routes must NOT be registered in local offline mode
    assert "/auth/config" not in paths
    assert "/auth/bootstrap" not in paths
    assert "/auth/trial-invite/redeem" not in paths
    assert "/api/news-more/posts" not in paths
    assert "/api/economy/balance" not in paths
    assert "/api/profile" not in paths
    assert "/share/projects/{token}" not in paths

    # Local bridge and static routes MUST be present
    assert "/bridge/projects" in paths
    assert "/bridge/projects/{project_id}" in paths
    assert "/bridge/projects/{project_id}/select" in paths
    assert "/bridge/backend-state" in paths
    assert "/bridge/return-to-projects" in paths
    assert "/bridge/projects/{project_id}/lease/claim" in paths
    assert "/bridge/projects/{project_id}/cancel-jobs" in paths
    assert "/bridge/projects/{project_id}/cover" in paths
    assert "/bridge/projects/{project_id}/media/signed-url" in paths
    assert "/bridge/projects/{project_id}/media/signed-urls" in paths
    assert "/bridge/projects/cleanup-orphans" in paths
    assert "/diagnostics/errors/{token}" in paths
    assert "/{full_path:path}" in paths
