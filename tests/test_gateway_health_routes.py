from __future__ import annotations

import asyncio
import logging
import re

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.gateway_health import (
    GatewayHealthDependencies,
    probe_supabase_readiness,
    register_gateway_health_routes,
)


def _client_for(deps: GatewayHealthDependencies) -> TestClient:
    app = FastAPI()
    register_gateway_health_routes(app, lambda: deps)
    return TestClient(app)


def test_gateway_health_and_version_routes() -> None:
    deps = GatewayHealthDependencies(
        version_commit="abc123",
        version_built_at="2026-08-23T09:00:00+00:00",
        api_version="1",
        supabase_url="",
        supabase_service_role_key="",
        get_http_client=lambda: None,  # type: ignore[return-value]
        gateway_log=lambda *_args, **_kwargs: None,
        runtime_running_count=lambda: 2,
        runtime_current_project_id=lambda: "project-a",
        logger=logging.getLogger("test"),
        version_deployment_id="deploy-1",
    )
    client = _client_for(deps)

    version = client.get("/version").json()
    health = client.get("/health").json()
    ready = client.get("/ready")

    # storyAtomRef is read from the tree, not from the injected deps: the image
    # restores the vendor separately from the app checkout, so the app commit
    # does not imply the Story Atom commit and drift between them is invisible
    # from outside unless /version publishes it.
    story_atom_ref = version.pop("storyAtomRef")
    story_atom_pinned = version.pop("storyAtomPinnedRef")
    assert re.fullmatch(r"[0-9a-f]{40}|unknown", story_atom_ref), story_atom_ref
    assert re.fullmatch(r"[0-9a-f]{40}", story_atom_pinned), story_atom_pinned
    # A drifted image must say so here rather than only when a job dies.
    assert version.pop("storyAtomPinMatches") is (story_atom_ref == story_atom_pinned)
    # The deployment id rides beside the build, never as it: the claim path
    # rejects deployment ids as revisions, so reporting one as `commit` would
    # advertise a build no worker ever matches on.
    assert version == {
        "commit": "abc123",
        "builtAt": "2026-08-23T09:00:00+00:00",
        "deploymentId": "deploy-1",
        "service": "morpheuswire-gateway",
        "apiVersion": "1",
    }
    assert health["ok"] is True
    assert health["mode"] == "morpheuswire-web-gateway"
    assert health["running"] is True
    assert health["runningProjectCount"] == 2
    # The active project id is tenant data; it left the public payload (audit A-4).
    assert "activeProjectId" not in health
    assert health["readinessState"] == "initializing"
    assert ready.status_code == 503
    assert ready.json()["supabaseStatus"] == "initializing"
    assert ready.json()["readinessState"] == "initializing"


def test_supabase_readiness_reports_auth_errors_as_unready() -> None:
    class Response:
        status_code = 401

    class Client:
        async def get(self, *_args, **_kwargs):
            return Response()

    deps = GatewayHealthDependencies(
        version_commit="abc123",
        version_built_at="deploy-1",
        api_version="1",
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="bad-key",
        get_http_client=lambda: Client(),  # type: ignore[return-value]
        gateway_log=lambda *_args, **_kwargs: None,
        runtime_running_count=lambda: 0,
        runtime_current_project_id=lambda: None,
        logger=logging.getLogger("test"),
    )

    assert asyncio.run(probe_supabase_readiness(deps)) == "error:401"


def test_client_error_ingest_uses_injected_writer() -> None:
    written: list[dict[str, object]] = []

    async def _write(entry: dict[str, object]) -> None:
        written.append(entry)

    deps = GatewayHealthDependencies(
        version_commit="abc123",
        version_built_at="deploy-1",
        api_version="1",
        supabase_url="",
        supabase_service_role_key="",
        get_http_client=lambda: None,  # type: ignore[return-value]
        gateway_log=lambda *_args, **_kwargs: None,
        runtime_running_count=lambda: 0,
        runtime_current_project_id=lambda: None,
        logger=logging.getLogger("test"),
        client_error_writer=_write,
    )
    client = _client_for(deps)

    response = client.post(
        "/api/client-errors",
        json={
            "error_message": "client exploded",
            "url": "https://example.test/app",
            "metadata": {"component": "timeline"},
        },
    )

    assert response.status_code == 201
    assert response.json() == {"ok": True}
    assert len(written) == 1
    assert written[0]["error_message"] == "client exploded"
    assert written[0]["metadata"] == {"component": "timeline"}


def test_metrics_routes_expose_prometheus_text() -> None:
    deps = GatewayHealthDependencies(
        version_commit="abc123",
        version_built_at="deploy-1",
        api_version="1",
        supabase_url="",
        supabase_service_role_key="",
        get_http_client=lambda: None,  # type: ignore[return-value]
        gateway_log=lambda *_args, **_kwargs: None,
        runtime_running_count=lambda: 0,
        runtime_current_project_id=lambda: None,
        logger=logging.getLogger("test"),
    )
    client = _client_for(deps)

    root_metrics = client.get("/metrics")
    ops_metrics = client.get("/ops/metrics")

    assert root_metrics.status_code == 200
    assert ops_metrics.status_code == 200
    assert root_metrics.headers["content-type"].startswith("text/plain")
    assert "gateway_uptime_seconds" in root_metrics.text
    assert "gateway_uptime_seconds" in ops_metrics.text


def _ops_deps() -> GatewayHealthDependencies:
    return GatewayHealthDependencies(
        version_commit="abc123",
        version_built_at="2026-08-23T09:00:00+00:00",
        api_version="1",
        supabase_url="",
        supabase_service_role_key="",
        get_http_client=lambda: None,  # type: ignore[return-value]
        gateway_log=lambda *_args, **_kwargs: None,
        runtime_running_count=lambda: 0,
        runtime_current_project_id=lambda: None,
        logger=logging.getLogger("test"),
        version_deployment_id="deploy-1",
    )


def test_metrics_is_public_without_a_configured_token(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_METRICS_TOKEN", raising=False)
    client = _client_for(_ops_deps())

    assert client.get("/metrics").status_code == 200


def test_metrics_requires_the_configured_token(monkeypatch) -> None:
    # A-4: with a token configured, the scraper must present it.
    monkeypatch.setenv("MORPHEUSWIRE_METRICS_TOKEN", "scrape-secret")
    client = _client_for(_ops_deps())

    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Bearer scrape-secret"}).status_code == 200
    assert client.get("/metrics?token=scrape-secret").status_code == 200
