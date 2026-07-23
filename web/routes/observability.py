"""Project-owner workflow ledger and integrity-report routes."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query

from observability.workflow_report import build_workflow_report, refresh_workflow_report


@dataclass(frozen=True)
class ObservabilityRouteDependencies:
    assert_project: Callable[[str], Path]


def _with_links(report: dict[str, Any], project_id: str) -> dict[str, Any]:
    payload = dict(report)
    payload["links"] = {
        "json": f"/api/projects/{project_id}/file/observability/workflow_report.json",
        "markdown": f"/api/projects/{project_id}/file/observability/workflow_report.md",
    }
    return payload


def create_observability_router(deps: ObservabilityRouteDependencies) -> APIRouter:
    router = APIRouter(tags=["workflow-observability"])

    @router.get("/api/projects/{project_id}/observability")
    async def get_project_observability(
        project_id: str,
        verify_hashes: bool = Query(default=False),
    ) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        report = await asyncio.to_thread(
            build_workflow_report,
            project_dir,
            verify_hashes=verify_hashes,
        )
        return _with_links(report, project_id)

    @router.post("/api/projects/{project_id}/observability/scan")
    async def scan_project_observability(
        project_id: str,
        verify_hashes: bool = Query(default=True),
    ) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        report = await asyncio.to_thread(
            refresh_workflow_report,
            project_dir,
            verify_hashes=verify_hashes,
        )
        return _with_links(report, project_id)

    return router


__all__ = ["ObservabilityRouteDependencies", "create_observability_router"]
