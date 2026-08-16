from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter


@dataclass(frozen=True)
class SchemaRouteDependencies:
    assert_project: Callable[[str], Path]
    detect_schema_staleness: Callable[[Path], dict[str, Any]]
    refresh_schema: Callable[[Path], dict[str, Any]]
    get_persistence_bundle: Callable[[Any], Any | None]
    get_http_client: Callable[[], Any]
    log_exception: Callable[..., None]


def create_schema_router(deps: SchemaRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{project_id}/schema/staleness")
    async def get_schema_staleness(project_id: str) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        return deps.detect_schema_staleness(project_dir)

    @router.post("/api/projects/{project_id}/schema/refresh")
    async def post_schema_refresh(project_id: str) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        result = deps.refresh_schema(project_dir)
        if not result.get("applied"):
            return result

        persistence = deps.get_persistence_bundle(deps.get_http_client())
        if persistence is not None:
            # Legacy schema refreshes named two fixed files. Project migrations
            # can now return the exact durable files they changed (Story Atom
            # store/package + production/gate state). Persist those as one
            # logical update so a web-pod restart cannot resurrect the old plan.
            rels = ["graph/narrative_graph.json", "project_manifest.json"]
            declared = result.get("persistPaths")
            if isinstance(declared, list):
                rels.extend(str(item) for item in declared if str(item).strip())
            seen: set[str] = set()
            for rel in rels:
                rel = Path(str(rel)).as_posix().lstrip("./")
                if not rel or rel in seen:
                    continue
                seen.add(rel)
                target = (project_dir / rel).resolve()
                if not target.exists():
                    continue
                try:
                    await persistence.assets.ensure_asset_synced(
                        project_dir,
                        rel,
                        local_path=target,
                    )
                except Exception as exc:  # noqa: BLE001 - best-effort persistence mirror
                    deps.log_exception(
                        "SchemaRefresh",
                        "schema_refresh_persist_failed",
                        exc,
                        level=logging.WARNING,
                        project_id=project_dir.name,
                        asset_path=rel,
                    )
                    result.setdefault("warnings", []).append(
                        f"persist_layer_failed:{rel}:{type(exc).__name__}"
                    )

            try:
                await persistence.graph_snapshots.upsert_graph_snapshot(
                    project_dir,
                    reason=(
                        "video_plan_contract_upgrade"
                        if result.get("kind") == "video_plan_update"
                        else "schema_refresh_lift"
                    ),
                )
            except Exception as exc:  # noqa: BLE001 - best-effort snapshot refresh
                deps.log_exception(
                    "SchemaRefresh",
                    "schema_refresh_snapshot_upsert_failed",
                    exc,
                    level=logging.WARNING,
                    project_id=project_dir.name,
                )
                result.setdefault("warnings", []).append(
                    f"snapshot_upsert_failed:{type(exc).__name__}"
                )
        return result

    return router
