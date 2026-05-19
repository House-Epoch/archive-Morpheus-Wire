from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter


@dataclass(frozen=True)
class CurrentProjectRouteDependencies:
    ensure_default_project_dir: Callable[[], Awaitable[Path]]
    set_project_context: Callable[[Path], Any]
    reset_project_context: Callable[[Any], None]
    get_reconciler: Callable[[], Any | None]
    load_json: Callable[[Path, Any], Any]


def create_current_project_router(deps: CurrentProjectRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.get("/api/project/current")
    async def get_current_project() -> Any:
        project_dir = await deps.ensure_default_project_dir()
        token = deps.set_project_context(project_dir)
        try:
            reconciler = deps.get_reconciler()
            if (
                reconciler is not None
                and reconciler.project_dir == project_dir
                and reconciler.manifest_path.exists()
            ):
                reconciler.manifest = json.loads(
                    reconciler.manifest_path.read_text(encoding="utf-8")
                )
                return reconciler.manifest
            return deps.load_json(project_dir / "project_manifest.json", {})
        finally:
            deps.reset_project_context(token)

    return router
