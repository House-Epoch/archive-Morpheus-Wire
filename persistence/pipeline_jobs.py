from __future__ import annotations

import logging
import os
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from persistence.graph_snapshots import GraphSnapshots
from persistence.projects import USER_PROJECTS_TABLE

MORPHEUSWIRE_PIPELINE_JOBS_TABLE = "morpheuswire_pipeline_jobs"
MORPHEUSWIRE_PROJECT_EXECUTION_FENCES_TABLE = "morpheuswire_project_execution_fences"
MORPHEUSWIRE_CLAIM_PIPELINE_JOB_RPC = "claim_morpheuswire_pipeline_job"
MORPHEUSWIRE_HEARTBEAT_PIPELINE_JOB_RPC = "heartbeat_morpheuswire_pipeline_job"
MORPHEUSWIRE_TRANSITION_PIPELINE_JOB_RPC = "transition_morpheuswire_pipeline_job"
MORPHEUSWIRE_ACQUIRE_PRELAUNCH_FENCE_RPC = "acquire_morpheuswire_project_prelaunch_fence"
MORPHEUSWIRE_RELEASE_PRELAUNCH_FENCE_RPC = "release_morpheuswire_project_prelaunch_fence"
MORPHEUSWIRE_HEARTBEAT_PRELAUNCH_FENCE_RPC = "heartbeat_morpheuswire_project_prelaunch_fence"
MORPHEUSWIRE_TRANSITION_PRELAUNCH_RPC = "transition_morpheuswire_project_prelaunch"
MORPHEUSWIRE_REPLAN_PIPELINE_JOB_REVISION_RPC = "replan_morpheuswire_pipeline_job_revision"
MORPHEUSWIRE_RECOVER_ORPHANED_PRELAUNCH_RPC = "recover_morpheuswire_orphaned_prelaunch"
MORPHEUSWIRE_RECOVER_STALE_PIPELINE_CLAIM_RPC = "recover_morpheuswire_stale_pipeline_claim"

# Git SHAs only. Railway deployment UUIDs contain hyphens (e.g. "43cbe151-cec")
# and differ per service — stamping those as dispatch_revision makes jobs
# unclaimable by the peer service (live incident 2026-07-11 / 2026-07-23).
_GIT_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")


def normalize_service_build_revision(raw: str | None) -> str:
    """Return a claim-safe revision: git SHA prefix or ``dev``.

    Rejects Railway deployment IDs and other non-SHA tokens that would pin
    queue jobs to a single service replica identity.
    """
    value = str(raw or "").strip()
    if not value:
        return "dev"
    # Allow an explicit open pin.
    if value.lower() == "dev":
        return "dev"
    # Take leading 12 chars for comparison with claim RPC left(..., 12).
    candidate = value[:12]
    if _GIT_SHA_RE.fullmatch(candidate) or _GIT_SHA_RE.fullmatch(value):
        return (value if _GIT_SHA_RE.fullmatch(value) else candidate)[:12].lower()
    return "dev"


def service_build_revision() -> str:
    """The build identity this process claims and stamps jobs with.

    The single resolver for the whole service. Anything reporting a build to an
    operator must come through here too, or /version can advertise a revision no
    worker compares against (live 2026-08-23).
    """
    # Prefer git SHAs shared by web + worker. Never stamp RAILWAY_DEPLOYMENT_ID
    # (even if something exported it into MORPHEUSWIRE_BUILD_REVISION).
    for key in (
        "MORPHEUSWIRE_BUILD_REVISION",
        "RAILWAY_GIT_COMMIT_SHA",
        "GIT_COMMIT_SHA",
        "SOURCE_COMMIT",
    ):
        raw = str(os.getenv(key) or "").strip()
        if not raw:
            continue
        normalized = normalize_service_build_revision(raw)
        if normalized != "dev":
            return normalized
        if raw.lower() == "dev":
            return "dev"
        # Non-empty but rejected (e.g. deployment UUID) — try next candidate.
    return "dev"


# Back-compat name for existing call sites and tests.
_current_service_build_revision = service_build_revision


def _pipeline_payload_revision(payload: dict[str, Any]) -> str:
    return str(payload.get("dispatch_revision") or payload.get("dispatchRevision") or "").strip()[:12]


_PIPELINE_PAYLOAD_PRESERVED_KEYS = (
    # Canonical review grant consumed by this attempt. Heartbeats must not
    # drop it or select another grant after withdrawal.
    "approval_authority",
    "checkpoint_publication_contract",
    "checkpointPublicationContract",
    "checkpoint_publication_id",
    "correlation_id",
    "correlationId",
    "dispatch_revision",
    "dispatchRevision",
    "worker_build_revision",
    "worker_build_claimed_at",
    "web_build_revision",
    "dispatch_revision_pin_released",
    "required_worker_revision",
    "requiredWorkerRevision",
    "worker_origin",
    "workerOrigin",
    "target_frames",
    "targetFrames",
    "operator_patch",
    "operatorPatch",
    "rebuild_source",
    "rebuildSource",
    "forcePhase6Regeneration",
    "force_phase6_regeneration",
    # Reclaim-policy / circuit-breaker state. The 2-second running heartbeat
    # replaces the JSONB payload wholesale; before these were preserved, the
    # first heartbeat wiped `last_claim_at`/`circuit_breaker` and the
    # exponential reclaim backoff (`_is_backoff_elapsed` in the worker)
    # failed open — failing jobs re-claimed at full poll speed. The
    # `status == "queued"` requeue path preserves these too, minus the
    # `_PIPELINE_QUEUED_PRESERVE_SKIP_KEYS` subset, so a requeue still clears
    # dead-letter context without wiping the rest of the row's history.
    "attempt_count",
    "last_claim_at",
    "last_worker_host",
    "last_worker_name",
    "circuit_breaker",
    "failure_cause",
    "failure_detail",
    "prior_failure_cause",
    "dead_lettered",
    "dead_lettered_at",
    "dead_lettered_by",
    # Resolved failure evidence is append-only operator context. A recovered
    # claim writes these while clearing the active failure fields; every later
    # progress heartbeat must retain the bounded ledger even though progress
    # snapshots intentionally contain only live UI state.
    "recovery_history",
    "last_recovery",
    # Bounded automatic checkpoint-retry budgets must survive progress
    # snapshots and deploy reconnects. Losing one re-opens an exhausted branch
    # as attempt zero and turns a finite recovery tree into an infinite loop.
    "storyatom_timeout_retry_count",
    "provider_transport_timeout_retry_count",
    "supabase_timeout_retry_count",
    "replicate_api_retry_count",
    "xai_api_retry_count",
    # Bounded semantic-stall recovery state. Heartbeats replace JSONB payloads
    # wholesale, so this counter must survive every ownership-conditional
    # update between recovery attempts.
    "stuckRecoveryCount",
    "stuckRecoveryLimit",
    "stuck_recovery_count",
    "stuck_recovery_limit",
    "stuck_recovery_exhausted",
    "stuck_requeued_at",
    "stuck_requeued_by",
    "stuck_requeue_reason",
    "stuck_idle_seconds",
    "stuck_threshold_seconds",
    "stuck_signature",
    # Credit hold binding. The hold is debited when the job is enqueued
    # (web/sidecar_app.py:2693) and released or settled against this id when
    # the job reaches a terminal state. Every write that replaces the payload
    # wholesale -- the 2-second running heartbeat, the SIGTERM requeue at
    # workers/supabase_pipeline_worker.py:5749, the transient-5xx requeue, the
    # stale-running repair -- dropped it, so the id never reached the row the
    # settlement path later reads. The held credits then stayed `held`
    # forever and the re-run's real spend never settled: the user paid for
    # work they did not get, and the work they did get was never billed.
    # Railway SIGTERMs the worker on every rolling deploy, so this fired on
    # any deploy that interrupted a job.
    "economy_hold_id",
    # Stable pointer to the immutable Story Atom launch record. Queue payloads
    # are progress metadata and can be rewritten; this value only locates the
    # durable contract which authorizes the initial Story Atom invocation.
    "storyatom_launch_intent_id",
    "economyHoldId",
    # Story Atom revision binding. These values are authorization inputs, not
    # progress metadata: a heartbeat/requeue must never silently replace or
    # drop them or a retry planned against revision A can execute revision B.
    "expected_authoring_revision",
    "expectedAuthoringRevision",
    "retry_scope_revision",
    "retryScopeRevision",
    "economy_hold_authoring_revision",
    "economyHoldAuthoringRevision",
    "authoringSpendBinding",
    "authoring_spend_binding",
    "mediaOnly",
    "media_only",
    "skipAuthoringOnce",
    "skip_authoring_once",
    "authoringRevisionTransition",
    "authoring_revision_transition",
    # Claimed-worker media-style mutation. The durable target is the recovery
    # input after a crash/reclaim; commit evidence prevents an idempotent retry
    # from needlessly repeating an already-published style switch. Progress
    # heartbeats replace JSONB wholesale, so both forms must survive them.
    "target_media_style",
    "targetMediaStyle",
    "media_style_mutation_state",
    "mediaStyleMutationState",
    "media_style_mutation_committed",
    "mediaStyleMutationCommitted",
    "committed_media_style",
    "committedMediaStyle",
    "media_style_mutation_mode",
    "mediaStyleMutationMode",
    "media_style_mutation_production_revision",
    "mediaStyleMutationProductionRevision",
    "media_style_mutation_started_at",
    "mediaStyleMutationStartedAt",
    "media_style_mutation_committed_at",
    "mediaStyleMutationCommittedAt",
    "media_style_mutation_id",
    "mediaStyleMutationId",
    "media_style_mutation_journal",
    "mediaStyleMutationJournal",
    "source_media_style",
    "sourceMediaStyle",
    "media_style_mutation_rollback",
    "mediaStyleMutationRollback",
    "media_style_mutation_rolled_back_at",
    "mediaStyleMutationRolledBackAt",
)

_PIPELINE_DISPATCH_REVISION_KEYS = {
    "dispatch_revision",
    "dispatchRevision",
    "required_worker_revision",
    "requiredWorkerRevision",
}

_CLEAR_DISPATCH_REVISION_METADATA_KEY = "_clear_dispatch_revision_metadata"

# Dead-letter context a requeue always clears, on the incoming payload and on
# the stored row alike: re-queueing a job IS the act that retires its
# dead-letter state, so carrying it forward would immediately re-quarantine the
# row on the next claim.
_PIPELINE_QUEUED_CLEARED_KEYS = frozenset(
    {
        "dead_lettered",
        "dead_lettered_at",
        "dead_lettered_by",
        "prior_failure_cause",
        "failure_cause",
        "failureCause",
        "launchRecoveryBlocked",
        "launch_recovery_blocked",
    }
)

# Keys the `status == "queued"` branch must not merge forward from the stored
# row. Dispatch affinity is resolved by that branch. A recovery release keeps
# the original revision as evidence and releases its scheduling pin separately;
# a fresh dispatch does not inherit the previous execution's release marker.
_PIPELINE_QUEUED_PRESERVE_SKIP_KEYS = frozenset(
    _PIPELINE_QUEUED_CLEARED_KEYS | _PIPELINE_DISPATCH_REVISION_KEYS | {"dispatch_revision_pin_released"}
)


def _release_pipeline_revision_pin(payload: dict, existing: Any) -> None:
    """Release scheduling affinity while retaining original dispatch evidence."""
    for key in ("dispatch_revision", "dispatchRevision"):
        if isinstance(existing, dict) and existing.get(key):
            payload[key] = existing[key]
    for key in ("required_worker_revision", "requiredWorkerRevision"):
        payload.pop(key, None)
    payload["dispatch_revision_pin_released"] = True


def _row_holds_user_stop(row: Any) -> bool:
    """True when a pipeline job row is parked by a user Stop.

    Recovery writers (stuck-progress requeue, SIGTERM requeue, shutdown
    drain) used to flip these rows back to ``queued`` and, because
    ``update_pipeline_job`` defaulted ``cancel_requested=False`` on every
    queued/error/complete write, the next worker claimed them again.
    """
    if not isinstance(row, dict):
        return False
    status = str(row.get("status") or "").strip().lower()
    if status == "cancel_requested":
        return True
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    return bool(
        row.get("cancel_requested")
        or payload.get("cancelRequested")
        or payload.get("cancel_requested")
    )


def _preserve_pipeline_payload_metadata(
    existing: Any,
    payload_out: dict[str, Any],
    *,
    skip_keys: frozenset[str] = frozenset(),
) -> None:
    if not isinstance(existing, dict):
        return
    clear_dispatch_revision_metadata = bool(
        payload_out.pop(_CLEAR_DISPATCH_REVISION_METADATA_KEY, False)
    )
    if clear_dispatch_revision_metadata:
        _release_pipeline_revision_pin(payload_out, existing)
    for key in _PIPELINE_PAYLOAD_PRESERVED_KEYS:
        if key in skip_keys:
            continue
        if clear_dispatch_revision_metadata and key in _PIPELINE_DISPATCH_REVISION_KEYS:
            continue
        if key in {"worker_build_revision", "worker_build_claimed_at"} and existing.get(key):
            # Only the atomic claim RPC replaces execution attribution. A
            # generic heartbeat may still carry a previous process's payload.
            payload_out[key] = existing[key]
            continue
        if key in payload_out and not (
            key in {"worker_build_revision", "web_build_revision"}
            and payload_out[key] in (None, "")
        ):
            continue
        value = existing.get(key)
        if value is None or value == "":
            continue
        payload_out[key] = value


class _Unset:
    """Sentinel distinguishing omitted kwargs from explicit None."""

    __slots__ = ()


_UNSET = _Unset()

# Returned by ``_read_pipeline_job_payload_strict`` when the read itself
# failed, so writers can tell "no stored payload" from "could not read it".
_PAYLOAD_READ_FAILED = object()

LOGGER = logging.getLogger("persistence.pipeline_jobs")


def initial_storyatom_launch_request_id(project_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL,
                         f"morpheuswire:storyatom-initial-launch:{project_id}:atom_outline:v1"))


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class PipelineJobs(GraphSnapshots):
    @staticmethod
    def _single_rpc_row(data: Any) -> dict[str, Any] | None:
        if isinstance(data, list):
            return data[0] if data and isinstance(data[0], dict) else None
        return data if isinstance(data, dict) else None

    async def create_storyatom_launch_intent(
        self, *, project_id: str, owner_user_id: str, launch_request_id: str
    ) -> dict[str, Any] | None:
        payload = {
            "p_project_id": project_id,
            "p_owner_user_id": owner_user_id,
            "p_launch_request_id": launch_request_id,
        }
        try:
            data = await self.rpc("create_morpheuswire_storyatom_launch_intent", payload)
        except Exception as exc:
            # Two explicit clicks can both see the intent absent. The loser
            # may receive the unique-key conflict after the winner commits;
            # rerun the canonical RPC once so it compares the immutable input
            # revision and returns the winner, or its real stale-input error.
            if (getattr(exc, "database_code", None) != "23505"
                    or "storyatom_launch_idempotency_conflict" in str(exc)):
                raise
            data = await self.rpc("create_morpheuswire_storyatom_launch_intent", payload)
        return self._single_rpc_row(data)

    async def get_initial_storyatom_launch_intent(
        self, *, project_id: str, owner_user_id: str
    ) -> dict[str, Any] | None:
        """Read the existing owner command; never manufacture launch authority."""
        request_id = initial_storyatom_launch_request_id(project_id)
        rows = await self.select_rows(
            "morpheuswire_storyatom_launch_intents",
            columns="id,project_id,owner_user_id,launch_request_id,job_key,contract_version,state",
            filters={"project_id": f"eq.{project_id}", "owner_user_id": f"eq.{owner_user_id}",
                     "launch_request_id": f"eq.{request_id}", "job_key": "eq.atom_outline", "limit": "2"},
        )
        if rows == []:
            return None
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise ValueError("storyatom_launch_command_read_unconfirmed")
        row = rows[0]
        expected = {"project_id": project_id, "owner_user_id": owner_user_id,
                    "launch_request_id": request_id, "job_key": "atom_outline",
                    "contract_version": "morpheus.storyatom_launch/v1"}
        if not row.get("id") or any(row.get(key) != value for key, value in expected.items()):
            raise ValueError("storyatom_launch_command_identity_mismatch")
        try:
            uuid.UUID(row["id"])
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("storyatom_launch_command_identity_mismatch") from exc
        if row.get("state") not in {"accepted", "claimed", "invocation_authorized"}:
            raise ValueError("storyatom_launch_command_state_invalid")
        return row

    async def publish_initial_storyatom_job(
        self, *, project_id: str, owner_user_id: str, launch_request_id: str,
        intent_id: str, payload: dict[str, Any], message: str, progress: int,
        active_phase: int, owner_email: str | None = None,
        expected_authoring_revision: str | None = None,
    ) -> dict[str, Any]:
        """Atomically publish or read the existing worker-owned initial job."""
        data = await self.rpc("publish_morpheuswire_initial_storyatom_job", {
            "p_project_id": project_id,
            "p_owner_user_id": owner_user_id,
            "p_launch_request_id": launch_request_id,
            "p_intent_id": intent_id,
            "p_payload": payload,
            "p_message": message,
            "p_progress": progress,
            "p_active_phase": active_phase,
            "p_owner_email": owner_email,
            "p_expected_authoring_revision": expected_authoring_revision,
        })
        row = self._single_rpc_row(data)
        if (not isinstance(row, dict) or row.get("outcome") not in
                {"published", "replayed", "worker_owned", "blocked"}
                or (row.get("job") is not None and not isinstance(row.get("job"), dict))):
            raise ValueError("storyatom_initial_publication_unconfirmed")
        return row

    async def claim_storyatom_launch_intent(
        self,
        *,
        intent_id: str,
        project_id: str,
        job_id: str,
        worker_name: str,
        fence_token: str,
        fence_version: int,
    ) -> dict[str, Any] | None:
        data = await self.rpc(
            "claim_morpheuswire_storyatom_launch_intent",
            {
                "p_intent_id": intent_id,
                "p_project_id": project_id,
                "p_job_id": job_id,
                "p_worker_name": worker_name,
                "p_fence_token": fence_token,
                "p_fence_version": int(fence_version),
            },
        )
        return self._single_rpc_row(data)

    async def authorize_storyatom_launch_invocation(
        self,
        *,
        intent_id: str,
        project_id: str,
        job_id: str,
        worker_name: str,
        fence_token: str,
        fence_version: int,
    ) -> dict[str, Any] | None:
        data = await self.rpc(
            "authorize_morpheuswire_storyatom_invocation",
            {
                "p_intent_id": intent_id,
                "p_project_id": project_id,
                "p_job_id": job_id,
                "p_worker_name": worker_name,
                "p_fence_token": fence_token,
                "p_fence_version": int(fence_version),
            },
        )
        return self._single_rpc_row(data)

    async def claim_pipeline_job(
        self,
        worker_name: str,
        *,
        worker_origin: str | None = None,
        worker_revision: str | None = None,
        capabilities: list[str] | None = None,
    ) -> dict[str, Any] | None:
        args: dict[str, Any] = {"target_worker": worker_name}
        if worker_origin is not None:
            args["p_worker_origin"] = worker_origin
        if worker_revision is not None:
            args["p_worker_revision"] = str(worker_revision or "").strip()[:12]
        rpc_name = MORPHEUSWIRE_CLAIM_PIPELINE_JOB_RPC
        if capabilities is not None:
            if capabilities != ["operator_av_audit/v1"]:
                raise ValueError("Unknown queue worker capabilities")
            args.update(p_worker_origin=worker_origin, p_worker_revision=worker_revision,
                        p_capabilities=capabilities)
            rpc_name = "claim_morpheuswire_pipeline_job_with_capabilities"
        data = await self.rpc(rpc_name, args)
        if isinstance(data, list):
            return data[0] if data else None
        return data or None

    async def list_pipeline_jobs(
        self,
        project_id: str,
        *,
        include_terminal: bool = True,
    ) -> list[dict[str, Any]]:
        if include_terminal:
            status_filter = "in.(queued,running,complete,error,cancel_requested)"
        else:
            status_filter = "in.(queued,running)"
        return await self.select_rows(
            MORPHEUSWIRE_PIPELINE_JOBS_TABLE,
            filters={
                "project_id": f"eq.{project_id}",
                "status": status_filter,
                "order": "created_at.desc",
            },
        )

    async def get_pipeline_job(self, project_id: str, job_key: str) -> dict[str, Any] | None:
        rows = await self.select_rows(
            MORPHEUSWIRE_PIPELINE_JOBS_TABLE,
            filters={
                "project_id": f"eq.{project_id}",
                "job_key": f"eq.{job_key}",
                "limit": "1",
            },
        )
        return rows[0] if rows else None

    async def get_project_execution_fence(self, project_id: str) -> dict[str, Any] | None:
        """Return the durable project lease, including released audit state."""
        rows = await self.select_rows(
            MORPHEUSWIRE_PROJECT_EXECUTION_FENCES_TABLE,
            filters={"project_id": f"eq.{project_id}", "limit": "1"},
        )
        return rows[0] if rows else None

    async def acquire_project_prelaunch_fence(
        self,
        project_id: str,
        job_key: str,
        *,
        owner_name: str,
        ttl_seconds: int = 600,
    ) -> dict[str, Any] | None:
        response = await self.rpc(
            MORPHEUSWIRE_ACQUIRE_PRELAUNCH_FENCE_RPC,
            {
                "p_project_id": project_id,
                "p_job_key": job_key,
                "p_owner_name": owner_name,
                "p_ttl_seconds": max(30, min(int(ttl_seconds), 3600)),
            },
        )
        return response if isinstance(response, dict) and response else None

    async def release_project_prelaunch_fence(
        self,
        project_id: str,
        job_key: str,
        *,
        lease_token: str,
        fence_version: int,
    ) -> bool:
        response = await self.rpc(
            MORPHEUSWIRE_RELEASE_PRELAUNCH_FENCE_RPC,
            {
                "p_project_id": project_id,
                "p_job_key": job_key,
                "p_lease_token": lease_token,
                "p_fence_version": int(fence_version),
            },
        )
        return bool(response)

    async def heartbeat_project_prelaunch_fence(
        self,
        project_id: str,
        job_key: str,
        *,
        lease_token: str,
        fence_version: int,
        ttl_seconds: int = 600,
    ) -> bool:
        response = await self.rpc(
            MORPHEUSWIRE_HEARTBEAT_PRELAUNCH_FENCE_RPC,
            {
                "p_project_id": project_id,
                "p_job_key": job_key,
                "p_lease_token": lease_token,
                "p_fence_version": int(fence_version),
                "p_ttl_seconds": max(30, min(int(ttl_seconds), 3600)),
            },
        )
        return bool(response)

    async def transition_project_prelaunch_if_owned(
        self,
        project_id: str,
        job_key: str,
        *,
        lease_token: str,
        fence_version: int,
        status: str,
        progress: int,
        message: str,
        active_phase: int,
        target_phase: int,
        cancel_requested: bool,
        payload: dict[str, Any],
        attempt_count: int,
        next_eligible_at: str | None,
        expected_authoring_revision: str | None,
        retry_scope_revision: str | None,
    ) -> bool:
        response = await self.rpc(
            MORPHEUSWIRE_TRANSITION_PRELAUNCH_RPC,
            {
                "p_project_id": project_id,
                "p_job_key": job_key,
                "p_lease_token": lease_token,
                "p_fence_version": int(fence_version),
                "p_status": status,
                "p_progress": int(progress),
                "p_message": message,
                "p_active_phase": int(active_phase),
                "p_target_phase": int(target_phase),
                "p_cancel_requested": bool(cancel_requested),
                "p_payload": dict(payload),
                "p_attempt_count": int(attempt_count),
                "p_next_eligible_at": next_eligible_at,
                "p_expected_authoring_revision": (
                    str(expected_authoring_revision or "").strip() or None
                ),
                "p_retry_scope_revision": (
                    str(retry_scope_revision or "").strip() or None
                ),
            },
        )
        return bool(response)

    async def recover_orphaned_prelaunch(
        self,
        project_id: str,
        job_key: str,
        *,
        stale_before: str,
        message: str,
        payload: dict[str, Any],
    ) -> bool:
        response = await self.rpc(
            MORPHEUSWIRE_RECOVER_ORPHANED_PRELAUNCH_RPC,
            {
                "p_project_id": project_id,
                "p_job_key": job_key,
                "p_stale_before": stale_before,
                "p_message": message,
                "p_payload": dict(payload),
            },
        )
        return bool(response)

    async def recover_stale_pipeline_claim(
        self,
        *,
        project_id: str,
        job_key: str,
        observed_lease_token: str | None,
        observed_fence_version: int | None,
        stale_before: str,
        status: str,
        progress: int,
        message: str,
        cancel_requested: bool,
        payload: dict[str, Any],
        result: dict[str, Any] | None = None,
    ) -> bool:
        response = await self.rpc(
            MORPHEUSWIRE_RECOVER_STALE_PIPELINE_CLAIM_RPC,
            {
                "p_project_id": project_id,
                "p_job_key": job_key,
                "p_observed_lease_token": (
                    str(observed_lease_token or "").strip() or None
                ),
                "p_observed_fence_version": observed_fence_version,
                "p_stale_before": stale_before,
                "p_status": status,
                "p_progress": int(progress),
                "p_message": message,
                "p_cancel_requested": bool(cancel_requested),
                "p_payload": dict(payload),
                "p_result": result,
            },
        )
        return bool(response)

    async def find_pipeline_job_by_key(self, job_key: str) -> dict[str, Any] | None:
        rows = await self.select_rows(
            MORPHEUSWIRE_PIPELINE_JOBS_TABLE,
            filters={
                "job_key": f"eq.{job_key}",
                "limit": "1",
            },
        )
        return rows[0] if rows else None

    async def _read_pipeline_job_payload(self, project_id: str, job_key: str) -> Any:
        """Return the row's stored ``payload``, or ``None`` when unreadable.

        Payload merging is best-effort metadata preservation, never a gate on
        the write itself: a transient Supabase 5xx here must degrade to "no
        metadata carried forward" rather than fail the status transition the
        caller actually asked for. Writers that must not replace the payload
        blind use ``_read_pipeline_job_payload_strict`` instead.
        """
        existing = await self._read_pipeline_job_payload_strict(project_id, job_key)
        return None if existing is _PAYLOAD_READ_FAILED else existing

    async def _read_pipeline_job_payload_strict(self, project_id: str, job_key: str) -> Any:
        """Like ``_read_pipeline_job_payload`` but returns ``_PAYLOAD_READ_FAILED``
        when the read itself failed, so a writer can tell "the row has no
        payload" from "I could not read the payload".

        The 2-second heartbeat replaces the JSONB wholesale after merging the
        stored metadata forward; when the read failed it used to skip the
        merge and write the caller's partial snapshot, stripping
        ``economy_hold_id``, ``circuit_breaker``, attempt and retry counts and
        the spend binding -- and every later heartbeat preserved the stripped
        row (2026-09-04 Production Audit, D-3).
        """
        try:
            rows = await self.select_rows(
                MORPHEUSWIRE_PIPELINE_JOBS_TABLE,
                columns="payload",
                filters={
                    "project_id": f"eq.{project_id}",
                    "job_key": f"eq.{job_key}",
                    "limit": "1",
                },
            )
        except Exception as exc:  # noqa: BLE001 - reported to the caller as a sentinel
            LOGGER.warning(
                "pipeline_job_payload_read_failed project=%s job=%s error_type=%s",
                project_id,
                job_key,
                type(exc).__name__,
            )
            return _PAYLOAD_READ_FAILED
        return rows[0].get("payload") if rows else None

    async def _read_pipeline_job_pause_state(
        self, project_id: str, job_key: str
    ) -> dict[str, Any] | None:
        """Best-effort status/cancel/payload read for the pause-hold guard.

        Same fail-open contract as ``_read_pipeline_job_payload``: a
        transient Supabase error must not block the caller's write. The
        guard then skips the hold conversion rather than inventing a pause.
        """
        try:
            rows = await self.select_rows(
                MORPHEUSWIRE_PIPELINE_JOBS_TABLE,
                columns="status,cancel_requested,payload",
                filters={
                    "project_id": f"eq.{project_id}",
                    "job_key": f"eq.{job_key}",
                    "limit": "1",
                },
            )
        except Exception:  # noqa: bare-except-ok
            return None
        return rows[0] if rows else None

    async def update_pipeline_job(
        self,
        *,
        project_id: str,
        job_key: str,
        status: str,
        progress: int,
        message: str,
        active_phase: int | None = None,
        target_phase: int | None = None,
        cancel_requested: bool | None = None,
        payload: dict[str, Any] | None = None,
        result: dict[str, Any] | None = None,
        worker_name: str | None = None,
        owner_user_id: str | None = None,
        owner_email: str | None = None,
        attempt_count: int | None = None,
        next_eligible_at: str | None | _Unset = _UNSET,
        payload_drop_keys: frozenset[str] | None = None,
        expected_authoring_revision: str | None = None,
        retry_scope_revision: str | None = None,
        native_dispatch: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Write a job row.

        ``payload_drop_keys`` names payload keys the caller has DELIBERATELY
        removed. Without it, an operator reset is silently undone: the
        preserve pass below re-fills any key that is merely *absent* from
        ``payload`` (see `_preserve_pipeline_payload_metadata`, which skips a
        key only when it is already present), so /clear-failure and /retry
        both handed back a payload that still carried `circuit_breaker`,
        `dead_lettered` and `failure_cause`. Live on 2026-07-28: a retry on
        the deploy carrying both fixes still re-quarantined in 0.46s because
        the breaker was merged straight back in.

        ``cancel_requested`` is only written when the caller is explicit.
        Implicit ``queued`` / ``error`` / ``complete`` writes used to stamp
        ``False`` and that is how a user Stop got force-resumed: the stuck
        watchdog requeued without mentioning the flag. Resume / retry pass
        ``cancel_requested=False``. An implicit ``queued`` write over a
        paused row is converted to the terminal pause hold instead.
        """
        if native_dispatch is not None:
            if status != "queued" or cancel_requested is not False or not owner_user_id:
                raise ValueError("native_dispatch requires explicit owned queue admission")
            required = {"command_id", "approval_command_id", "approval_revision", "run_id", "run_version"}
            if set(native_dispatch) != required or not expected_authoring_revision:
                raise ValueError("native_dispatch contract is incomplete")
            receipt = await self.rpc("morpheuswire_dispatch_production_stage", {
                "p_project_id": project_id,
                "p_actor_user_id": owner_user_id,
                "p_command_id": native_dispatch["command_id"],
                "p_approval_command_id": native_dispatch["approval_command_id"],
                "p_expected_approval_revision": native_dispatch["approval_revision"],
                "p_run_id": native_dispatch["run_id"],
                "p_expected_run_version": native_dispatch["run_version"],
                "p_job_key": job_key,
                "p_authoring_revision": expected_authoring_revision,
                "p_payload": dict(payload or {}),
            })
            # Lost-ACK replay returns the current queue projection, including
            # cancellation. It never performs a second upsert or fallback.
            return receipt["currentJob"]

        payload_out: dict[str, Any] = dict(payload or {})
        drop_keys = frozenset(payload_drop_keys or frozenset())
        write_payload = payload is not None or status == "queued"
        if status == "queued":
            for key in _PIPELINE_QUEUED_CLEARED_KEYS:
                payload_out.pop(key, None)
            # Shutdown / recovery requeues set this marker so a dying deploy
            # does not leave its own build pin on the row — the replacement
            # worker (new RAILWAY_GIT_COMMIT_SHA) would otherwise never claim.
            clear_revision_pin = bool(
                payload_out.pop(_CLEAR_DISPATCH_REVISION_METADATA_KEY, False)
            )
            # Merge the surviving metadata forward exactly like every other
            # status does. This branch used to replace the payload wholesale,
            # so each requeue silently reset `circuit_breaker`, `last_claim_at`,
            # `stuckRecoveryCount` and the correlation ids for any caller that
            # built a fresh payload dict instead of copying the row's — the
            # bounded stall-recovery counter then never reached its limit and
            # the reclaim backoff restarted from zero on every requeue.
            existing_payload = await self._read_pipeline_job_payload(project_id, job_key)
            _preserve_pipeline_payload_metadata(
                existing_payload,
                payload_out,
                skip_keys=_PIPELINE_QUEUED_PRESERVE_SKIP_KEYS | drop_keys,
            )
            if clear_revision_pin:
                _release_pipeline_revision_pin(payload_out, existing_payload)
            else:
                dispatch_revision = _pipeline_payload_revision(payload_out)
                if dispatch_revision:
                    payload_out.setdefault("dispatch_revision", dispatch_revision)
                else:
                    payload_out["dispatch_revision"] = _current_service_build_revision()
        elif payload is not None:
            existing_payload = await self._read_pipeline_job_payload(project_id, job_key)
            if isinstance(existing_payload, dict):
                _preserve_pipeline_payload_metadata(
                    existing_payload, payload_out, skip_keys=drop_keys
                )
            else:
                # Same guard as update_pipeline_job_if_owned. The marker is a
                # control signal for this writer, never row data, and
                # _preserve_pipeline_payload_metadata only pops it once the
                # isinstance check passes. On a brand-new row -- or when
                # _read_pipeline_job_payload swallows a transient Supabase
                # error and returns None -- the marker would otherwise be
                # written straight into the payload JSONB.
                payload_out.pop(_CLEAR_DISPATCH_REVISION_METADATA_KEY, None)

        # Final word on a deliberate removal. The skip_keys above stop the
        # preserve pass re-adding them; this stops any other branch (or a
        # future one) sneaking them back. An operator clear must be the last
        # writer of these keys.
        for key in drop_keys:
            payload_out.pop(key, None)

        row = {
            "project_id": project_id,
            "job_key": job_key,
            "status": status,
            "progress": progress,
            "message": message,
            "active_phase": active_phase,
            "target_phase": target_phase,
            "result": result or {},
            "worker_name": worker_name,
            "claimed_by": worker_name,
            "completed_at": _utc_now() if status in {"complete", "error"} else None,
            "updated_at": _utc_now(),
        }
        if write_payload:
            row["payload"] = payload_out
        hold_user_pause = False
        if cancel_requested is not None:
            row["cancel_requested"] = bool(cancel_requested)
        elif status == "queued":
            existing_ctrl = await self._read_pipeline_job_pause_state(project_id, job_key)
            if _row_holds_user_stop(existing_ctrl):
                # Last line of defense: a recovery writer forgot to honour
                # the Stop. Do not mint a claimable queued row.
                hold_user_pause = True
                row["status"] = "error"
                row["cancel_requested"] = True
                row["completed_at"] = _utc_now()
                if not str(row.get("message") or "").strip():
                    row["message"] = "Stopped by user"
                if write_payload:
                    payload_out["cancelRequested"] = True
                    payload_out["cancel_requested"] = True
                    row["payload"] = payload_out
        if status == "queued" and not hold_user_pause:
            row["attempt_count"] = 0
            row["next_eligible_at"] = None
            row["started_at"] = None
            row["completed_at"] = None
            row["project_fence_token"] = None
            row["project_fence_version"] = None
            row["project_fence_expires_at"] = None
        if attempt_count is not None:
            row["attempt_count"] = int(attempt_count)
        if not isinstance(next_eligible_at, _Unset):
            row["next_eligible_at"] = next_eligible_at

        owner_user_id_clean = (owner_user_id or "").strip() or None
        owner_email_clean = (owner_email or "").strip() or None
        if owner_user_id_clean is None or owner_email_clean is None:
            fallback = await self._project_owner_fallback(project_id)
            if fallback:
                owner_user_id_clean = owner_user_id_clean or fallback.get("owner_user_id")
                owner_email_clean = owner_email_clean or fallback.get("owner_email")
        if owner_user_id_clean:
            row["owner_user_id"] = owner_user_id_clean
        if owner_email_clean:
            row["owner_email"] = owner_email_clean
        expected_revision_clean = str(expected_authoring_revision or "").strip()
        retry_revision_clean = str(retry_scope_revision or "").strip()
        if expected_revision_clean:
            row["expected_authoring_revision"] = expected_revision_clean
        if retry_revision_clean:
            row["retry_scope_revision"] = retry_revision_clean
        rows = await self.upsert_rows(MORPHEUSWIRE_PIPELINE_JOBS_TABLE, row, on_conflict="project_id,job_key")
        return rows[0] if rows else row

    async def update_pipeline_job_if_owned(
        self,
        *,
        project_id: str,
        job_key: str,
        worker_name: str | None,
        status: str = "running",
        progress: int | None = None,
        message: str | None = None,
        active_phase: int | None = None,
        target_phase: int | None = None,
        payload: dict[str, Any] | None = None,
        payload_drop_keys: frozenset[str] | None = None,
        project_fence_token: str | None = None,
        project_fence_version: int | None = None,
    ) -> bool:
        """Heartbeat-style update that only lands while ownership still holds.

        Unlike ``update_pipeline_job`` (an unconditional upsert that can stamp
        a row back after another actor transitioned it), this issues a
        filtered PATCH: the row must still be in ``status`` and still claimed
        by ``worker_name``. ``worker_name=None`` matches an *unclaimed* row
        (``worker_name IS NULL``) — used by recovery heartbeats on a released
        ``queued`` row. Returns ``True`` when a row matched and was updated,
        ``False`` when ownership was lost (another worker re-claimed the job,
        a repair pass re-queued it, or the row vanished). Callers must treat
        ``False`` like a cancellation and stop the local run instead of
        retrying with the unconditional writer.
        """
        row: dict[str, Any] = {"updated_at": _utc_now()}
        if progress is not None:
            row["progress"] = int(progress)
        if message is not None:
            row["message"] = message
        if active_phase is not None:
            row["active_phase"] = active_phase
        if target_phase is not None:
            row["target_phase"] = target_phase
        if payload is not None:
            payload_out = dict(payload)
            existing_payload = await self._read_pipeline_job_payload_strict(project_id, job_key)
            if existing_payload is _PAYLOAD_READ_FAILED:
                # Could not read the stored payload, so the preserve pass
                # cannot run. Writing the caller's snapshot anyway would
                # strip the hold id, breaker and retry budget from the row
                # (D-3). Leave the payload column alone for this heartbeat:
                # the lease still refreshes (updated_at), and the next tick
                # carries the payload once the read succeeds. The RPC keeps
                # the stored payload when p_payload is null.
                LOGGER.warning(
                    "pipeline_job_heartbeat_payload_skipped project=%s job=%s reason=payload_read_failed",
                    project_id,
                    job_key,
                )
            else:
                if isinstance(existing_payload, dict):
                    _preserve_pipeline_payload_metadata(
                        existing_payload,
                        payload_out,
                        skip_keys=frozenset(payload_drop_keys or ()),
                    )
                else:
                    # Still strip the clear-marker so it never lands in the row.
                    payload_out.pop(_CLEAR_DISPATCH_REVISION_METADATA_KEY, None)
                row["payload"] = payload_out
        token = str(project_fence_token or "").strip()
        if token and project_fence_version is not None:
            result = await self.rpc(
                MORPHEUSWIRE_HEARTBEAT_PIPELINE_JOB_RPC,
                {
                    "p_project_id": project_id,
                    "p_job_key": job_key,
                    "p_worker_name": str(worker_name or ""),
                    "p_lease_token": token,
                    "p_fence_version": int(project_fence_version),
                    "p_progress": int(progress) if progress is not None else None,
                    "p_message": message,
                    "p_active_phase": active_phase,
                    "p_target_phase": target_phase,
                    "p_payload": row.get("payload"),
                },
            )
            return bool(result)

        filters = {
            "project_id": f"eq.{project_id}",
            "job_key": f"eq.{job_key}",
            "status": f"eq.{status}",
            "worker_name": f"eq.{worker_name}" if worker_name else "is.null",
        }
        rows = await self.update_rows(
            MORPHEUSWIRE_PIPELINE_JOBS_TABLE,
            payload=row,
            filters=filters,
        )
        return bool(rows)

    async def _transition_unfenced_job_if_owned(
        self,
        *,
        project_id: str,
        job_key: str,
        worker_name: str | None,
        status: str,
        progress: int,
        message: str,
        active_phase: int | None = None,
        target_phase: int | None = None,
        cancel_requested: bool | None = None,
        payload: dict[str, Any] | None = None,
        result: dict[str, Any] | None = None,
        owner_user_id: str | None = None,
        owner_email: str | None = None,
        attempt_count: int | None = None,
        next_eligible_at: str | None | _Unset = _UNSET,
        payload_drop_keys: frozenset[str] | None = None,
    ) -> bool:
        """Ownership-filtered PATCH for rows without a fence token.

        The row must still be ``running`` and still claimed by ``worker_name``
        (``worker_name IS NULL`` for an unclaimed row). Returns ``False`` when
        nothing matched: another actor already transitioned the row and this
        worker's state must not be stamped over it.
        """
        now = _utc_now()
        row: dict[str, Any] = {
            "status": status,
            "progress": int(progress),
            "message": message,
            "active_phase": active_phase,
            "target_phase": target_phase,
            "result": result or {},
            "worker_name": None if status == "queued" else worker_name,
            "claimed_by": None if status == "queued" else worker_name,
            "completed_at": now if status in {"complete", "error"} else None,
            "updated_at": now,
        }
        if cancel_requested is not None:
            row["cancel_requested"] = bool(cancel_requested)
        if status == "queued":
            row["attempt_count"] = 0
            row["next_eligible_at"] = None
            row["started_at"] = None
            row["completed_at"] = None
        if attempt_count is not None:
            row["attempt_count"] = int(attempt_count)
        if not isinstance(next_eligible_at, _Unset):
            row["next_eligible_at"] = next_eligible_at
        owner_user_id_clean = (owner_user_id or "").strip()
        owner_email_clean = (owner_email or "").strip()
        if owner_user_id_clean:
            row["owner_user_id"] = owner_user_id_clean
        if owner_email_clean:
            row["owner_email"] = owner_email_clean

        if payload is not None or status == "queued":
            payload_out: dict[str, Any] = dict(payload or {})
            drop_keys = frozenset(payload_drop_keys or frozenset())
            existing_payload = await self._read_pipeline_job_payload_strict(project_id, job_key)
            if existing_payload is _PAYLOAD_READ_FAILED:
                # A terminal write must still land; the caller's payload is
                # the fullest picture available. Say so.
                LOGGER.warning(
                    "pipeline_job_transition_payload_unmerged project=%s job=%s status=%s",
                    project_id,
                    job_key,
                    status,
                )
                existing_payload = None
            if status == "queued":
                for key in _PIPELINE_QUEUED_CLEARED_KEYS:
                    payload_out.pop(key, None)
                clear_revision_pin = bool(
                    payload_out.pop(_CLEAR_DISPATCH_REVISION_METADATA_KEY, False)
                )
                _preserve_pipeline_payload_metadata(
                    existing_payload,
                    payload_out,
                    skip_keys=_PIPELINE_QUEUED_PRESERVE_SKIP_KEYS | drop_keys,
                )
                if clear_revision_pin:
                    _release_pipeline_revision_pin(payload_out, existing_payload)
                else:
                    dispatch_revision = _pipeline_payload_revision(payload_out)
                    if dispatch_revision:
                        payload_out.setdefault("dispatch_revision", dispatch_revision)
                    else:
                        payload_out["dispatch_revision"] = _current_service_build_revision()
            else:
                if isinstance(existing_payload, dict):
                    _preserve_pipeline_payload_metadata(
                        existing_payload, payload_out, skip_keys=drop_keys
                    )
                payload_out.pop(_CLEAR_DISPATCH_REVISION_METADATA_KEY, None)
            for key in drop_keys:
                payload_out.pop(key, None)
            row["payload"] = payload_out

        worker_clean = str(worker_name or "").strip()
        filters = {
            "project_id": f"eq.{project_id}",
            "job_key": f"eq.{job_key}",
            "status": "eq.running",
            "worker_name": f"eq.{worker_clean}" if worker_clean else "is.null",
        }
        rows = await self.update_rows(
            MORPHEUSWIRE_PIPELINE_JOBS_TABLE, payload=row, filters=filters
        )
        if not rows:
            LOGGER.warning(
                "pipeline_job_transition_ownership_lost project=%s job=%s status=%s worker=%s",
                project_id,
                job_key,
                status,
                worker_clean or None,
            )
        return bool(rows)

    async def transition_pipeline_job_if_owned(
        self,
        *,
        project_id: str,
        job_key: str,
        worker_name: str,
        project_fence_token: str | None,
        project_fence_version: int | None,
        status: str,
        progress: int,
        message: str,
        active_phase: int | None = None,
        target_phase: int | None = None,
        cancel_requested: bool | None = None,
        payload: dict[str, Any] | None = None,
        result: dict[str, Any] | None = None,
        attempt_count: int | None = None,
        next_eligible_at: str | None | _Unset = _UNSET,
        payload_drop_keys: frozenset[str] | None = None,
        owner_user_id: str | None = None,
        owner_email: str | None = None,
        expected_authoring_revision: str | None = None,
        retry_scope_revision: str | None = None,
    ) -> bool:
        """Atomically finish/requeue a claim and release its project lease.

        A token/version pair is required for all newly claimed rows.  The
        legacy fallback exists only for rows that predate the additive fence
        migration; it preserves rolling-deploy recovery while those rows drain.
        """
        token = str(project_fence_token or "").strip()
        if not token or project_fence_version is None:
            # Legacy (unfenced) rows: an ownership-filtered PATCH, never the
            # unconditional upsert it used to be. The upsert returned True
            # after stamping whatever state this worker held over a row
            # another actor may already have completed, cancelled or
            # settled -- a duplicate paid run or an undone Stop
            # (2026-09-04 Production Audit, D-8). Zero rows matched means the
            # row is no longer this worker's to transition.
            return await self._transition_unfenced_job_if_owned(
                project_id=project_id,
                job_key=job_key,
                worker_name=worker_name,
                status=status,
                progress=progress,
                message=message,
                active_phase=active_phase,
                target_phase=target_phase,
                cancel_requested=cancel_requested,
                payload=payload,
                result=result,
                owner_user_id=owner_user_id,
                owner_email=owner_email,
                attempt_count=attempt_count,
                next_eligible_at=next_eligible_at,
                payload_drop_keys=payload_drop_keys,
            )

        payload_out: dict[str, Any] | None = None
        if payload is not None or status == "queued":
            payload_out = dict(payload or {})
            drop_keys = frozenset(payload_drop_keys or frozenset())
            if status == "queued":
                for key in _PIPELINE_QUEUED_CLEARED_KEYS:
                    payload_out.pop(key, None)
                clear_revision_pin = bool(
                    payload_out.pop(_CLEAR_DISPATCH_REVISION_METADATA_KEY, False)
                )
                existing_payload = await self._read_pipeline_job_payload(project_id, job_key)
                _preserve_pipeline_payload_metadata(
                    existing_payload,
                    payload_out,
                    skip_keys=_PIPELINE_QUEUED_PRESERVE_SKIP_KEYS | drop_keys,
                )
                if clear_revision_pin:
                    _release_pipeline_revision_pin(payload_out, existing_payload)
                else:
                    dispatch_revision = _pipeline_payload_revision(payload_out)
                    if dispatch_revision:
                        payload_out.setdefault("dispatch_revision", dispatch_revision)
                    else:
                        payload_out["dispatch_revision"] = _current_service_build_revision()
            else:
                existing_payload = await self._read_pipeline_job_payload(project_id, job_key)
                if isinstance(existing_payload, dict):
                    _preserve_pipeline_payload_metadata(
                        existing_payload, payload_out, skip_keys=drop_keys
                    )
                payload_out.pop(_CLEAR_DISPATCH_REVISION_METADATA_KEY, None)
            for key in drop_keys:
                payload_out.pop(key, None)

        rpc_payload: dict[str, Any] = {
            "p_project_id": project_id,
            "p_job_key": job_key,
            "p_worker_name": worker_name,
            "p_lease_token": token,
            "p_fence_version": int(project_fence_version),
            "p_status": status,
            "p_progress": int(progress),
            "p_message": message,
            "p_active_phase": active_phase,
            "p_target_phase": target_phase,
            "p_cancel_requested": cancel_requested,
            "p_payload": payload_out,
            "p_result": result,
            "p_attempt_count": attempt_count,
            "p_next_eligible_at": (
                None if isinstance(next_eligible_at, _Unset) else next_eligible_at
            ),
            "p_set_next_eligible_at": not isinstance(next_eligible_at, _Unset),
            "p_expected_authoring_revision": (
                str(expected_authoring_revision or "").strip() or None
            ),
            "p_retry_scope_revision": (
                str(retry_scope_revision or "").strip() or None
            ),
        }
        publication = (payload or {}).get("checkpointPublication")
        if status == "complete" and isinstance(publication, dict):
            response = await self.rpc("morpheuswire_complete_checkpoint_publication", {
                "p_transition": rpc_payload, "p_publication": publication,
            })
            return bool(response)
        response = await self.rpc(MORPHEUSWIRE_TRANSITION_PIPELINE_JOB_RPC, rpc_payload)
        return bool(response)

    async def replan_pipeline_job_revision_if_owned(
        self,
        *,
        project_id: str,
        job_key: str,
        worker_name: str,
        project_fence_token: str,
        project_fence_version: int,
        hold_id: str | None,
        old_authoring_revision: str,
        new_authoring_revision: str,
        required_max_usd: float,
        progress: int,
        message: str,
        active_phase: int,
        target_phase: int,
        payload: dict[str, Any],
    ) -> bool:
        response = await self.rpc(
            MORPHEUSWIRE_REPLAN_PIPELINE_JOB_REVISION_RPC,
            {
                "p_project_id": project_id,
                "p_job_key": job_key,
                "p_worker_name": worker_name,
                "p_lease_token": project_fence_token,
                "p_fence_version": int(project_fence_version),
                "p_hold_id": str(hold_id or "").strip() or None,
                "p_old_authoring_revision": old_authoring_revision,
                "p_new_authoring_revision": new_authoring_revision,
                "p_required_max_usd": float(required_max_usd),
                "p_progress": int(progress),
                "p_message": message,
                "p_active_phase": int(active_phase),
                "p_target_phase": int(target_phase),
                "p_payload": dict(payload),
            },
        )
        return bool(response)

    _PROJECT_OWNER_CACHE_TTL_SECONDS = 300.0

    async def _project_owner_fallback(self, project_id: str) -> dict[str, str] | None:
        if not project_id:
            return None
        cache = getattr(self, "_project_owner_cache", None)
        if cache is None:
            cache = {}
            self._project_owner_cache = cache
        now = time.monotonic()
        cached = cache.get(project_id)
        if cached and (now - cached[0]) < self._PROJECT_OWNER_CACHE_TTL_SECONDS:
            return cached[1]
        try:
            rows = await self.select_rows(
                USER_PROJECTS_TABLE,
                columns="owner_user_id,owner_email",
                filters={"id": f"eq.{project_id}", "limit": "1"},
            )
        except Exception:  # noqa: bare-except-ok
            cache[project_id] = (now, None)
            return None
        if not rows:
            cache[project_id] = (now, None)
            return None
        row = rows[0]
        owner_uid = (row.get("owner_user_id") or "").strip() or None
        owner_email = (row.get("owner_email") or "").strip() or None
        if owner_uid is None and owner_email is None:
            cache[project_id] = (now, None)
            return None
        result = {"owner_user_id": owner_uid, "owner_email": owner_email}
        cache[project_id] = (now, result)
        return result


__all__ = [
    "PipelineJobs",
    "MORPHEUSWIRE_PIPELINE_JOBS_TABLE",
    "MORPHEUSWIRE_PROJECT_EXECUTION_FENCES_TABLE",
    "MORPHEUSWIRE_CLAIM_PIPELINE_JOB_RPC",
    "MORPHEUSWIRE_HEARTBEAT_PIPELINE_JOB_RPC",
    "MORPHEUSWIRE_TRANSITION_PIPELINE_JOB_RPC",
    "MORPHEUSWIRE_ACQUIRE_PRELAUNCH_FENCE_RPC",
    "MORPHEUSWIRE_RELEASE_PRELAUNCH_FENCE_RPC",
    "MORPHEUSWIRE_HEARTBEAT_PRELAUNCH_FENCE_RPC",
    "MORPHEUSWIRE_TRANSITION_PRELAUNCH_RPC",
    "MORPHEUSWIRE_REPLAN_PIPELINE_JOB_REVISION_RPC",
    "MORPHEUSWIRE_RECOVER_ORPHANED_PRELAUNCH_RPC",
    "MORPHEUSWIRE_RECOVER_STALE_PIPELINE_CLAIM_RPC",
    "_UNSET",
    "_Unset",
    "_current_service_build_revision",
    "_pipeline_payload_revision",
    "_preserve_pipeline_payload_metadata",
    "_PIPELINE_QUEUED_CLEARED_KEYS",
    "_PIPELINE_QUEUED_PRESERVE_SKIP_KEYS",
    "_row_holds_user_stop",
]
