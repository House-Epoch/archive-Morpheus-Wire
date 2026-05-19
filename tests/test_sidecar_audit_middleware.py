from __future__ import annotations

import contextvars
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.sidecar_audit_middleware import (
    SidecarAuditMiddlewareDependencies,
    create_ui_route_audit_middleware,
)


def test_sidecar_audit_middleware_binds_context_and_records_ui_event(tmp_path: Path) -> None:
    request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
    request_user_var: contextvars.ContextVar[dict[str, str]] = contextvars.ContextVar("request_user", default={})
    project_dir_var: contextvars.ContextVar[Path | None] = contextvars.ContextVar("project_dir", default=None)
    project_dir = tmp_path / "project_1"
    project_dir.mkdir()
    events: list[dict] = []
    resets: list[object] = []

    async def ensure_project_dir_async(project_id: str) -> Path:
        assert project_id == "project_1"
        return project_dir

    async def ensure_default_project_dir_async() -> Path:
        return project_dir

    deps = SidecarAuditMiddlewareDependencies(
        request_id_var=request_id_var,
        request_user_var=request_user_var,
        project_dir_var=project_dir_var,
        current_request_user=lambda _request: {"id": "user_1", "email": "u@example.com"},
        extract_project_id_from_path=lambda path: path.split("/")[3] if path.startswith("/api/projects/") else None,
        ensure_project_dir_async=ensure_project_dir_async,
        ensure_default_project_dir_async=ensure_default_project_dir_async,
        set_project_context=project_dir_var.set,
        bind_correlation_id=lambda correlation_id, source: (correlation_id, source),
        reset_correlation_id=lambda token: resets.append(token),
        current_correlation_id=lambda: "cid-1",
        record_ui_route_audit=lambda _project_dir, _project_id, event: events.append(event),
        classify_ui_gate=lambda _path: "workspace",
        log=lambda *_args, **_kwargs: None,
    )

    app = FastAPI()
    app.middleware("http")(create_ui_route_audit_middleware(deps))

    @app.get("/api/projects/{project_id}/workspace")
    async def route(project_id: str) -> dict[str, str]:
        assert request_id_var.get() == "req-1"
        assert request_user_var.get()["id"] == "user_1"
        assert project_dir_var.get() == project_dir
        return {"projectId": project_id}

    response = TestClient(app).get(
        "/api/projects/project_1/workspace",
        headers={"x-request-id": "req-1", "x-correlation-id": "cid-in"},
    )

    assert response.status_code == 200
    assert response.headers["x-request-id"] == "req-1"
    assert response.headers["x-correlation-id"] == "cid-1"
    assert events[0]["projectId"] == "project_1"
    assert events[0]["ok"] is True
    assert request_id_var.get() is None
    assert project_dir_var.get() is None
    assert resets == [("cid-in", "web")]
