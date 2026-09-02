from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.health import HealthRouteDependencies, create_health_router


class _FakePipelineJobsPersistence:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    async def select_rows(self, table: str, *, filters: dict, columns: str) -> list[dict]:
        self.calls.append({"table": table, "filters": filters, "columns": columns})
        return []


def _client_for(deps: HealthRouteDependencies) -> TestClient:
    app = FastAPI()
    app.include_router(create_health_router(deps))
    return TestClient(app)


def test_health_route_reports_ok_after_dependency_probe() -> None:
    persistence = _FakePipelineJobsPersistence()
    client = _client_for(
        HealthRouteDependencies(
            get_pipeline_jobs_persistence=lambda _client: persistence,
            get_http_client=lambda: object(),
            pipeline_jobs_table="pipeline_jobs",
            hosted_mode=True,
            execution_mode_label="queue",
            replicate_configured=True,
            xai_configured=False,
            worker_origin="local-dev-test",
            media_billing_mode="per_item",
            local_dev=True,
            service_role="web",
        )
    )

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "readinessState": "ready",
        "service": "web",
        "serviceRole": "web",
        "dependencies": {"supabase": "ok", "internalApiAuthentication": "ok"},
        "mode": "hosted",
        "executionMode": "queue",
        "workerOrigin": "local-dev-test",
        "mediaBillingMode": "per_item",
        "localDev": True,
        "supabaseConfigured": True,
        "replicateConfigured": True,
        "xaiConfigured": False,
        "observability": {"droppedEvents": 0},
    }
    assert persistence.calls == [
        {"table": "pipeline_jobs", "filters": {"limit": "1"}, "columns": "id"}
    ]


def test_health_route_reports_degraded_without_persistence() -> None:
    client = _client_for(
        HealthRouteDependencies(
            get_pipeline_jobs_persistence=lambda _client: None,
            get_http_client=lambda: None,
            pipeline_jobs_table="pipeline_jobs",
            hosted_mode=False,
            execution_mode_label="queue",
            replicate_configured=False,
            xai_configured=False,
        )
    )

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json()["status"] == "degraded"
    assert response.json()["readinessState"] == "initializing"
    assert response.json()["dependencies"] == {
        "supabase": "error: not_configured",
        "internalApiAuthentication": "ok",
    }
    assert response.json()["mode"] == "single-project"


def test_health_route_fails_readiness_when_internal_secret_is_required() -> None:
    persistence = _FakePipelineJobsPersistence()
    client = _client_for(
        HealthRouteDependencies(
            get_pipeline_jobs_persistence=lambda _client: persistence,
            get_http_client=lambda: object(),
            pipeline_jobs_table="pipeline_jobs",
            hosted_mode=True,
            execution_mode_label="queue",
            replicate_configured=True,
            xai_configured=True,
            internal_secret_required=True,
            internal_secret_configured=False,
        )
    )

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json()["dependencies"]["internalApiAuthentication"] == "error: not_configured"
