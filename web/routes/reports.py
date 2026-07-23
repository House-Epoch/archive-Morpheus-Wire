from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter


@dataclass(frozen=True)
class ReportRouteDependencies:
    assert_project: Callable[[str], Path]
    write_ui_phase_report: Callable[[str, Path], Path]
    load_ui_phase_report: Callable[[Path], dict[str, Any]]
    project_file_url: Callable[[str | Path | None], str | None]


def create_report_router(deps: ReportRouteDependencies) -> APIRouter:
    router = APIRouter()

    def report_payload(project_id: str, *, agent: str | None = None) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        path = deps.write_ui_phase_report(project_id, project_dir)
        payload = deps.load_ui_phase_report(project_dir) | {
            "path": deps.project_file_url(path.relative_to(project_dir).as_posix())
        }
        if agent is not None:
            payload["agent"] = agent
        return payload

    @router.get("/api/projects/{project_id}/diagnostics")
    async def get_workspace_diagnostics(project_id: str) -> dict[str, Any]:
        return report_payload(project_id)

    @router.get("/api/projects/{project_id}/greenlight")
    async def get_greenlight_report(project_id: str) -> dict[str, Any]:
        return report_payload(project_id, agent="greenlight")

    return router
