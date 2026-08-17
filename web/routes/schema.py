from __future__ import annotations

import logging
import sys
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


def _sidecar_video_update_callbacks(
    deps: SchemaRouteDependencies,
) -> tuple[
    Callable[[Path], Awaitable[Any]] | None,
    Callable[[], Awaitable[dict[str, Any]]] | None,
]:
    """Resolve the normal paid-video callbacks when the sidecar owns this router.

    ``sidecar_app`` historically constructed :class:`SchemaRouteDependencies`
    before this migration needed paid work. Keep that construction compatible
    while still routing production through the exact same spend authorization,
    economy hold, prelaunch and queue code as Timeline approval. We deliberately
    look up the already-loaded module instead of importing it: importing the app
    from a route module would create a circular application boot path.
    """
    authorize = deps.authorize_video_update_spend
    spawn = deps.spawn_video_update_job
    if authorize is not None and spawn is not None:
        return authorize, spawn

    sidecar = sys.modules.get("web.sidecar_app")
    if sidecar is None:
        return authorize, spawn

    if authorize is None:
        paid_stage = getattr(sidecar, "_authorize_paid_stage_spend", None)
        if callable(paid_stage):
            async def _authorize(project_dir: Path) -> Any:
                return await paid_stage(
                    project_dir,
                    "clips",
                    gate_name="video_plan_update",
                )
            authorize = _authorize

    if spawn is None:
        spawn_job = getattr(sidecar, "_spawn_pipeline_phase_job", None)
        spawn_kwargs = getattr(sidecar, "_pipeline_spawn_kwargs", None)
        if callable(spawn_job) and callable(spawn_kwargs):
            async def _spawn() -> dict[str, Any]:
                return await spawn_job(
                    "video_generation",
                    6,
                    display_name="Video Plan Update & Full Regeneration",
                    force_phase6_regeneration=True,
                    **spawn_kwargs("video_generation", 6),
                )
            spawn = _spawn

    return authorize, spawn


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
        authorize_video_update, spawn_video_update = _sidecar_video_update_callbacks(deps)

        # Authorization comes first. If the spend-plan gate refuses the full
        # clip set, the project remains untouched and every old render stays
        # current. This is deliberately a *new* authorization, not reuse of the
        # historical render's grant: the operator is buying a new generation pass.
        # The queue spawn below performs the normal wallet/economy preflight and
        # places the settleable hold against this fresh authorization.
        will_queue = bool(video_update and (before.get("stale") or before.get("inProgress")))
        # Spend authorization writes a gate voucher, not a wallet hold. The
        # hold is placed when the job is spawned. Still: do not authorize a
        # brand-new pass unless we are about to mutate-and-queue. An already
        # armed retry (inProgress) authorizes so spawn can recover.
        if video_update and will_queue:
            if authorize_video_update is None:
                raise RuntimeError("video-plan update spend authorization is not configured")
            await authorize_video_update(project_dir)

        result = deps.refresh_schema(project_dir)
        queued_this_request = bool(
            video_update and (result.get("applied") or before.get("inProgress"))
        )
        if not result.get("applied"):
            # An already-armed migration may reach this endpoint again after a
            # transient queue failure. Recover it only when inProgress.
            if not queued_this_request:
                return result

        persistence = deps.get_persistence_bundle(deps.get_http_client())
        if persistence is not None and result.get("applied"):
            # Legacy schema refreshes named two fixed files. Project migrations
            # can now return the exact durable files they changed (production /
            # gate state here; Wave 9 files are produced later by the worker).
            # Persist those as one logical update so a web-pod restart cannot
            # resurrect the old plan before the queued worker claims it.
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

        if queued_this_request:
            if spawn_video_update is None:
                raise RuntimeError("video-plan update worker spawn is not configured")
            job = await spawn_video_update()
            result = {
                **result,
                "kind": "video_plan_update",
                "spendAuthorized": True,
                "job": job,
                "queued": True,
                "rebill": True,
            }
        return result

    return router
