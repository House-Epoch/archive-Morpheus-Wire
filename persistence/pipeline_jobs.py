from __future__ import annotations

import os
import re
import time
from datetime import datetime, timezone
from typing import Any

from persistence.graph_snapshots import GraphSnapshots
from persistence.projects import USER_PROJECTS_TABLE

MORPHEUSWIRE_PIPELINE_JOBS_TABLE = "morpheuswire_pipeline_jobs"
MORPHEUSWIRE_CLAIM_PIPELINE_JOB_RPC = "claim_morpheuswire_pipeline_job"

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


def _current_service_build_revision() -> str:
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


def _pipeline_payload_revision(payload: dict[str, Any]) -> str:
    return str(payload.get("dispatch_revision") or payload.get("dispatchRevision") or "").strip()[:12]


_PIPELINE_PAYLOAD_PRESERVED_KEYS = (
    "correlation_id",
    "correlationId",
    "dispatch_revision",
    "dispatchRevision",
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
    "economyHoldId",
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
    }
)

# Keys the `status == "queued"` branch must not merge forward from the stored
# row. On top of the cleared set, the dispatch-revision pins are re-resolved by
# that branch itself — preserving them would resurrect a dead deploy's build
# pin on exactly the rows recovery paths just stripped via
# `_clear_dispatch_revision_metadata`, leaving them permanently unclaimable.
_PIPELINE_QUEUED_PRESERVE_SKIP_KEYS = frozenset(
    _PIPELINE_QUEUED_CLEARED_KEYS | _PIPELINE_DISPATCH_REVISION_KEYS
)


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
    for key in _PIPELINE_PAYLOAD_PRESERVED_KEYS:
        if key in skip_keys:
            continue
        if clear_dispatch_revision_metadata and key in _PIPELINE_DISPATCH_REVISION_KEYS:
            continue
        if key in payload_out:
            continue
        value = existing.get(key)
        if value is None or value == "":
            continue
        payload_out[key] = value


class _Unset:
    """Sentinel distinguishing omitted kwargs from explicit None."""

    __slots__ = ()


_UNSET = _Unset()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class PipelineJobs(GraphSnapshots):
    async def claim_pipeline_job(
        self,
        worker_name: str,
        *,
        worker_origin: str | None = None,
        worker_revision: str | None = None,
    ) -> dict[str, Any] | None:
        args: dict[str, Any] = {"target_worker": worker_name}
        if worker_origin is not None:
            args["p_worker_origin"] = worker_origin
        if worker_revision is not None:
            args["p_worker_revision"] = str(worker_revision or "").strip()[:12]
        data = await self.rpc(MORPHEUSWIRE_CLAIM_PIPELINE_JOB_RPC, args)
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
        caller actually asked for.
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
        except Exception:  # noqa: bare-except-ok
            return None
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
                for key in _PIPELINE_DISPATCH_REVISION_KEYS:
                    payload_out.pop(key, None)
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
            existing_payload = await self._read_pipeline_job_payload(project_id, job_key)
            if isinstance(existing_payload, dict):
                _preserve_pipeline_payload_metadata(existing_payload, payload_out)
            else:
                # Still strip the clear-marker so it never lands in the row.
                payload_out.pop(_CLEAR_DISPATCH_REVISION_METADATA_KEY, None)
            row["payload"] = payload_out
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
    "MORPHEUSWIRE_CLAIM_PIPELINE_JOB_RPC",
    "_UNSET",
    "_Unset",
    "_current_service_build_revision",
    "_pipeline_payload_revision",
    "_preserve_pipeline_payload_metadata",
    "_PIPELINE_QUEUED_CLEARED_KEYS",
    "_PIPELINE_QUEUED_PRESERVE_SKIP_KEYS",
    "_row_holds_user_stop",
]
