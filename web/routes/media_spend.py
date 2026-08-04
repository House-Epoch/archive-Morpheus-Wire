"""Authenticated media spend plans and immutable authorizations."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from pipeline.ensemble.media_plan import (
    comic_render_scope_active,
    frame_render_scope_active,
    video_render_scope_active,
)
from pipeline.ensemble.spend import (
    SpendAuthorizationError,
    authorization_database_row,
    authorize_spend_plan,
    build_spend_plan,
    dirty_only_scope,
    gate_approval_rel_path,
    persist_spend_plan,
    record_gate_spend_approval,
    spend_authorization_rel_path,
)
from pipeline.graph.v5.models import NarrativeGraphV5


MediaStage = Literal["references", "frames", "clips", "pages"]


class MediaSpendAuthorizationRequest(BaseModel):
    stage: MediaStage
    planHash: str = Field(pattern=r"^[a-f0-9]{64}$")
    maxUsd: float = Field(gt=0, le=10_000)
    multiFrameR2vVerified: bool = False
    # Price the dirty-scoped run the runtime will execute instead of the
    # full stage, so the operator authorizes exactly the scoped plan.
    dirtyOnly: bool = False


@dataclass(frozen=True)
class MediaSpendRouteDependencies:
    assert_project: Callable[[str], Path]
    current_actor_id: Callable[[], str]
    get_persistence_bundle: Callable[[Any | None], Any | None]
    get_http_client: Callable[[], Any | None]
    # Publishes a single project file to Storage. Spend records are written to
    # the pod's local disk, and on a cloud-first deployment the worker only ever
    # sees what reached Storage, so they must be uploaded here rather than left
    # for an incidental tree sync.
    #
    # Required, not optional: this route cannot honour its durability contract
    # without a publisher, so a missing one is a wiring bug that should surface
    # at construction rather than as a runtime 503 on someone's approval.
    sync_project_asset_if_needed: Callable[[Path, str | Path], Awaitable[dict[str, Any] | None]]


async def _publish_spend_records(
    deps: "MediaSpendRouteDependencies",
    project_dir: Path,
    *,
    stage: str,
    plan_hash: str,
) -> None:
    """Upload the voucher and its authorization before the caller can spawn a job.

    Publishing must happen HERE, not via a later tree sync. The previous
    behaviour relied on `sync_project_tree`, which for `frame_generation` runs
    only after a successful prelaunch (`web/sidecar_app.py`) and is skipped
    entirely when a job is already active -- so a spend record could sit on an
    ephemeral pod disk until the replica cycled and then be gone for good,
    because cloud-first scaffold hydration excludes `reports/`.

    A failure here is fatal on purpose. Returning 200 with an unpublished
    voucher is precisely the state that let the worker spend several minutes
    authoring frames and then die on SpendAuthorizationError.
    """
    upload = deps.sync_project_asset_if_needed
    for rel in (
        gate_approval_rel_path(stage),
        spend_authorization_rel_path(stage, plan_hash),
    ):
        try:
            published = await upload(project_dir, rel)
        except Exception as exc:  # noqa: BLE001 - surfaced as a retryable 503
            published = None
            _upload_error: Exception | None = exc
        else:
            _upload_error = None
        # A falsy result is the failure case that matters. The production
        # helper (`web.sidecar_upload_helpers.sync_project_asset_if_needed`)
        # logs and returns None on ANY upload error, and also returns None when
        # persistence is unavailable or the file is missing -- so checking only
        # for a raised exception made this guard dead code and the durability
        # promise of this endpoint untrue.
        if not published:
            raise HTTPException(
                status_code=503,
                detail=(
                    f"Could not persist the spend authorization ({rel}); "
                    "no provider call was started. Retry the approval."
                ),
            ) from _upload_error


def _graph(project_dir: Path) -> NarrativeGraphV5:
    path = project_dir / "graph" / "narrative_graph.v5.json"
    try:
        return NarrativeGraphV5.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=409, detail="A valid graph-v5 is required") from exc


def _dirty_scope(
    graph: NarrativeGraphV5,
    project_dir: Path,
    stage: MediaStage,
    *,
    multi_frame_r2v_verified: bool,
) -> tuple[bool, tuple[str, ...] | None]:
    """(nothing_to_render, only) for a dirtyOnly plan request.

    ``only=None`` with rendering pending means the runtime will degrade to
    the full operation (legacy invalidation rows with an empty graph
    ledger), so the full-stage plan is the one it will demand.
    """
    only = dirty_only_scope(
        graph,
        stage,
        multi_frame_r2v_verified=multi_frame_r2v_verified,
        project_dir=project_dir,
    )
    if only is not None:
        return (not only, only)
    from pipeline.graph.v5.invalidation import legacy_rows_present

    return (not legacy_rows_present(project_dir, stage), None)


def _public_plan(plan: Any) -> dict[str, Any]:
    return {
        "schemaVersion": plan.schema_version,
        "projectId": plan.project_id,
        "stage": plan.stage,
        "authoringHash": plan.authoring_hash,
        "expectedItems": list(plan.expected_items),
        "provider": plan.provider,
        "model": plan.model,
        "unitMaxUsd": plan.unit_max_usd,
        "estimatedMaxUsd": plan.estimated_max_usd,
        "planHash": plan.plan_hash,
        "currency": "USD",
    }


def create_media_spend_router(deps: MediaSpendRouteDependencies) -> APIRouter:
    router = APIRouter(tags=["media-spend"])

    @router.get("/api/projects/{project_id}/media-spend-plans/{stage}")
    async def get_plan(
        project_id: str,
        stage: MediaStage,
        multi_frame_r2v_verified: bool = False,
        dirty_only: bool = False,
    ) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        graph = _graph(project_dir)
        try:
            if stage == "clips" and not video_render_scope_active(graph, project_dir):
                # Scope mixes with no video deliverable (comic-only) render no
                # clips: nothing to authorize, not a conflict. An ACTIVE video
                # scope with an empty clip selection falls through to
                # build_spend_plan and surfaces as a 409 instead.
                return {"plan": None, "spendRequired": False}
            if stage == "pages" and not comic_render_scope_active(graph, project_dir):
                # Symmetric skip: page renders only exist for comic scopes. An
                # ACTIVE comic scope with no pageable content still 409s below.
                return {"plan": None, "spendRequired": False}
            if stage == "frames" and not frame_render_scope_active(graph, project_dir):
                # Third symmetric skip, and the one that was missing. A comic
                # draws each page whole from its authored panel prose, so it
                # renders no frames and `_expected` returns () for the stage --
                # which build_spend_plan turns into "frames plan has no payable
                # items" and this route into a 409. The Studio surfaces that as
                # a failed Accept, so a comic could never leave Script Approval
                # no matter how many times it was clicked (live 2026-08-04).
                # An ACTIVE frame-rendering scope with nothing to price still
                # 409s below, exactly as the two skips above intend.
                return {"plan": None, "spendRequired": False}
            only: tuple[str, ...] | None = None
            if dirty_only:
                nothing, only = _dirty_scope(
                    graph,
                    project_dir,
                    stage,
                    multi_frame_r2v_verified=multi_frame_r2v_verified,
                )
                if nothing:
                    return {"plan": None, "spendRequired": False}
            plan = build_spend_plan(
                graph,
                stage,
                multi_frame_r2v_verified=multi_frame_r2v_verified,
                project_dir=project_dir,
                only=only,
            )
            persist_spend_plan(project_dir, plan)
        except SpendAuthorizationError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"plan": _public_plan(plan), "spendRequired": True}

    @router.post("/api/projects/{project_id}/media-spend-authorizations")
    async def authorize(
        project_id: str,
        req: MediaSpendAuthorizationRequest,
        idempotency_key: str = Header(alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        actor_id = str(deps.current_actor_id() or "").strip()
        if not actor_id:
            raise HTTPException(status_code=401, detail="Authentication is required")
        try:
            graph = _graph(project_dir)
            only: tuple[str, ...] | None = None
            if req.dirtyOnly:
                nothing, only = _dirty_scope(
                    graph,
                    project_dir,
                    req.stage,
                    multi_frame_r2v_verified=req.multiFrameR2vVerified,
                )
                if nothing:
                    raise SpendAuthorizationError(
                        "dirtyOnly plan has nothing to render; no authorization needed"
                    )
            plan = build_spend_plan(
                graph,
                req.stage,
                multi_frame_r2v_verified=req.multiFrameR2vVerified,
                project_dir=project_dir,
                only=only,
            )
            if plan.plan_hash != req.planHash:
                raise SpendAuthorizationError("media spend plan is stale; review the current plan")
            record = authorize_spend_plan(
                project_dir,
                plan,
                actor_id=actor_id,
                max_usd=req.maxUsd,
                idempotency_key=idempotency_key,
            )
            # An authenticated operator hitting this endpoint IS the spend yes
            # for the stage -- the Studio calls it on both approve and retry,
            # and its own comment says as much. Until now it wrote only the
            # plan-bound authorization, so approve-via-client and every Retry
            # minted an authorization with NO voucher.
            #
            # That matters because the plan hash always moves: `frame_generation`
            # authors frames and renders them in one job with no checkpoint
            # between, so a plan priced here (provisional beat slots) can never
            # match the post-authoring plan. Rebinding under the voucher is the
            # designed answer, and without one the retry loop cannot converge --
            # observed live 2026-07-27, four attempts, three distinct plan
            # hashes, zero frames rendered.
            record_gate_spend_approval(
                project_dir,
                stage=req.stage,
                actor_id=actor_id,
                max_usd=req.maxUsd,
                gate="media_spend_authorization",
                plan=plan,
            )
        except SpendAuthorizationError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        await _publish_spend_records(deps, project_dir, stage=req.stage, plan_hash=plan.plan_hash)

        bundle = deps.get_persistence_bundle(deps.get_http_client())
        if bundle is not None:
            try:
                await bundle.client.upsert_rows(
                    "morpheuswire_media_spend_authorizations",
                    authorization_database_row(record),
                    on_conflict="project_id,stage,plan_hash",
                )
            except Exception as exc:
                # Local disk authorization already succeeded above. Treat a
                # missing audit table (PGRST205) as non-fatal so local-dev /
                # pre-migration environments can still progress past paid
                # gates. Any other DB failure stays hard-fail.
                detail = str(exc)
                missing_table = (
                    "PGRST205" in detail
                    or "morpheuswire_media_spend_authorizations" in detail
                    and ("schema cache" in detail or "Could not find the table" in detail)
                )
                if not missing_table:
                    raise HTTPException(
                        status_code=503,
                        detail=(
                            "Spend authorization audit persistence failed; "
                            "no provider call was started"
                        ),
                    ) from exc
                # Local record is authoritative for the runtime spend check.
        return {"authorization": record, "plan": _public_plan(plan)}

    return router


__all__ = ["MediaSpendRouteDependencies", "create_media_spend_router"]
