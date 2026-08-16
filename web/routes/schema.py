from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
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
    # Optional because this router historically served a free schema lift and
    # several narrow route tests construct the dependency bundle directly.
    # The video-plan migration is different: clicking Update is explicit consent
    # to a brand-new full clip render, so it must create the same paid-stage
    # authorization used by the Timeline gate before any old media is invalidated.
    authorize_video_update_spend: Callable[[Path], Awaitable[Any]] | None = None
    # Queue the ordinary video_generation operation after the migration is armed.
    # The worker owns Wave 9, provider calls, retries, settlement, and progress;
    # this HTTP route must never do long-running model work itself.
    spawn_video_update_job: Callable[[], Awaitable[dict[str, Any]]] | None = None


def create_schema_router(deps: SchemaRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{project_id}/schema/staleness")
    async def get_schema_staleness(project_id: str) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        return deps.detect_schema_staleness(project_dir)

    @router.post("/api/projects/{project_id}/schema/refresh")
    async def post_schema_refresh(project_id: str) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        before = deps.detect_schema_staleness(project_dir)
        video_update = str(before.get("kind") or "") == "video_plan_update" and bool(
            before.get("stale") or before.get("inProgress")
        )

        # Authorization comes first. If the wallet/spend-plan gate refuses the
        # full clip set, the project remains untouched and every old render stays
        # current. This is deliberately a *new* authorization, not reuse of the
        # historical render's grant: the user is buying a new generation pass.
        if video_update:
            if deps.authorize_video_update_spend is None:
                raise RuntimeError("video-plan update spend authorization is not configured")
            await deps.authorize_video_update_spend(project_dir)

        result = deps.refresh_schema(project_dir)
        if not result.get("applied"):
            # An already-armed migration may reach this endpoint again after a
            # transient queue failure. The fresh spend authorization above is
            # still useful; allow the normal worker spawn below to recover it.
            if not (video_update and before.get("inProgress")):
                return result

        persistence = deps.get_persistence_bundle(deps.get_http_client())
        if persistence is not None and result.get("applied"):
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

        if video_update:
            if deps.spawn_video_update_job is None:
                raise RuntimeError("video-plan update worker spawn is not configured")
            job = await deps.spawn_video_update_job()
            result = {
                **result,
                "kind": "video_plan_update",
                "spendAuthorized": True,
                "job": job,
                "queued": True,
            }
        return result

    return router
