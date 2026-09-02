"""Shared production queue origin lane for web + workers.

One logical prod lane scales multi-user: revision pins protect rolling deploys
inside the lane; local-dev stays isolated.

The lane has exactly one name. ``deploy`` and ``deploy-hermetic-v2`` used to
alias into it so a rename could not strand jobs, but an alias set means origin
no longer identifies a lane: any container wearing any accepted name may claim
production work. A stable-checkpoint worker on 2026-07-17 code stayed alive for
five weeks behind failing redeploys and took live jobs as ``deploy-hermetic-v2``
(2026-08-23). Migration 20260823085513 retired the aliases in data and in the
claim RPC, so a container now claims production work only when it was
deliberately configured for production.
"""

from __future__ import annotations

import os

PROD_WORKER_ORIGIN = "railway-prod"
PROD_WORKER_ORIGIN_ALIASES = frozenset({PROD_WORKER_ORIGIN})
# Back-compat name used by older call sites / tests.
DEPLOY_WORKER_ORIGIN_ALIASES = PROD_WORKER_ORIGIN_ALIASES

_HOSTED_ORIGIN_ENV_MARKERS = (
    "RAILWAY_DEPLOYMENT_ID",
    "RAILWAY_SERVICE_ID",
    "RAILWAY_SERVICE_NAME",
    "RAILWAY_PROJECT_ID",
    "RAILWAY_ENVIRONMENT_ID",
    "RAILWAY_ENVIRONMENT_NAME",
    "RAILWAY_REPLICA_ID",
    "K_SERVICE",
    "FLY_APP_NAME",
    "RENDER_SERVICE_ID",
    "AWS_EXECUTION_ENV",
)


def hosted_worker_runtime_detected() -> bool:
    return any(str(os.getenv(name) or "").strip() for name in _HOSTED_ORIGIN_ENV_MARKERS)


def resolve_worker_origin() -> str:
    """Return the origin stamped onto freshly queued pipeline jobs / workers."""
    explicit = str(os.getenv("MORPHEUSWIRE_WORKER_ORIGIN") or "").strip()
    if explicit:
        return explicit
    if str(os.getenv("MORPHEUSWIRE_LOCAL_DEV") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }:
        return "local-dev"
    # Only a hosted runtime joins the production lane by default. A bare
    # process used to default to it too, and on 2026-09-02 two worker
    # processes on a developer laptop (build revision "dev", .env.local
    # credentials) claimed and executed fifteen of the last forty production
    # jobs. A laptop that really must serve production says so explicitly
    # with MORPHEUSWIRE_WORKER_ORIGIN=railway-prod.
    if hosted_worker_runtime_detected():
        return PROD_WORKER_ORIGIN
    return "local-dev"


def normalize_job_worker_origin(raw: str | None) -> str:
    origin = str(raw or "").strip()
    return origin or PROD_WORKER_ORIGIN


def queue_job_worker_origin(job: dict) -> str:
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    return normalize_job_worker_origin(
        payload.get("worker_origin") or payload.get("workerOrigin")
    )


def origins_share_prod_lane(left: str, right: str) -> bool:
    left_n = normalize_job_worker_origin(left)
    right_n = normalize_job_worker_origin(right)
    if left_n in PROD_WORKER_ORIGIN_ALIASES and right_n in PROD_WORKER_ORIGIN_ALIASES:
        return True
    return left_n == right_n


def queue_job_matches_worker_origin(job: dict, current_origin: str) -> bool:
    return origins_share_prod_lane(queue_job_worker_origin(job), current_origin)
