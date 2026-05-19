from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.reports import ReportRouteDependencies, create_report_router


def _client_for(deps: ReportRouteDependencies) -> TestClient:
    app = FastAPI()
    app.include_router(create_report_router(deps))
    return TestClient(app)


def test_diagnostics_route_writes_and_loads_phase_report(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    report_path = project_dir / "reports" / "ui_phase_report.json"
    calls: list[tuple[str, Path]] = []
    client = _client_for(
        ReportRouteDependencies(
            assert_project=lambda project_id: project_dir if project_id == "project-a" else project_dir,
            write_ui_phase_report=lambda project_id, path: calls.append((project_id, path)) or report_path,
            load_ui_phase_report=lambda path: {"status": "ok", "projectDir": path.name},
            project_file_url=lambda rel_path: f"/api/projects/project-a/file/{rel_path}",
        )
    )

    response = client.get("/api/projects/project-a/diagnostics")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "projectDir": "project-a",
        "path": "/api/projects/project-a/file/reports/ui_phase_report.json",
    }
    assert calls == [("project-a", project_dir)]


def test_greenlight_route_adds_agent_marker(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    report_path = project_dir / "reports" / "ui_phase_report.json"
    client = _client_for(
        ReportRouteDependencies(
            assert_project=lambda _project_id: project_dir,
            write_ui_phase_report=lambda _project_id, _path: report_path,
            load_ui_phase_report=lambda _path: {"status": "ok"},
            project_file_url=lambda rel_path: f"/api/projects/project-a/file/{rel_path}",
        )
    )

    response = client.get("/api/projects/project-a/greenlight")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "path": "/api/projects/project-a/file/reports/ui_phase_report.json",
        "agent": "greenlight",
    }
