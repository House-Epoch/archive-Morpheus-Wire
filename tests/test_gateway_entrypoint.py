from __future__ import annotations

import web.gateway
import web.gateway_app as web_gateway


def test_web_gateway_entrypoint_reexports_fastapi_app() -> None:
    assert web.gateway.app is web_gateway.app


def test_web_gateway_registers_split_auth_routes() -> None:
    paths = {getattr(route, "path", "") for route in web_gateway.app.routes}

    assert "/auth/config" in paths
    assert "/auth/bootstrap" in paths
    assert "/auth/trial-invite/redeem" in paths
    assert "/api/news-more/posts" in paths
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
    assert "/{full_path:path}" in paths
