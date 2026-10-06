#!/usr/bin/env python3
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import signal
import socket
import subprocess
import shutil
import sys
import threading
import time
import uuid
import hashlib
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Sequence, TypeVar

import httpx
from dotenv import load_dotenv

# Add the repo root to sys.path BEFORE importing repo-root modules. Without
# this, running `python3 workers/supabase_pipeline_worker.py` from /app puts
# only /app/workers on sys.path, and `from core.logging` raises
# ModuleNotFoundError. Previously this script was launched indirectly so the
# bug stayed hidden; bin/start-service.sh now invokes it directly in worker
# containers.
#
# Bootstrap order matters: the env-compat layer must run BEFORE any env-var
# read that resolves the canonical (MORPHEUSWIRE_*) name. Otherwise a deploy
# that sets only the canonical key would miss it on the first read and fall
# through to the default. So we:
#   1. add the repo root (computed from __file__, no env needed) to sys.path
#   2. apply the env-compat layer
#   3. read APP_ROOT via the canonical-first helper
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# The legacy env-var compat layer was retired in C.1 step 5.

APP_DIR = Path(os.getenv("MORPHEUSWIRE_APP_ROOT") or str(_REPO_ROOT)).resolve()
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from core.logging import (  # noqa: E402
    configure_logging,
    log_event as _raw_log_event,
    log_exception as _raw_log_exception,
)
from core.project_paths import default_projects_root, project_template_root  # noqa: E402
from core.correlation import (  # noqa: E402
    bind_correlation_id,
    current_correlation_id,
    install_correlation_log_filter,
    reset_correlation_id,
    trace_fields as _trace_fields,
)
from core import email_notifications  # noqa: E402
from core import gate_reminders  # noqa: E402
from web.sidecar_pipeline_jobs import default_job_complete_message  # noqa: E402
from web.sidecar_queue_jobs import job_has_user_stop  # noqa: E402
from web.workspace_api import clear_pipeline_invalidations  # noqa: E402
from core.circuit_breaker import get_breaker  # noqa: E402
from pipeline.rep_health_coordinator import (  # noqa: E402
    WORKER_HEALTH_TABLE,
    aggregate_health_signals,
    modulate_local_breaker,
    publish_health_signal,
)
from pipeline.ensemble.spec import PIPELINE_OPERATIONS  # noqa: E402
from pipeline.runtime.processes import isolated_process_kwargs, terminate_process_tree  # noqa: E402


# Pillar 1.3 — Cross-service tracing. Wrap the imported log_event /
# log_exception so every structured event emitted from this worker
# automatically carries (correlation_id, service_origin="worker",
# timestamp_utc) in its fields (and therefore in the pipeline_events JSONB
# details). This is the single choke point — no call site has to opt in.
# Callers that explicitly pass one of the three keys override the default.
def _inject_worker_trace_fields(fields: dict[str, Any]) -> dict[str, Any]:
    from datetime import datetime as _dt, timezone as _tz  # local import keeps top-of-file ordering intact
    bundle = _trace_fields()
    for key, value in bundle.items():
        if fields.get(key) in (None, "") and value:
            fields[key] = value
    if not fields.get("service_origin"):
        fields["service_origin"] = "worker"
    if not fields.get("timestamp_utc"):
        fields["timestamp_utc"] = _dt.now(_tz.utc).isoformat()
    return fields


def log_event(logger, level, event, /, **fields):  # type: ignore[no-redef]
    _raw_log_event(logger, level, event, **_inject_worker_trace_fields(dict(fields)))


def log_exception(logger, event, exc, /, *, level=logging.ERROR, **fields):  # type: ignore[no-redef]
    _raw_log_exception(
        logger,
        event,
        exc,
        level=level,
        **_inject_worker_trace_fields(dict(fields)),
    )


PROJECTS_DIR = Path(os.getenv("MORPHEUSWIRE_PROJECTS_ROOT", default_projects_root())).resolve()
POLL_INTERVAL_SECONDS = float(os.getenv("MORPHEUSWIRE_WORKER_POLL_SECONDS", "2"))
# Back off after a job raises so the same broken job can't hot-loop the
# worker. Before this, a persistently-failing job (e.g. a tree-sync race
# that leaves `onboarding_config.json` missing on disk) would be
# re-claimed every ~2s and burn the worker's Replicate/xAI budgets
# without making progress — 15 retries in 60s on the 2026‑04‑23 incident.
WORKER_FAILURE_BACKOFF_SECONDS = float(
    os.getenv("MORPHEUSWIRE_WORKER_FAILURE_BACKOFF_SECONDS") or "10"
)
# How many times to retry the terminal `update_pipeline_job(status=error)`
# write when Supabase is transiently 5xx-ing. If the error-status write
# silently fails, the claim RPC can re-issue the same job, producing the
# exact retry loop we're guarding against.
WORKER_ERROR_MARK_RETRIES = int(
    os.getenv("MORPHEUSWIRE_WORKER_ERROR_MARK_RETRIES") or "3"
)
# Give owned work time to finish under its existing leases before cancellation.
# railway.json allows an additional interval for queue and Storage flushing.
WORKER_SHUTDOWN_FINISH_TIMEOUT_SECONDS = 600.0
# Upper bound on how long the graceful-shutdown drain may run before we
# stop waiting and let the process exit. Railway sends SIGTERM on every
# rolling deploy and follows with SIGKILL after a short grace window, so
# the proactive in-flight requeue must finish well inside it. Kept small:
# the drain only issues one PATCH per in-flight job (<= MAX_CONCURRENT_JOBS).
WORKER_SHUTDOWN_DRAIN_TIMEOUT_SECONDS = max(
    1.0,
    float(os.getenv("MORPHEUSWIRE_WORKER_SHUTDOWN_DRAIN_TIMEOUT_SECONDS") or "15"),
)
# How long the run body waits for an in-progress user Stop (terminate, tree
# sync, terminal transition, hold settlement) to finish before cancelling the
# watcher that is applying it. Long enough for a checkpoint sync; bounded so
# a wedged Supabase PATCH cannot pin the slot.
WORKER_USER_STOP_FINALIZE_TIMEOUT_SECONDS = max(
    5.0,
    float(os.getenv("MORPHEUSWIRE_WORKER_USER_STOP_FINALIZE_TIMEOUT_SECONDS") or "120"),
)
WORKER_SUPABASE_TRANSIENT_RETRIES = max(
    1,
    int(os.getenv("MORPHEUSWIRE_WORKER_SUPABASE_TRANSIENT_RETRIES") or "3"),
)
WORKER_SUPABASE_TRANSIENT_BASE_DELAY_SECONDS = max(
    0.0,
    float(os.getenv("MORPHEUSWIRE_WORKER_SUPABASE_TRANSIENT_BASE_DELAY_SECONDS") or "1"),
)
WORKER_SUPABASE_TRANSIENT_MAX_DELAY_SECONDS = max(
    0.0,
    float(os.getenv("MORPHEUSWIRE_WORKER_SUPABASE_TRANSIENT_MAX_DELAY_SECONDS") or "15"),
)
# Push partial work to Supabase Storage on this cadence so a worker crash never
# loses more than ~30s of generated assets. The previous behaviour (sync only
# on terminal status) meant a crash mid-phase 3 forced regeneration of every
# already-finished cast/location image because the next claim hydrated from
# the last successful sync, not from in-flight progress.
MID_PHASE_SYNC_INTERVAL_SECONDS = float(
    os.getenv("MORPHEUSWIRE_WORKER_SYNC_INTERVAL_SECONDS") or "30"
)
# Cap the size of completedItems we keep in payload so the JSONB row stays
# under Supabase's 1 MiB row limit on long projects (hundreds of frames).
MAX_COMPLETED_ITEMS = int(os.getenv("MORPHEUSWIRE_WORKER_CHECKPOINT_HISTORY") or "200")
IMPROVEMENT_POLICY_VERSION = "improvement-v1"


def _parse_int_set_csv(raw: str, *, default: set[int]) -> set[int]:
    values: set[int] = set()
    for part in str(raw or "").split(","):
        text = part.strip()
        if not text:
            continue
        try:
            values.add(int(text))
        except ValueError:
            continue
    return values or set(default)


# In-process job concurrency. The claim RPC uses FOR UPDATE SKIP LOCKED so
# multiple concurrent claims can't double-claim the same row, which means
# a single worker container can safely dispatch N jobs in parallel. Cap
# sized for Railway's default worker plan + upstream Replicate/xAI QPS;
# raise when moving to bigger containers, lower when chasing rate-limit
# 429s. Each in-flight job spawns a pipeline/orchestrator.py subprocess so RAM
# and CPU scale linearly.
MAX_CONCURRENT_JOBS = max(1, int(os.getenv("MORPHEUSWIRE_WORKER_MAX_CONCURRENT_JOBS") or "4"))
STALE_RUNNING_REQUEUE_SECONDS = max(
    0.0,
    float(os.getenv("MORPHEUSWIRE_WORKER_STALE_RUNNING_REQUEUE_SECONDS") or "600"),
)
STALE_RUNNING_REPAIR_INTERVAL_SECONDS = max(
    10.0,
    float(os.getenv("MORPHEUSWIRE_WORKER_STALE_RUNNING_REPAIR_INTERVAL_SECONDS") or "60"),
)
STALE_RUNNING_REPAIR_LIMIT = max(
    1,
    int(os.getenv("MORPHEUSWIRE_WORKER_STALE_RUNNING_REPAIR_LIMIT") or "3"),
)
# Finalize `cancel_requested` rows that no live worker is draining.
# `cancel_requested` is a request addressed to a worker, not a terminal
# status: the owning worker polls the flag, stops its subprocess and writes
# status='error' + cancel_requested=True. If the row was never claimed (or its
# worker died mid-cancel) nothing performs that transition — the claim RPC
# filters `cancel_requested = false`, `repair_stale_running_jobs` skips the
# flag, and the (project_id, job_key) primary key then blocks that job key
# from being re-enqueued for the project. Kept well above the mid-run cancel
# poll cadence so a genuinely in-flight cancel is never stolen.
CANCEL_REQUESTED_FINALIZE_SECONDS = max(
    0.0,
    float(os.getenv("MORPHEUSWIRE_WORKER_CANCEL_REQUESTED_FINALIZE_SECONDS") or "300"),
)
CANCEL_REQUESTED_REPAIR_LIMIT = max(
    1,
    int(os.getenv("MORPHEUSWIRE_WORKER_CANCEL_REQUESTED_REPAIR_LIMIT") or "5"),
)
ORPHANED_PRELAUNCH_REPAIR_SECONDS = max(
    300.0,
    float(os.getenv("MORPHEUSWIRE_ORPHANED_PRELAUNCH_REPAIR_SECONDS") or "900"),
)
# generating_* + error, no live claim. Catch-up only runs when Studio opens
# the project, so these rows stay parked until a human polls. The worker
# requeues a bounded set of timing-fence failures after a cooldown.
ORPHANED_GENERATING_REPAIR_SECONDS = max(
    120.0,
    float(os.getenv("MORPHEUSWIRE_ORPHANED_GENERATING_REPAIR_SECONDS") or "600"),
)
ORPHANED_GENERATING_REPAIR_LIMIT = max(
    1,
    int(os.getenv("MORPHEUSWIRE_ORPHANED_GENERATING_REPAIR_LIMIT") or "3"),
)
ORPHANED_GENERATING_MAX_REPAIRS = max(
    0,
    int(os.getenv("MORPHEUSWIRE_ORPHANED_GENERATING_MAX_REPAIRS") or "2"),
)
_ORPHANED_GENERATING_REPAIR_CAUSES = frozenset(
    {
        "worker_prerequisite_incomplete",
        "waiting_for_story_atom",
        "storyatom_package_incomplete",
        "authoring_revision_mismatch",
        "provider_transient",
        "phase_6_composite_blockers",
    }
)
# Unclaimable-queue diagnostic. dev and prod share one Supabase project and
# rows are routed purely by `payload.worker_origin` (untagged defaults to
# `deploy-hermetic-v2` in both the claim RPC and here), so a railway-dev worker
# sitting next to hundreds of deploy-tagged rows claims nothing and says
# nothing: no error, no release event, no log line. These knobs drive a purely
# observational sweep that names the reason out loud. It rides the
# stale-running repair cadence rather than the poll loop, and is rate-limited
# on top of that so an idle worker emits at most one line per interval.
UNCLAIMABLE_QUEUE_REPORT_INTERVAL_SECONDS = max(
    0.0,
    float(os.getenv("MORPHEUSWIRE_WORKER_UNCLAIMABLE_QUEUE_REPORT_INTERVAL_SECONDS") or "300"),
)
# Only complain once this worker has genuinely been starved. A worker that just
# finished a job and is between claims is not stalled.
UNCLAIMABLE_QUEUE_IDLE_SECONDS = max(
    0.0,
    float(os.getenv("MORPHEUSWIRE_WORKER_UNCLAIMABLE_QUEUE_IDLE_SECONDS") or "120"),
)
# Bounded read: this is a diagnostic, not a scheduler input. The counts only
# need to be directionally right, never exact.
UNCLAIMABLE_QUEUE_REPORT_LIMIT = max(
    1,
    int(os.getenv("MORPHEUSWIRE_WORKER_UNCLAIMABLE_QUEUE_REPORT_LIMIT") or "200"),
)
# Cadence for restating a blocked-claim prerequisite (missing generation
# credentials, local-dev claim guard). Startup logs it once; a worker that has
# been silently idle for hours needs to keep saying why.
CLAIM_PREREQUISITE_REPORT_INTERVAL_SECONDS = max(
    0.0,
    float(os.getenv("MORPHEUSWIRE_WORKER_CLAIM_PREREQUISITE_REPORT_INTERVAL_SECONDS") or "300"),
)
# The worker is the outer circuit breaker. Keep its default beyond Story Atom's
# 1,206 s subprocess timeout so the child can finish its bounded two-provider
# transport tree, persist its checkpoint, and report a classified failure
# itself. A heartbeat proves process liveness, not semantic progress, so the
# child boundary is deliberately much shorter than this last-resort watchdog.
# Phase 5 has a separate, longer window because stage 4 has been measured at
# ~51 min on a real film before still rendering begins.
# Override with MORPHEUSWIRE_WORKER_STUCK_PROGRESS_REQUEUE_SECONDS_PHASE5.
STUCK_PROGRESS_REQUEUE_SECONDS = max(
    0.0,
    float(os.getenv("MORPHEUSWIRE_WORKER_STUCK_PROGRESS_REQUEUE_SECONDS") or "3900"),
)
STUCK_PROGRESS_REQUEUE_SECONDS_PHASE5 = max(
    0.0,
    float(
        os.getenv("MORPHEUSWIRE_WORKER_STUCK_PROGRESS_REQUEUE_SECONDS_PHASE5")
        or os.getenv("MORPHEUSWIRE_WORKER_STUCK_PROGRESS_REQUEUE_SECONDS")
        or "7200"
    ),
)
STUCK_PROGRESS_PHASES = _parse_int_set_csv(
    os.getenv("MORPHEUSWIRE_WORKER_STUCK_PROGRESS_PHASES") or "1,2,3,4,5,6",
    default={1, 2, 3, 4, 5, 6},
)
STUCK_PROGRESS_RECOVERY_LIMIT = max(
    0,
    int(os.getenv("MORPHEUSWIRE_WORKER_STUCK_PROGRESS_RECOVERY_LIMIT") or "2"),
)
STUCK_PROGRESS_REQUEUE_DELAY_SECONDS = max(
    10.0,
    float(os.getenv("MORPHEUSWIRE_WORKER_STUCK_PROGRESS_REQUEUE_DELAY_SECONDS") or "30"),
)
ARTIFACT_PROGRESS_PROBE_INTERVAL_SECONDS = max(
    1.0,
    float(os.getenv("MORPHEUSWIRE_WORKER_ARTIFACT_PROGRESS_PROBE_INTERVAL_SECONDS") or "5"),
)


def _build_worker_name() -> str:
    """Always return a per-pod-unique worker identity.

    Production deploys may set ``MORPHEUSWIRE_WORKER_NAME`` to a friendly value
    (e.g. ``worker``) shared by every replica. A non-unique name defeats the
    fresh-worker liveness check in :func:`repair_stale_running_jobs`: when a
    pod dies mid-recovery the watchdog sees another live pod sharing the same
    name and skips requeue, so the row stays ``running`` forever. Unless the
    operator-supplied name already carries a ``:`` qualifier we always append
    a Railway replica id (when present), the hostname, and the pid so each
    pod's identity is globally unique within the cluster.
    """
    base = (os.getenv("MORPHEUSWIRE_WORKER_NAME") or "").strip()
    if base and ":" in base:
        return base
    if not base:
        base = "worker"
    suffix_parts: list[str] = []
    replica = (os.getenv("RAILWAY_REPLICA_ID") or "").strip()
    if replica:
        suffix_parts.append(replica[:8])
    try:
        host = socket.gethostname()
    except Exception:  # pragma: no cover - hostile container fs  # noqa: bare-except-ok
        host = ""
    if host:
        suffix_parts.append(host)
    suffix_parts.append(str(os.getpid()))
    return f"{base}:{':'.join(suffix_parts)}"


WORKER_NAME = _build_worker_name()
REP_HEALTH_ENABLED = os.getenv("MORPHEUSWIRE_REP_HEALTH_ENABLE", "1").strip().lower() not in {"0", "false", "no", "off"}
REP_HEALTH_PUBLISH_INTERVAL_SECONDS = float(os.getenv("MORPHEUSWIRE_REP_HEALTH_PUBLISH_INTERVAL_S", "5"))
_REPLICATE_BREAKER = get_breaker(
    "replicate.predictions",
    failure_threshold=10,
    window_seconds=60.0,
    open_seconds=30.0,
)
def _get_xai_breaker():
    """The process-wide singleton the LLM client guards its chat calls with.

    Resolved from the registry at each publish rather than pinned at import
    so the health row always reflects the breaker instance actually taking
    traffic (registry is keyed by name; tunables mirror
    pipeline/llm/xai_client.py and only apply on first creation). Lets the
    health publisher surface LLM-provider degradation as a
    service_name='xai' row in worker_health_signals.
    """
    return get_breaker(
        "xai.chat",
        failure_threshold=10,
        window_seconds=60.0,
        open_seconds=30.0,
    )

# Breaker semantics for the service_name='worker' heartbeat row, derived
# from the claim loop's own liveness (_WORKER_RUNTIME_STATUS, defined next
# to the health server below). The heartbeat used to publish
# _REPLICATE_BREAKER as a "worker-level breaker proxy", so a worker wedged
# on Supabase (claims and queue-stat selects failing) still reported
# breaker_state='closed' as long as Replicate itself was healthy. Track the
# claim loop's own Supabase outcomes and derive the published state instead.
_WORKER_RUNTIME_OPEN_AFTER_FAILURES = max(
    1, int(os.getenv("MORPHEUSWIRE_WORKER_RUNTIME_OPEN_AFTER_FAILURES") or "3")
)
# A claim loop that hasn't ticked in this long is wedged even if nothing
# raised (e.g. an await that never returns). Publishing usually stops too
# when that happens — the stale-row threshold catches it — but any publish
# driven from elsewhere must not report 'closed' for a stalled loop.
_WORKER_RUNTIME_STALL_SECONDS = max(60.0, POLL_INTERVAL_SECONDS * 10)


def _note_claim_loop_tick() -> None:
    _WORKER_RUNTIME_STATUS["last_loop_tick"] = time.monotonic()


def _note_worker_supabase_ok() -> None:
    _WORKER_RUNTIME_STATUS["consecutive_supabase_failures"] = 0


def _note_worker_supabase_failure() -> None:
    _WORKER_RUNTIME_STATUS["consecutive_supabase_failures"] = (
        int(_WORKER_RUNTIME_STATUS.get("consecutive_supabase_failures") or 0) + 1
    )


async def _dispatch_worker_alert(level: str, alert_type: str, **fields: Any) -> None:
    """Send one operator alert; never raise, never block the claim loop.

    The worker produced log lines only until 2026-09-04: a quarantine, a
    dead-letter or an hour of Supabase loss told nobody (Production Audit,
    O-3). Delivery is deduped per (level, type) inside core.alerts.
    """
    try:
        from core.alerts import dispatch_alert

        await asyncio.wait_for(
            dispatch_alert(level, alert_type, source="worker", worker=WORKER_NAME, **fields),
            timeout=6.0,
        )
    except Exception as exc:  # noqa: BLE001 - alerting is best-effort by design
        LOGGER.debug("worker_alert_dispatch_failed alert_type=%s error=%s", alert_type, exc)


def _worker_runtime_breaker_state(now: float | None = None) -> str:
    """Map claim-loop liveness onto breaker semantics for the heartbeat row.

    closed    — loop ticking, last Supabase operation succeeded.
    half_open — loop ticking but the most recent Supabase operation(s)
                failed (below the open threshold): degraded, self-healing.
    open      — consecutive Supabase failures reached the threshold, or
                the loop itself stopped ticking.
    """
    now = time.monotonic() if now is None else now
    last_tick = _WORKER_RUNTIME_STATUS.get("last_loop_tick")
    if last_tick is not None and (now - float(last_tick)) > _WORKER_RUNTIME_STALL_SECONDS:
        return "open"
    failures = int(_WORKER_RUNTIME_STATUS.get("consecutive_supabase_failures") or 0)
    if failures >= _WORKER_RUNTIME_OPEN_AFTER_FAILURES:
        return "open"
    if failures > 0:
        return "half_open"
    return "closed"


class _WorkerRuntimeBreakerProxy:
    """Duck-typed stand-in for CircuitBreaker in publish_health_signal.

    The coordinator only reads ``.state`` (rep_health_coordinator's
    _breaker_state), so this proxy derives it from _WORKER_RUNTIME_STATUS
    at publish time rather than from any downstream provider's breaker.
    """

    name = "worker.runtime"

    @property
    def state(self) -> str:
        return _worker_runtime_breaker_state()


_WORKER_RUNTIME_BREAKER = _WorkerRuntimeBreakerProxy()
from persistence.worker_origin import (  # noqa: E402
    PROD_WORKER_ORIGIN_ALIASES as DEPLOY_WORKER_ORIGIN_ALIASES,
    normalize_job_worker_origin,
    resolve_worker_origin as _resolve_shared_worker_origin,
)

WORKER_ORIGIN = _resolve_shared_worker_origin()
from persistence.pipeline_jobs import (  # noqa: E402
    _current_service_build_revision as _resolve_service_build_revision,
)

# Git SHAs only — shared helper rejects Railway deployment IDs that would
# pin queue jobs to a single service and block the peer from claiming.
WORKER_BUILD_REVISION = _resolve_service_build_revision()
LOGGER = configure_logging("morpheuswire-worker")
_T = TypeVar("_T")
_TRANSIENT_SUPABASE_STATUS_CODES = {500, 502, 503, 504, 520, 521, 522, 523, 524}
_TRANSIENT_SUPABASE_STATUS_RE = re.compile(
    r"(?:status(?:\scode)?\s*[=:]\s*|->\s*|http\s+|cloudflare\s+)?"
    r"(500|502|503|504|520|521|522|523|524)\b",
    re.IGNORECASE,
)

# Pillar 1.3 — Cross-service tracing. Prefix every stdout line emitted from
# this worker with [cid=<uuid>] while a job is active, so an operator who
# found a truncated pipeline_events row in the UI can `grep <id>` the Railway
# worker stdout log and reconstruct the full trace. No-op while idle (empty
# ContextVar passes through unchanged). See docs/01-architecture/Observability.md §1.3.
install_correlation_log_filter(logging.getLogger())

from persistence import get_persistence_client
from persistence.pipeline_jobs import MORPHEUSWIRE_PIPELINE_JOBS_TABLE
from persistence.runtime import install_pipeline_event_sink


def _require_env(name: str) -> None:
    """Abort startup if a required environment variable is absent or empty."""
    if not str(os.getenv(name) or "").strip():
        log_event(LOGGER, logging.CRITICAL, "required_env_missing", missing_var=name)
        sys.exit(1)


def _env_flag(name: str) -> bool:
    return str(os.getenv(name) or "").strip().lower() in {"1", "true", "yes", "on"}


_HOSTED_WORKER_ENV_MARKERS = (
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


def _queue_claim_block_reason() -> str | None:
    # Origin stamps isolate laptop vs Railway jobs. Do not disable claiming
    # just because the process is local; that was a second workflow.
    if _env_flag("MORPHEUSWIRE_DENY_QUEUE_CLAIMS"):
        return "queue_claims_explicitly_denied"
    return None


def _claim_prerequisite_blockers() -> list[str]:
    """Name every reason this worker will refuse to claim queue rows.

    Both poll-loop guards below (`_local_queue_claims_blocked` and the
    Replicate/xAI credential check) simply `continue`, so a worker missing one
    env var produces log output byte-for-byte identical to a healthy worker
    watching an empty queue. Returning the specific blockers lets the loop say
    so out loud on a timer instead of going quiet forever. Purely descriptive —
    the guards themselves stay exactly as strict as they were.
    """
    blockers: list[str] = []
    block_reason = _queue_claim_block_reason()
    if block_reason:
        blockers.append(block_reason)
    if not str(os.getenv("REPLICATE_API_TOKEN") or "").strip():
        blockers.append("replicate_api_token_missing")
    if not str(os.getenv("XAI_API_KEY") or "").strip():
        blockers.append("xai_api_key_missing")
    return blockers


def _local_queue_claims_blocked() -> bool:
    """True only when the operator set MORPHEUSWIRE_DENY_QUEUE_CLAIMS.

    Laptop vs hosted isolation is ``MORPHEUSWIRE_WORKER_ORIGIN`` (local-dev
    vs railway-prod), not a second claim-disabled workflow.
    """
    return _queue_claim_block_reason() is not None


def _parse_utc_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _queue_heartbeat_stats(
    rows: list[dict[str, Any]],
    *,
    now: datetime,
    slots_active: int,
) -> dict[str, Any]:
    queued_rows = [row for row in rows if str(row.get("status") or "").lower() == "queued"]
    runnable_rows: list[dict[str, Any]] = []
    backoff_count = 0
    wait_seconds: list[float] = []
    for row in queued_rows:
        next_eligible = _parse_utc_datetime(row.get("next_eligible_at"))
        if next_eligible is not None and next_eligible > now:
            backoff_count += 1
        else:
            runnable_rows.append(row)
        created_or_updated = _parse_utc_datetime(row.get("created_at")) or _parse_utc_datetime(row.get("updated_at"))
        if created_or_updated is not None:
            wait_seconds.append(max(0.0, (now - created_or_updated).total_seconds()))

    slots_free = max(0, MAX_CONCURRENT_JOBS - max(0, int(slots_active or 0)))
    runnable_depth = len(runnable_rows)
    avg_wait = sum(wait_seconds) / len(wait_seconds) if wait_seconds else 0.0
    # This is an intentionally rough queue-health gauge. It gives the Admin
    # Console a directional ETA without treating DB polling as a scheduler.
    eta_slots = max(0, runnable_depth - slots_free)
    eta_seconds = (eta_slots / max(1, MAX_CONCURRENT_JOBS)) * max(POLL_INTERVAL_SECONDS, 1.0)
    return {
        "slots_active": max(0, int(slots_active or 0)),
        "slots_free": slots_free,
        "slots_backoff": backoff_count,
        "queue_depth": len(queued_rows),
        "avg_wait_seconds": round(avg_wait, 2),
        "eta_seconds": round(eta_seconds, 2),
        "heartbeat_metadata": {
            "worker_origin": WORKER_ORIGIN,
            "worker_revision": WORKER_BUILD_REVISION,
            "runnable_queue_depth": runnable_depth,
        },
    }


def _job_worker_origin(job: dict[str, Any]) -> str:
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    return normalize_job_worker_origin(
        payload.get("worker_origin") or payload.get("workerOrigin")
    )


_RECOVERY_REVISION_PAYLOAD_KEYS = (
    "dispatch_revision",
    "dispatchRevision",
    "required_worker_revision",
    "requiredWorkerRevision",
)


def _clear_dispatch_revision_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    """Release scheduling affinity without erasing original dispatch evidence.

    The claim RPC recognizes the release marker independently of the retained
    revision, so a healthy replacement worker can reclaim a dead deployment's job.
    """
    for key in _RECOVERY_REVISION_PAYLOAD_KEYS:
        if key not in {"dispatch_revision", "dispatchRevision"}:
            payload.pop(key, None)
    payload["dispatch_revision_pin_released"] = True
    return payload


def _job_matches_worker_origin(job: dict[str, Any]) -> bool:
    if WORKER_ORIGIN in DEPLOY_WORKER_ORIGIN_ALIASES:
        return _job_worker_origin(job) in DEPLOY_WORKER_ORIGIN_ALIASES
    return _job_worker_origin(job) == WORKER_ORIGIN


def _normalise_revision(value: Any) -> str:
    return str(value or "").strip()[:12]


def _job_dispatch_revision(job: dict[str, Any]) -> str:
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    return _normalise_revision(payload.get("dispatch_revision") or payload.get("dispatchRevision"))


def _job_matches_worker_revision(job: dict[str, Any]) -> bool:
    """Return whether a claimed row targets this worker build revision.

    Fresh web enqueues stamp payload.dispatch_revision from the service build.
    During rolling deploys or accidental local inline workers, an older
    process can still poll the same origin lane. If both sides have a concrete
    build revision, refuse to run mismatched rows and release them for the
    current worker instead of executing stale code.
    """
    dispatch_revision = _job_dispatch_revision(job)
    worker_revision = _normalise_revision(WORKER_BUILD_REVISION)
    payload = job.get("payload") or {}
    if payload.get("dispatch_revision_pin_released"):
        return True
    if (payload.get("worker_claim_kind") in {"stale_running", "stale_queued_revision"}
            and payload.get("worker_build_revision") == worker_revision
            and job.get("worker_name") == WORKER_NAME):
        return True
    if not dispatch_revision or dispatch_revision == "dev":
        return True
    if not worker_revision or worker_revision == "dev":
        return True
    return dispatch_revision == worker_revision


async def _fresh_worker_names(persistence, *, stale_seconds: float) -> set[str]:
    cutoff = datetime.fromtimestamp(
        datetime.now(timezone.utc).timestamp() - max(stale_seconds, 1.0),
        timezone.utc,
    ).isoformat()
    try:
        rows = await persistence.select_rows(
            WORKER_HEALTH_TABLE,
            columns="worker_name,updated_at",
            filters={
                "service_name": "eq.worker",
                "updated_at": f"gte.{cutoff}",
                "limit": "200",
            },
        )
    except Exception as exc:  # pragma: no cover - best-effort repair guard
        log_exception(
            LOGGER,
            "stale_running_fresh_worker_lookup_failed",
            exc,
            level=logging.WARNING,
            worker_name=WORKER_NAME,
        )
        return set()
    return {str(row.get("worker_name") or "").strip() for row in rows if row.get("worker_name")}


def _missing_optional_pipeline_columns(exc: BaseException) -> bool:
    """Return true for an older queue schema missing additive fence columns."""
    detail = str(exc).lower()
    return "42703" in detail and any(
        column in detail
        for column in (
            "project_fence_token",
            "project_fence_version",
            "expected_authoring_revision",
            "retry_scope_revision",
        )
    )


async def _select_pipeline_rows_compat(
    persistence: Any,
    *,
    columns: str,
    legacy_columns: str,
    filters: dict[str, str],
) -> list[dict[str, Any]]:
    """Read queue rows across rolling schema deploys without disabling repair.

    Fence/revision columns are additive.  A worker may start before PostgREST
    sees the migration (or while an older origin is draining).  Retry once
    with the legacy projection only for the precise undefined-column shape;
    all network/auth/permission failures remain fail-closed.
    """
    try:
        return await persistence.select_rows(
            MORPHEUSWIRE_PIPELINE_JOBS_TABLE,
            columns=columns,
            filters=filters,
        )
    except Exception as exc:
        if not _missing_optional_pipeline_columns(exc):
            raise
        log_event(
            LOGGER,
            logging.WARNING,
            "pipeline_schema_compat_projection",
            missing_optional_columns=True,
        )
        return await persistence.select_rows(
            MORPHEUSWIRE_PIPELINE_JOBS_TABLE,
            columns=legacy_columns,
            filters=filters,
        )


async def repair_stale_running_jobs(persistence) -> int:
    """Requeue orphaned running rows whose claiming worker stopped heartbeating.

    This is a checkpoint repair path, not a phase timeout. A long-running job
    can keep running indefinitely as long as its worker process continues to
    publish heartbeats and update the job row. Rows are requeued only when the
    job heartbeat is stale and the worker that claimed it is no longer fresh.
    The next claim hydrates the project tree and resumes from existing
    checkpointed assets instead of looping on a dead `running` row.
    """
    if STALE_RUNNING_REQUEUE_SECONDS <= 0:
        return 0
    now = datetime.now(timezone.utc)
    cutoff = datetime.fromtimestamp(
        now.timestamp() - STALE_RUNNING_REQUEUE_SECONDS,
        timezone.utc,
    ).isoformat()
    try:
        rows = await _select_pipeline_rows_compat(
            persistence,
            columns=(
                "project_id,job_key,status,progress,message,active_phase,target_phase,"
                "payload,updated_at,attempt_count,worker_name,claimed_by,cancel_requested,"
                "owner_user_id,owner_email,project_fence_token,project_fence_version"
            ),
            legacy_columns=(
                "project_id,job_key,status,progress,message,active_phase,target_phase,"
                "payload,updated_at,attempt_count,worker_name,claimed_by,cancel_requested,"
                "owner_user_id,owner_email"
            ),
            filters={
                "status": "eq.running",
                "updated_at": f"lt.{cutoff}",
                "order": "updated_at.asc",
                "limit": str(max(STALE_RUNNING_REPAIR_LIMIT * 3, STALE_RUNNING_REPAIR_LIMIT)),
            },
        )
    except Exception as exc:  # pragma: no cover - best-effort queue hygiene
        log_exception(
            LOGGER,
            "stale_running_lookup_failed",
            exc,
            level=logging.WARNING,
            worker_name=WORKER_NAME,
        )
        return 0

    rows = [row for row in rows if _job_matches_worker_origin(row)]
    if not rows:
        return 0
    fresh_names = await _fresh_worker_names(
        persistence,
        stale_seconds=max(90.0, STALE_RUNNING_REQUEUE_SECONDS / 2),
    )
    repaired = 0
    now_iso = now.isoformat()
    for row in rows:
        if repaired >= STALE_RUNNING_REPAIR_LIMIT:
            break
        payload = dict(row.get("payload") or {}) if isinstance(row.get("payload"), dict) else {}
        if payload.get("dead_lettered"):
            continue
        if bool(row.get("cancel_requested")):
            continue
        project_id = str(row.get("project_id") or "").strip()
        job_key = str(row.get("job_key") or "").strip()
        if not project_id or not job_key:
            continue
        prior_worker = (
            str(row.get("worker_name") or "").strip()
            or str(row.get("claimed_by") or "").strip()
            or str(payload.get("last_worker_host") or "").strip()
            or str(payload.get("workerName") or "").strip()
        )
        updated_at = _parse_utc_datetime(row.get("updated_at"))
        stale_age_seconds = int((now - updated_at).total_seconds()) if updated_at else None
        if prior_worker and prior_worker in fresh_names:
            # Process-level heartbeats alone must not protect a wedged claim.
            # Live Orchid E2E (2026-08-21): video_generation stayed running at
            # progress 0 with a stale job updated_at while the claiming worker
            # process still published worker_health heartbeats during a hung
            # hydrate/preflight window. Job-row lease staleness is authoritative.
            log_event(
                LOGGER,
                logging.WARNING,
                "stale_running_requeue_despite_fresh_worker",
                project_id=project_id,
                job_key=job_key,
                prior_worker=prior_worker,
                stale_age_seconds=stale_age_seconds,
                reason="job_lease_stale_without_job_heartbeat",
            )
            repair_payload_reason = "running_without_job_heartbeat"
        else:
            repair_payload_reason = "running_without_worker_heartbeat"
        # Race mitigation: re-read the row before updating to verify it's
        # still stale. A concurrent claim may have flipped it to running
        # with a fresh worker between our read and update. This check FAILS
        # CLOSED: if the verification read errors (often the very Supabase
        # flakiness that makes rows look stale in the first place) we skip
        # repairing this job this cycle instead of flipping a possibly-live
        # running row back to queued.
        try:
            fresh_rows = await _select_pipeline_rows_compat(
                persistence,
                columns=(
                    "status,updated_at,worker_name,claimed_by,project_fence_token,"
                    "project_fence_version"
                ),
                legacy_columns="status,updated_at,worker_name,claimed_by",
                filters={
                    "project_id": f"eq.{project_id}",
                    "job_key": f"eq.{job_key}",
                    "limit": "1",
                },
            )
        except Exception as verify_exc:
            log_exception(
                LOGGER,
                "stale_running_lookup_failed",
                verify_exc,
                level=logging.WARNING,
                project_id=project_id,
                job_key=job_key,
                stage="verify_reread",
                worker_name=WORKER_NAME,
            )
            continue  # fail-closed: skip this job this cycle
        if not fresh_rows:
            # Row vanished between the listing and the re-read (project
            # deleted/purged). Repairing would upsert it back into existence.
            continue
        fresh = fresh_rows[0]
        if str(fresh.get("status") or "").strip().lower() != "running":
            continue
        fresh_updated = _parse_utc_datetime(fresh.get("updated_at"))
        if fresh_updated and (now - fresh_updated).total_seconds() < STALE_RUNNING_REQUEUE_SECONDS:
            continue
        # Do not skip merely because the claiming worker process is still
        # heartbeating — the job row itself is past the lease cutoff.
        repair_payload = _clear_dispatch_revision_metadata(dict(payload))
        repair_payload.update(
            {
                "worker_origin": (
                    repair_payload.get("worker_origin")
                    or repair_payload.get("workerOrigin")
                    or WORKER_ORIGIN
                ),
                "stale_requeued_at": now_iso,
                "stale_requeued_by": WORKER_NAME,
                "stale_prior_worker_name": prior_worker or None,
                "stale_prior_updated_at": row.get("updated_at"),
                "stale_age_seconds": stale_age_seconds,
                "stale_requeue_reason": repair_payload_reason,
                "rehydrate_hint": "Next claim will rehydrate saved project state and resume missing checkpoint work.",
            }
        )
        try:
            recover_stale = getattr(
                persistence, "recover_stale_pipeline_claim", None
            )
            fresh_token, fresh_version = _job_fence_binding(fresh)
            if callable(recover_stale) and fresh_token and fresh_version is not None:
                recovered = await recover_stale(
                    project_id=project_id,
                    job_key=job_key,
                    observed_lease_token=fresh_token,
                    observed_fence_version=fresh_version,
                    stale_before=cutoff,
                    status="queued",
                    progress=int(row.get("progress") or 0),
                    message="Recovered stale worker claim; queued to hydrate checkpoints and resume.",
                    cancel_requested=False,
                    payload=repair_payload,
                    result=(
                        dict(row.get("result") or {})
                        if isinstance(row.get("result"), dict)
                        else None
                    ),
                )
                if not recovered:
                    continue
            else:
                await _transition_claimed_job(
                    persistence,
                    fresh,
                    project_id=project_id,
                    job_key=job_key,
                    status="queued",
                    progress=int(row.get("progress") or 0),
                    message="Recovered stale worker claim; queued to hydrate checkpoints and resume.",
                    active_phase=int(row.get("active_phase") or row.get("target_phase") or 0) or None,
                    target_phase=int(row.get("target_phase") or 0) or None,
                    payload=repair_payload,
                    owner_user_id=str(row.get("owner_user_id") or "").strip() or None,
                    owner_email=str(row.get("owner_email") or "").strip() or None,
                )
            with suppress(Exception):
                await persistence.append_pipeline_event(
                    project_id=project_id,
                    event="worker_job_stale_requeued",
                    level="warning",
                    job_key=job_key,
                    message="Recovered stale running queue row after worker heartbeat went missing.",
                    details={
                        "prior_worker_name": prior_worker or None,
                        "prior_updated_at": row.get("updated_at"),
                        "stale_age_seconds": stale_age_seconds,
                        "worker_origin": repair_payload.get("worker_origin"),
                    },
                )
            repaired += 1
            log_event(
                LOGGER,
                logging.WARNING,
                "worker_job_stale_requeued",
                project_id=project_id,
                job_key=job_key,
                prior_worker_name=prior_worker or None,
                stale_age_seconds=stale_age_seconds,
                worker_name=WORKER_NAME,
            )
        except Exception as exc:  # pragma: no cover - best-effort repair
            log_exception(
                LOGGER,
                "stale_running_requeue_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
                job_key=job_key,
                worker_name=WORKER_NAME,
            )
    return repaired


def report_claim_prerequisites_if_due(
    last_report: float,
    *,
    now: float | None = None,
) -> float:
    """Restate, on a timer, why this worker is not claiming anything.

    The startup ``worker_start_misconfigured`` /
    ``worker_local_queue_claims_blocked`` lines scroll off a live Railway log
    tail within minutes of a deploy, and the poll-loop guards then sleep in
    complete silence — a worker with no ``REPLICATE_API_TOKEN`` produces output
    indistinguishable from a healthy worker watching an empty queue. Restating
    the blockers periodically is the whole point; rate-limiting keeps an idle
    misconfigured worker from filling the log.

    Returns the ``last_report`` monotonic stamp to carry into the next call,
    unchanged when nothing was emitted.
    """
    if CLAIM_PREREQUISITE_REPORT_INTERVAL_SECONDS <= 0:
        return last_report
    blockers = _claim_prerequisite_blockers()
    if not blockers:
        return last_report
    now = time.monotonic() if now is None else now
    if now - last_report < CLAIM_PREREQUISITE_REPORT_INTERVAL_SECONDS:
        return last_report
    log_event(
        LOGGER,
        logging.WARNING,
        "worker_claim_prerequisites_missing",
        worker_name=WORKER_NAME,
        worker_origin=WORKER_ORIGIN,
        worker_revision=WORKER_BUILD_REVISION,
        blockers=blockers,
        message=(
            "Worker is polling but will not claim any queue row: "
            + ", ".join(blockers)
            + ". Health stays up; set the missing configuration to resume claiming."
        ),
    )
    return now


def _queued_row_claimable_by_revision(row: dict[str, Any]) -> bool:
    """Mirror the claim RPC's ``strict_queued`` revision predicate.

    Deliberately NOT :func:`_job_matches_worker_revision`. That one answers a
    different question -- "may this worker EXECUTE a row it already holds?" --
    and answers yes whenever either side reads ``dev``, because refusing to run
    is worse than running slightly stale code. The RPC's CLAIM filter is
    asymmetric: a row with no concrete pin is claimable by anyone, but a pinned
    row is claimable only by a worker with a concrete, equal revision. A
    ``dev`` worker can never take a pinned row.

    Reusing the permissive predicate made the classifier report a pinned row as
    claimable and stay silent -- precisely the dead-deploy pin the diagnostic
    was written to surface, so it was blind in its own target case.
    """
    row_revision = _job_dispatch_revision(row) or "dev"
    worker_revision = _normalise_revision(WORKER_BUILD_REVISION) or "dev"
    if row_revision == "dev":
        return True
    return worker_revision != "dev" and row_revision == worker_revision


def _classify_unclaimable_queued_row(row: dict[str, Any], *, now: datetime) -> str | None:
    """Name why *this* worker can never claim a ``status='queued'`` row.

    Returns ``None`` when the row is claimable — a sibling pod winning the race
    is normal and is not a fault. Order matters: origin and revision are
    structural (no amount of waiting fixes them, the row is addressed to
    another service) so they outrank the transient backoff window.
    """
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    if not _job_matches_worker_origin(row):
        return "worker_origin_mismatch"
    if not _queued_row_claimable_by_revision(row):
        return "worker_revision_mismatch"
    if payload.get("dead_lettered"):
        return "dead_lettered"
    if bool(row.get("cancel_requested")):
        return "cancel_requested"
    # Mirror the RPC exactly: its own cap, and the COLUMN it actually reads.
    # Using WORKER_MAX_ATTEMPTS here meant an operator who raised
    # MORPHEUSWIRE_WORKER_MAX_ATTEMPTS to 10 would see rows at 5..9 attempts
    # classified as claimable while the database refused to hand them over --
    # the diagnostic going quiet again precisely when it was needed.
    # Empty payload on purpose: the RPC never consults the JSONB counter, so
    # neither may this. _read_attempt_count still gives us the coercion.
    if _read_attempt_count({}, column_value=row.get("attempt_count")) >= CLAIM_RPC_MAX_ATTEMPTS:
        return "attempt_cap_exhausted"
    next_eligible = _parse_utc_datetime(row.get("next_eligible_at"))
    if next_eligible is not None and next_eligible > now:
        return "backoff_next_eligible_at"
    return None


async def report_unclaimable_queued_jobs(
    persistence,
    *,
    idle_seconds: float,
    now: datetime | None = None,
) -> dict[str, int]:
    """Log one WARNING naming the queued rows this worker cannot claim.

    The silent-stall shape this exists for: dev and prod share one Supabase
    project, rows are routed only by ``payload.worker_origin``, and an untagged
    row defaults to ``deploy-hermetic-v2`` in both the claim RPC and
    :func:`_job_worker_origin`. A ``railway-dev`` worker therefore polls a queue
    full of rows it can never be handed and emits nothing at all — no error, no
    release event, no log line — while an operator watches jobs sit at
    ``queued`` forever. Same for a dispatch-revision pin left by a dead deploy.

    Observability only: this never claims, never writes, and never widens the
    claim filters. ``idle_seconds`` is how long this worker has gone without a
    successful claim; below :data:`UNCLAIMABLE_QUEUE_IDLE_SECONDS` we say
    nothing, because a worker between jobs is not starved. The caller owns the
    emit cadence (it rides the stale-running repair timer), and the read is a
    single bounded, indexed ``status=eq.queued`` page — not a per-poll scan.

    Returns the per-reason counts so callers and tests can assert on them.
    """
    if idle_seconds < UNCLAIMABLE_QUEUE_IDLE_SECONDS:
        return {}
    now = now or datetime.now(timezone.utc)
    try:
        rows = await _select_pipeline_rows_compat(
            persistence,
            columns=(
                "project_id,job_key,payload,attempt_count,next_eligible_at,"
                "cancel_requested,updated_at"
            ),
            # This diagnostic projection contains no additive fence columns,
            # so its rolling-schema fallback is intentionally identical. The
            # explicit value keeps the compatibility reader total instead of
            # disabling all unclaimable-queue diagnostics with TypeError.
            legacy_columns=(
                "project_id,job_key,payload,attempt_count,next_eligible_at,"
                "cancel_requested,updated_at"
            ),
            filters={
                "status": "eq.queued",
                "order": "updated_at.asc",
                "limit": str(UNCLAIMABLE_QUEUE_REPORT_LIMIT),
            },
        )
    except Exception as exc:  # pragma: no cover - diagnostics are best-effort
        log_exception(
            LOGGER,
            "worker_unclaimable_queue_lookup_failed",
            exc,
            level=logging.WARNING,
            worker_name=WORKER_NAME,
        )
        return {}

    counts: dict[str, int] = {}
    examples: dict[str, str] = {}
    claimable = 0
    for row in rows or []:
        reason = _classify_unclaimable_queued_row(row, now=now)
        if reason is None:
            claimable += 1
            continue
        counts[reason] = counts.get(reason, 0) + 1
        job_key = str(row.get("job_key") or "").strip()
        if job_key:
            examples.setdefault(reason, job_key)
    if not counts:
        return {}

    log_event(
        LOGGER,
        logging.WARNING,
        "worker_queue_unclaimable_rows",
        worker_name=WORKER_NAME,
        worker_origin=WORKER_ORIGIN,
        worker_revision=WORKER_BUILD_REVISION,
        idle_seconds=int(idle_seconds),
        unclaimable_queued=sum(counts.values()),
        claimable_queued=claimable,
        sampled_rows=len(rows or []),
        reasons=counts,
        example_job_keys=examples,
        message=(
            "Queued rows exist that this worker cannot claim; it has claimed "
            "nothing for "
            f"{int(idle_seconds)}s. Reasons: "
            + ", ".join(f"{reason}={count}" for reason, count in sorted(counts.items()))
            + ". worker_origin_mismatch means the rows are addressed to another "
            "service lane (dev and prod share one Supabase project) — retag "
            "payload.worker_origin or point this worker at the right origin."
        ),
    )
    return counts


async def repair_wedged_cancel_requested_jobs(persistence) -> int:
    """Finalize `cancel_requested` rows that no live worker is draining.

    A cancel lands on the row as `status='cancel_requested'` +
    `cancel_requested=true`, and the owning worker is expected to observe the
    flag, stop its subprocess and write the terminal shape
    (`status='error'` + `cancel_requested=true`). When nobody owns the row —
    it was cancelled before any claim, or the claiming worker died mid-cancel
    — that transition never happens and the row is unrecoverable: the claim
    RPC filters `cancel_requested = false`, `repair_stale_running_jobs` skips
    the flag, `/retry` and `/cancel` both 409, and the (project_id, job_key)
    primary key blocks re-enqueue of that job key for the project.

    The listing gate (``CANCEL_REQUESTED_FINALIZE_SECONDS``, 300s) is the
    drain window. A stale row is finalized even if that worker name is still
    heartbeating idle. Each row is re-read before writing so a worker that
    finalized between the listing and the write is not stomped.
    """
    if CANCEL_REQUESTED_FINALIZE_SECONDS <= 0:
        return 0
    now = datetime.now(timezone.utc)
    cutoff = datetime.fromtimestamp(
        now.timestamp() - CANCEL_REQUESTED_FINALIZE_SECONDS,
        timezone.utc,
    ).isoformat()
    try:
        rows = await _select_pipeline_rows_compat(
            persistence,
            columns=(
                "project_id,job_key,status,progress,message,active_phase,target_phase,"
                "payload,result,updated_at,attempt_count,worker_name,claimed_by,"
                "cancel_requested,owner_user_id,owner_email,project_fence_token,"
                "project_fence_version"
            ),
            legacy_columns=(
                "project_id,job_key,status,progress,message,active_phase,target_phase,"
                "payload,result,updated_at,attempt_count,worker_name,claimed_by,"
                "cancel_requested,owner_user_id,owner_email"
            ),
            filters={
                "status": "eq.cancel_requested",
                "updated_at": f"lt.{cutoff}",
                "order": "updated_at.asc",
                "limit": str(max(CANCEL_REQUESTED_REPAIR_LIMIT * 3, CANCEL_REQUESTED_REPAIR_LIMIT)),
            },
        )
    except Exception as exc:  # pragma: no cover - best-effort queue hygiene
        log_exception(
            LOGGER,
            "wedged_cancel_lookup_failed",
            exc,
            level=logging.WARNING,
            worker_name=WORKER_NAME,
        )
        return 0

    rows = [row for row in rows if _job_matches_worker_origin(row)]
    if not rows:
        return 0
    repaired = 0
    now_iso = now.isoformat()
    for row in rows:
        if repaired >= CANCEL_REQUESTED_REPAIR_LIMIT:
            break
        project_id = str(row.get("project_id") or "").strip()
        job_key = str(row.get("job_key") or "").strip()
        if not project_id or not job_key:
            continue
        payload = dict(row.get("payload") or {}) if isinstance(row.get("payload"), dict) else {}
        prior_worker = (
            str(row.get("worker_name") or "").strip()
            or str(row.get("claimed_by") or "").strip()
            or str(payload.get("last_worker_host") or "").strip()
            or str(payload.get("workerName") or "").strip()
        )
        updated_at = _parse_utc_datetime(row.get("updated_at"))
        wedged_age_seconds = int((now - updated_at).total_seconds()) if updated_at else None
        # Same fail-closed re-read as the stale-running repair: a worker may
        # have finalized (or re-claimed) the row between the listing and now,
        # and a verification read that errors is treated as "leave it alone"
        # rather than as permission to overwrite.
        try:
            fresh_rows = await _select_pipeline_rows_compat(
                persistence,
                columns=(
                    "status,updated_at,worker_name,claimed_by,project_fence_token,"
                    "project_fence_version"
                ),
                legacy_columns="status,updated_at,worker_name,claimed_by",
                filters={
                    "project_id": f"eq.{project_id}",
                    "job_key": f"eq.{job_key}",
                    "limit": "1",
                },
            )
        except Exception as verify_exc:
            log_exception(
                LOGGER,
                "wedged_cancel_lookup_failed",
                verify_exc,
                level=logging.WARNING,
                project_id=project_id,
                job_key=job_key,
                stage="verify_reread",
                worker_name=WORKER_NAME,
            )
            continue  # fail-closed: skip this job this cycle
        if not fresh_rows:
            # Row vanished between the listing and the re-read (project
            # deleted/purged). Finalizing would upsert it back into existence.
            continue
        fresh = fresh_rows[0]
        if str(fresh.get("status") or "").strip().lower() != "cancel_requested":
            continue
        fresh_updated = _parse_utc_datetime(fresh.get("updated_at"))
        if fresh_updated and (now - fresh_updated).total_seconds() < CANCEL_REQUESTED_FINALIZE_SECONDS:
            continue
        # Drop the build pin so the operator's follow-up /retry (or a fresh
        # catch-up enqueue) is claimable by whatever worker revision is live.
        finalize_payload = _clear_dispatch_revision_metadata(dict(payload))
        finalize_payload.update(
            {
                "cancelRequested": True,
                "cancel_finalized_at": now_iso,
                "cancel_finalized_by": WORKER_NAME,
                "cancel_finalized_reason": "cancel_requested_without_worker_heartbeat",
                "cancel_prior_worker_name": prior_worker or None,
                "cancel_prior_updated_at": row.get("updated_at"),
                "cancel_wedged_age_seconds": wedged_age_seconds,
            }
        )
        if (
            job_key in _MEDIA_STYLE_MUTATION_JOBS
            and str(payload.get("media_style_mutation_state") or "")
            == "hold_release_recovery"
        ):
            hold_id = str(payload.get("economy_hold_id") or "").strip()
            if hold_id:
                try:
                    from core.economy_settlement import (
                        release_hold as _economy_release_hold,
                    )

                    released = await _economy_release_hold(
                        hold_id,
                        f"{project_id}:{job_key}",
                        expected_authoring_revision=(
                            _job_expected_authoring_revision(row) or None
                        ),
                    )
                except Exception as release_exc:  # noqa: BLE001 - retain recovery row
                    log_exception(
                        LOGGER,
                        "wedged_media_style_hold_release_failed",
                        release_exc,
                        level=logging.WARNING,
                        project_id=project_id,
                        job_key=job_key,
                        hold_id=hold_id,
                    )
                    continue
                if not released:
                    continue
                finalize_payload.update(
                    {
                        "media_style_mutation_state": "cancelled",
                        "mediaStyleMutationState": "cancelled",
                        "media_style_hold_released": True,
                        "mediaStyleHoldReleased": True,
                    }
                )
        # Settle the credit hold before the row goes terminal. The sweeper
        # used to finalize every wedged cancel to `error` without touching
        # `economy_hold_id`, so each one kept its credits at 'held' forever
        # (2026-09-04 Production Audit, D-21 / D-3). Charge only durable
        # output, release the rest; failures are logged and recorded on the
        # row so a later reconciliation can find them.
        sweeper_hold_id = str(payload.get("economy_hold_id") or "").strip()
        if (
            sweeper_hold_id
            and str(payload.get("media_style_mutation_state") or "") != "hold_release_recovery"
        ):
            await _settle_cancelled_job_hold(
                sweeper_hold_id,
                project_id,
                job_key,
                None,
                expected_authoring_revision=_job_expected_authoring_revision(row) or "",
            )
            finalize_payload["cancel_hold_settlement_attempted_by"] = WORKER_NAME
            finalize_payload["cancel_hold_settlement_attempted_at"] = now_iso
        try:
            recover_stale = getattr(
                persistence, "recover_stale_pipeline_claim", None
            )
            fresh_token, fresh_version = _job_fence_binding(fresh)
            if callable(recover_stale) and fresh_token and fresh_version is not None:
                recovered = await recover_stale(
                    project_id=project_id,
                    job_key=job_key,
                    observed_lease_token=fresh_token,
                    observed_fence_version=fresh_version,
                    stale_before=cutoff,
                    status="error",
                    progress=int(row.get("progress") or 0),
                    message=str(row.get("message") or "").strip() or "Stopped by user",
                    cancel_requested=True,
                    payload=finalize_payload,
                    result=(
                        dict(row.get("result") or {})
                        if isinstance(row.get("result"), dict)
                        else {}
                    ),
                )
                if not recovered:
                    continue
            else:
                await _transition_claimed_job(
                    persistence,
                    fresh,
                    project_id=project_id,
                    job_key=job_key,
                    status="error",
                    progress=int(row.get("progress") or 0),
                    message=str(row.get("message") or "").strip() or "Stopped by user",
                    active_phase=int(row.get("active_phase") or row.get("target_phase") or 0) or None,
                    target_phase=int(row.get("target_phase") or 0) or None,
                    cancel_requested=True,
                    payload=finalize_payload,
                    result=dict(row.get("result") or {}) if isinstance(row.get("result"), dict) else {},
                    owner_user_id=str(row.get("owner_user_id") or "").strip() or None,
                    owner_email=str(row.get("owner_email") or "").strip() or None,
                )
            with suppress(Exception):
                await persistence.append_pipeline_event(
                    project_id=project_id,
                    event="worker_job_cancel_finalized",
                    level="warning",
                    job_key=job_key,
                    message="Finalized a cancel_requested queue row that no live worker was draining.",
                    details={
                        "prior_worker_name": prior_worker or None,
                        "prior_updated_at": row.get("updated_at"),
                        "wedged_age_seconds": wedged_age_seconds,
                        "worker_origin": finalize_payload.get("worker_origin")
                        or finalize_payload.get("workerOrigin")
                        or WORKER_ORIGIN,
                    },
                )
            repaired += 1
            log_event(
                LOGGER,
                logging.WARNING,
                "worker_job_cancel_finalized",
                project_id=project_id,
                job_key=job_key,
                prior_worker_name=prior_worker or None,
                wedged_age_seconds=wedged_age_seconds,
                worker_name=WORKER_NAME,
            )
        except Exception as exc:  # pragma: no cover - best-effort repair
            log_exception(
                LOGGER,
                "wedged_cancel_finalize_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
                job_key=job_key,
                worker_name=WORKER_NAME,
            )
    return repaired


async def repair_orphaned_prelaunch_jobs(persistence: Any) -> int:
    """Fail a lost sidecar prelaunch instead of silently skipping it.

    Claim SQL excludes ``prelaunch_pending`` rows. If the sidecar restarts,
    this durable repair waits past the lease window, atomically verifies no
    live prelaunch fence exists, and makes the row explicitly retryable.
    """
    stale_before = datetime.fromtimestamp(
        datetime.now(timezone.utc).timestamp() - ORPHANED_PRELAUNCH_REPAIR_SECONDS,
        timezone.utc,
    ).isoformat()
    try:
        rows = await _select_pipeline_rows_compat(
            persistence,
            columns=(
                "project_id,job_key,status,payload,updated_at,owner_user_id,"
                "owner_email,expected_authoring_revision,retry_scope_revision"
            ),
            legacy_columns=(
                "project_id,job_key,status,payload,updated_at,owner_user_id,owner_email"
            ),
            filters={
                "status": "eq.queued",
                "updated_at": f"lt.{stale_before}",
                "order": "updated_at.asc",
                "limit": str(STALE_RUNNING_REPAIR_LIMIT * 3),
            },
        )
    except Exception as exc:  # pragma: no cover - best-effort repair
        log_exception(
            LOGGER,
            "orphaned_prelaunch_lookup_failed",
            exc,
            level=logging.WARNING,
        )
        return 0
    recover = getattr(persistence, "recover_orphaned_prelaunch", None)
    if not callable(recover):
        return 0
    repaired = 0
    for row in rows:
        queue_data = (
            dict(row.get("payload") or {})
            if isinstance(row.get("payload"), dict)
            else {}
        )
        if not bool(
            queue_data.get("prelaunch_pending")
            or queue_data.get("prelaunchPending")
        ):
            continue
        project_id = str(row.get("project_id") or "").strip()
        job_key = str(row.get("job_key") or "").strip()
        if not project_id or not job_key:
            continue
        repaired_payload = dict(queue_data)
        repaired_payload.update(
            {
                "prelaunchPending": False,
                "prelaunch_pending": False,
                "failure_cause": "prelaunch_orphaned",
                "replanRequired": True,
                "resolutionAction": "retry_prelaunch",
                "prelaunch_orphaned_at": _utc_iso(),
                "prelaunch_orphaned_by": WORKER_NAME,
            }
        )
        recovered = await recover(
            project_id,
            job_key,
            stale_before=stale_before,
            message=(
                "Prelaunch was interrupted by a sidecar restart; retry to apply "
                "the review updates before execution."
            ),
            payload=repaired_payload,
        )
        if not recovered:
            continue
        hold_id = str(queue_data.get("economy_hold_id") or "").strip()
        if hold_id:
            try:
                from core.economy_settlement import release_hold

                await release_hold(
                    hold_id,
                    f"{project_id}:{job_key}",
                    expected_authoring_revision=(
                        _job_expected_authoring_revision(row) or None
                    ),
                )
            except Exception as exc:  # noqa: BLE001 - row is safely terminal
                log_exception(
                    LOGGER,
                    "orphaned_prelaunch_hold_release_failed",
                    exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    job_key=job_key,
                )
        repaired += 1
        if repaired >= STALE_RUNNING_REPAIR_LIMIT:
            break
    return repaired


def _orphaned_generating_repair_cause(row: dict[str, Any]) -> str | None:
    payload = dict(row.get("payload") or {}) if isinstance(row.get("payload"), dict) else {}
    cause = str(payload.get("failure_cause") or "").strip().lower()
    message = str(row.get("message") or "").lower()
    if cause in _ORPHANED_GENERATING_REPAIR_CAUSES:
        return cause
    for token in _ORPHANED_GENERATING_REPAIR_CAUSES:
        if token in message:
            return token
    return None


def _orphaned_generating_row_is_repairable(row: dict[str, Any], *, now: datetime) -> bool:
    """True when an error row can resume without a human poll."""
    if str(row.get("status") or "").strip().lower() != "error":
        return False
    if bool(row.get("cancel_requested")):
        return False
    payload = dict(row.get("payload") or {}) if isinstance(row.get("payload"), dict) else {}
    if payload.get("dead_lettered") or payload.get("gate_contradiction"):
        return False
    message = str(row.get("message") or "")
    if "stopped by user" in message.lower():
        return False
    cause = _orphaned_generating_repair_cause(row)
    if cause is None:
        return False
    if cause == "provider_transient":
        from core.replicate_retry_window import replicate_retry_window_allows_requeue

        return replicate_retry_window_allows_requeue(row, now=now)
    try:
        repairs = int(payload.get("orphanGeneratingRepairCount") or 0)
    except (TypeError, ValueError):
        repairs = 0
    if repairs >= ORPHANED_GENERATING_MAX_REPAIRS:
        return False
    try:
        attempts = int(row.get("attempt_count") or 0)
    except (TypeError, ValueError):
        attempts = 0
    if attempts >= 4:
        return False
    updated_at = _parse_utc_datetime(row.get("updated_at"))
    if updated_at is None:
        return False
    return (now - updated_at).total_seconds() >= ORPHANED_GENERATING_REPAIR_SECONDS


async def repair_orphaned_generating_jobs(persistence: Any) -> int:
    """Requeue timing-fence errors that left a project on generating_*.

    Catch-up only runs when Studio opens the workspace. A ``waiting_for_story_atom``
    or ``worker_prerequisite_incomplete`` row therefore parks forever if nobody
    polls. This sweeper requeues a bounded, cooled-down set so the next claim
    can resume from checkpoints.
    """
    if ORPHANED_GENERATING_REPAIR_SECONDS <= 0 or ORPHANED_GENERATING_MAX_REPAIRS <= 0:
        return 0
    now = datetime.now(timezone.utc)
    try:
        project_rows = await persistence.select_rows(
            "user_projects",
            columns="id,status,updated_at",
            filters={
                "status": "like.generating_*",
                "order": "updated_at.desc",
                "limit": str(max(ORPHANED_GENERATING_REPAIR_LIMIT * 12, 36)),
            },
        )
    except Exception as exc:  # pragma: no cover - best-effort queue hygiene
        log_exception(
            LOGGER,
            "orphaned_generating_project_lookup_failed",
            exc,
            level=logging.WARNING,
            worker_name=WORKER_NAME,
        )
        return 0
    generating_ids = {
        str(row.get("id") or "").strip()
        for row in project_rows or []
        if str(row.get("id") or "").strip()
        and str(row.get("status") or "").startswith("generating_")
    }
    if not generating_ids:
        return 0
    try:
        rows = await persistence.select_rows(
            MORPHEUSWIRE_PIPELINE_JOBS_TABLE,
            columns=(
                "project_id,job_key,status,progress,message,payload,updated_at,"
                "attempt_count,cancel_requested,target_phase,active_phase,"
                "owner_user_id,owner_email"
            ),
            filters={
                "project_id": "in.(" + ",".join(sorted(generating_ids)) + ")",
                "status": "eq.error",
                "order": "updated_at.desc",
                "limit": str(max(len(generating_ids) * 4, 24)),
            },
        )
    except Exception as exc:  # pragma: no cover - best-effort queue hygiene
        log_exception(
            LOGGER,
            "orphaned_generating_lookup_failed",
            exc,
            level=logging.WARNING,
            worker_name=WORKER_NAME,
        )
        return 0

    latest_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        project_id = str(row.get("project_id") or "").strip()
        job_key = str(row.get("job_key") or "").strip()
        if not project_id or not job_key or (project_id, job_key) in latest_by_key:
            continue
        latest_by_key[(project_id, job_key)] = row
    candidates = [
        row
        for row in latest_by_key.values()
        if _job_matches_worker_origin(row)
        and _orphaned_generating_row_is_repairable(row, now=now)
    ]
    if not candidates:
        return 0

    repaired = 0
    now_iso = now.isoformat()
    for row in candidates:
        if repaired >= ORPHANED_GENERATING_REPAIR_LIMIT:
            break
        project_id = str(row.get("project_id") or "").strip()
        job_key = str(row.get("job_key") or "").strip()
        if not project_id or not job_key or project_id not in generating_ids:
            continue
        try:
            live_rows = await persistence.select_rows(
                MORPHEUSWIRE_PIPELINE_JOBS_TABLE,
                columns="project_id,job_key,status",
                filters={
                    "project_id": f"eq.{project_id}",
                    "job_key": f"eq.{job_key}",
                    "status": "in.(queued,running,idle)",
                    "limit": "1",
                },
            )
        except Exception:
            continue
        if live_rows:
            continue
        payload = dict(row.get("payload") or {}) if isinstance(row.get("payload"), dict) else {}
        repair_cause = _orphaned_generating_repair_cause(row)
        try:
            repair_count = int(payload.get("orphanGeneratingRepairCount") or 0) + 1
        except (TypeError, ValueError):
            repair_count = 1
        repair_payload = _clear_dispatch_revision_metadata(payload)
        # The row is terminal and the same job key has no live claim.  The
        # next fenced claim may therefore reconcile/release an item lease left
        # by the interrupted attempt without waiting out the generic TTL.
        repair_payload["recoverInterruptedMediaReservations"] = True
        if repair_cause == "provider_transient":
            repair_payload.update(
                {
                    "orphan_generating_requeued_at": now_iso,
                    "orphan_generating_requeued_by": WORKER_NAME,
                    "orphan_generating_repair_cause": repair_cause,
                    "rehydrate_hint": (
                        "Next claim will resume leftover reference packages "
                        "from checkpoints after a provider high-demand pause."
                    ),
                }
            )
            requeue_message = (
                "Retrying leftover references after a provider high-demand pause."
            )
            requeue_event_message = (
                "Requeued leftover reference packages after a Replicate "
                "high-demand pause."
            )
        else:
            if repair_cause in {
                "waiting_for_story_atom",
                "storyatom_package_incomplete",
                "authoring_revision_mismatch",
                "phase_6_composite_blockers",
            } and int(row.get("target_phase") or 0) in {5, 6}:
                # Route through the normal authored-contract plan. Phase 5
                # repackages authored pictures before rendering frames; phase
                # 6 repairs the 1:1 video contract before rendering clips.
                # Never carry a targeted-media flag across this boundary.
                for key in (
                    "retryTargets",
                    "retry_targets",
                    "mediaOnly",
                    "media_only",
                    "skipAuthoringOnce",
                    "skip_authoring_once",
                ):
                    repair_payload.pop(key, None)
                target_phase = int(row.get("target_phase") or 0)
                repair_payload.update(
                    {
                        # update_pipeline_job merges JSON payloads in Postgres;
                        # omission cannot clear a prior true/list value.
                        "retryTargets": [],
                        "retry_targets": [],
                        "mediaOnly": False,
                        "media_only": False,
                        "skipAuthoringOnce": False,
                        "skip_authoring_once": False,
                        f"phase{target_phase}RecoveryRoute": "authoring_contract_then_media",
                        "resolutionAction": "reauthor_then_retry_media",
                    }
                )
            repair_payload.update(
                {
                    "orphanGeneratingRepairCount": repair_count,
                    "orphan_generating_requeued_at": now_iso,
                    "orphan_generating_requeued_by": WORKER_NAME,
                    "orphan_generating_repair_cause": repair_cause,
                    "rehydrate_hint": (
                        "Next claim will rehydrate saved project state and resume "
                        "missing checkpoint work."
                    ),
                }
            )
            requeue_message = (
                "Recovered a stalled timing fence; queued to hydrate "
                "checkpoints and resume."
            )
            requeue_event_message = (
                "Requeued a generating_* project whose timing-fence error had no live claim."
            )
        try:
            await persistence.update_pipeline_job(
                project_id=project_id,
                job_key=job_key,
                status="queued",
                progress=int(row.get("progress") or 0),
                message=requeue_message,
                active_phase=int(row.get("active_phase") or row.get("target_phase") or 0)
                or None,
                target_phase=int(row.get("target_phase") or 0) or None,
                cancel_requested=False,
                payload=repair_payload,
                owner_user_id=str(row.get("owner_user_id") or "").strip() or None,
                owner_email=str(row.get("owner_email") or "").strip() or None,
            )
        except Exception as exc:  # pragma: no cover - best-effort repair
            log_exception(
                LOGGER,
                "orphaned_generating_requeue_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
                job_key=job_key,
                worker_name=WORKER_NAME,
            )
            continue
        with suppress(Exception):
            await persistence.append_pipeline_event(
                project_id=project_id,
                event="worker_job_orphaned_generating_requeued",
                level="warning",
                job_key=job_key,
                message=requeue_event_message,
                details={
                    "repair_count": repair_count,
                    "failure_cause": repair_cause,
                },
            )
        repaired += 1
        log_event(
            LOGGER,
            logging.WARNING,
            "worker_job_orphaned_generating_requeued",
            project_id=project_id,
            job_key=job_key,
            repair_count=repair_count,
            failure_cause=_orphaned_generating_repair_cause(row),
            worker_name=WORKER_NAME,
        )
    return repaired


from core.usage_tracking import (
    activate_usage_context,
    get_usage_tracker,
    install_usage_tracker,
)
from observability.api_call_logger import activate_full_pipeline_observability
from web.workspace_api import pipeline_runtime_progress


def _worker_health_enabled() -> bool:
    return str(os.getenv("MORPHEUSWIRE_WORKER_HEALTH_ENABLED") or "1").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _worker_health_host() -> str:
    return str(os.getenv("MORPHEUSWIRE_WORKER_HEALTH_HOST") or "0.0.0.0").strip() or "0.0.0.0"


def _worker_health_port() -> int:
    # Default to 8080, NOT $PORT. The sidecar health server already defaults
    # to $PORT (falling back to 8000), so honoring $PORT here too made both
    # bind the same socket whenever Railway injected PORT — the worker then
    # crash-looped on EADDRINUSE. An explicit MORPHEUSWIRE_WORKER_HEALTH_PORT
    # still wins for deployments that need a specific healthcheck port.
    raw = str(os.getenv("MORPHEUSWIRE_WORKER_HEALTH_PORT") or "8080").strip()
    try:
        port = int(raw)
    except ValueError:
        port = 8080
    return max(1, min(port, 65535))


# Claim-loop liveness shared with the health server. The main loop stamps
# these each iteration so /health reflects the loop actually running, not
# just the socket being bound.
_WORKER_RUNTIME_STATUS: dict[str, Any] = {
    "started_monotonic": None,      # float | None
    "last_loop_tick": None,         # float | None (monotonic)
    "last_successful_claim": None,  # float | None (monotonic)
    "active_jobs": 0,
    "claims_blocked": False,
    "claim_block_reason": None,
    # Consecutive failed Supabase ops in the claim loop; feeds the
    # service_name='worker' heartbeat breaker state — see
    # _worker_runtime_breaker_state above.
    "consecutive_supabase_failures": 0,
}


def _worker_health_payload() -> dict[str, Any]:
    now = time.monotonic()
    tick = _WORKER_RUNTIME_STATUS.get("last_loop_tick")
    claim = _WORKER_RUNTIME_STATUS.get("last_successful_claim")
    supabase_configured = get_persistence_client() is not None
    # Readiness is liveness of the claim loop, not the presence of env vars:
    # a worker wedged on Supabase for an hour answered /ready 200 because
    # its settings were configured (2026-09-04 Production Audit, O-3 /
    # Part F). The breaker state is the same one the heartbeat row publishes.
    breaker_state = _worker_runtime_breaker_state(now)
    ready = bool(supabase_configured and breaker_state != "open")
    return {
        "status": "ok" if ready else "degraded",
        "ready": ready,
        "breakerState": breaker_state,
        "consecutiveSupabaseFailures": int(
            _WORKER_RUNTIME_STATUS.get("consecutive_supabase_failures") or 0
        ),
        "mode": "worker",
        "workerName": WORKER_NAME,
        "workerRevision": WORKER_BUILD_REVISION,
        "projectsRoot": str(PROJECTS_DIR),
        "pollIntervalSeconds": POLL_INTERVAL_SECONDS,
        "maxConcurrentJobs": MAX_CONCURRENT_JOBS,
        "supabaseConfigured": supabase_configured,
        "replicateConfigured": bool(str(os.getenv("REPLICATE_API_TOKEN") or "").strip()),
        "xaiConfigured": bool(str(os.getenv("XAI_API_KEY") or "").strip()),
        "activeJobs": int(_WORKER_RUNTIME_STATUS.get("active_jobs") or 0),
        "claimsBlocked": bool(_WORKER_RUNTIME_STATUS.get("claims_blocked")),
        "claimBlockReason": _WORKER_RUNTIME_STATUS.get("claim_block_reason"),
        "secondsSinceLoopTick": round(now - tick, 1) if tick is not None else None,
        "secondsSinceLastClaim": round(now - claim, 1) if claim is not None else None,
    }


async def _write_health_response(
    writer: asyncio.StreamWriter,
    *,
    status_line: str,
    payload: dict[str, Any],
    method: str = "GET",
) -> None:
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    header = (
        f"HTTP/1.1 {status_line}\r\n"
        "Content-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).encode("utf-8")
    writer.write(header)
    if method != "HEAD":
        writer.write(body)
    await writer.drain()


async def _handle_health_request(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    method = "GET"
    try:
        request_line = await asyncio.wait_for(reader.readline(), timeout=5)
        if not request_line:
            return
        parts = request_line.decode(errors="ignore").strip().split()
        method = (parts[0].upper() if parts else "GET")
        path = parts[1] if len(parts) > 1 else "/"
        while True:
            line = await asyncio.wait_for(reader.readline(), timeout=5)
            if not line or line in {b"\r\n", b"\n"}:
                break

        normalized_path = path.split("?", 1)[0]
        if method not in {"GET", "HEAD"}:
            await _write_health_response(
                writer,
                status_line="405 Method Not Allowed",
                payload={"status": "error", "detail": "Method not allowed"},
                method=method,
            )
            return
        # /ready and /api/ready mirror the health payload so a future shared
        # /ready healthcheck (already used elsewhere) resolves on the worker
        # role too, without a second endpoint or divergent status contract.
        if normalized_path not in {"/health", "/api/health", "/ready", "/api/ready"}:
            await _write_health_response(
                writer,
                status_line="404 Not Found",
                payload={"status": "error", "detail": "Not found"},
                method=method,
            )
            return
        payload = _worker_health_payload()
        # /ready is the deploy gate: a worker without Supabase can never claim
        # a job, so report 503 rather than letting a misconfigured pod pass
        # the platform healthcheck. /health stays 200 (liveness, not readiness)
        # but carries the same degraded payload for observability.
        readiness_path = normalized_path in {"/ready", "/api/ready"}
        if readiness_path and not payload.get("ready"):
            await _write_health_response(
                writer,
                status_line="503 Service Unavailable",
                payload=payload,
                method=method,
            )
            return
        await _write_health_response(
            writer,
            status_line="200 OK",
            payload=payload,
            method=method,
        )
    except Exception as exc:
        log_event(
            LOGGER,
            logging.WARNING,
            "worker_health_request_failed",
            worker_name=WORKER_NAME,
            error_type=type(exc).__name__,
            error=str(exc),
        )
    finally:
        writer.close()
        with suppress(Exception):
            await writer.wait_closed()


async def _start_worker_health_server() -> asyncio.AbstractServer | None:
    if not _worker_health_enabled():
        return None
    host = _worker_health_host()
    port = _worker_health_port()
    try:
        server = await asyncio.start_server(_handle_health_request, host=host, port=port)
    except OSError as exc:
        # A bare start_server bind failure (most often EADDRINUSE) used to
        # take the worker down silently into a Railway restart loop with no
        # actionable log line. Name the port and the most likely cause — a
        # collision with the sidecar, which also binds a health port — then
        # re-raise so the failure is still fatal and visible.
        log_event(
            LOGGER,
            logging.CRITICAL,
            "worker_health_bind_failed",
            worker_name=WORKER_NAME,
            host=host,
            port=port,
            error_type=type(exc).__name__,
            error=str(exc),
            message=(
                f"Worker health server failed to bind {host}:{port}. This is "
                "almost always a port collision — the sidecar and worker health "
                "servers both listen on a health port, and default to the same "
                "one when PORT is set. Set MORPHEUSWIRE_WORKER_HEALTH_PORT to a "
                "free port (default 8080) distinct from the sidecar's port."
            ),
        )
        raise
    log_event(
        LOGGER,
        logging.INFO,
        "worker_health_listening",
        worker_name=WORKER_NAME,
        host=host,
        port=port,
    )
    return server


def _project_manifest_progress(project_dir: Path, target_phase: int) -> tuple[int, int, str]:
    manifest_path = project_dir / "project_manifest.json"
    if not manifest_path.exists():
        return target_phase, 5, f"Running pipeline phase {target_phase}"

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: bare-except-ok
        return target_phase, 5, f"Running pipeline phase {target_phase}"

    details = pipeline_runtime_progress(project_dir, manifest, target_phase)
    return (
        int(details.get("activePhase") or target_phase),
        int(details.get("progress") or 5),
        str(details.get("message") or f"Running pipeline phase {target_phase}"),
    )


def _direct_graph_listing_fields(project_dir: Path) -> dict[str, Any] | None:
    """The listing checkpoint for a project, from the Story Atom gate ladder.

    Returns ``None`` when the ladder could not answer. The caller treats that
    as a derivation failure and says so, rather than substituting a guess.

    Raises rather than catching: the caller already wraps every derivation in
    one try/except that logs ``worker_project_listing_status_derivation_failed``
    exactly once, and a second handler here would put two ERROR signals on one
    cause.
    """
    from web.workspace_state import load_workspace_state

    approvals = load_workspace_state(project_dir).get("approvals") or {}
    from web.workspace_progress_storyatom import derive_storyatom_status

    native = derive_storyatom_status(project_dir, approvals)
    if native is None:
        return None
    return {"status": native[0], "progress": native[1]}


def _completed_project_listing_fields(project_dir: Path) -> dict[str, Any] | None:
    """Derive the Studio listing checkpoint from the completed project state.

    Returns the fields, ``{}`` when nothing was derivable, or ``None`` when the
    derivation itself raised. The caller distinguishes those last two: an empty
    result is the silent-wedge condition and earns its own error, while a raised
    derivation has already been reported here and must not be signalled twice.
    """
    # Every project that can open is a Story Atom project, so the Story Atom
    # gate ladder answers or nobody does. `None` here is already the
    # "derivation failed" signal the caller reports loudly.
    #
    # This function is the only thing that refreshes `user_projects` after a
    # job completes, and it used to be gated on a LEGACY (REP-artifact engine)
    # `project_manifest.json` precondition — which no direct project writes.
    # atom_outline went `complete` with a full 10-scene graph while the listing
    # row stayed pinned at the concept-submit checkpoint (generating_assets /
    # 30%) forever: no scenes on the Outline tab, no skeleton gate to approve,
    # no error, and no retry affordance because the Studio still believed the
    # job was running (live, two fresh projects, 2026-07-26).
    #
    # It also used to fall through to the legacy `resolve_clean_phase_status`
    # heuristic, which reads approvals and artifact counts rather than the
    # facts the gate opens on. The two ladders then disagreed about the same
    # project, and the disagreement became what the Studio directory
    # advertised: on `Interknotted Issue 1` 2026-08-07 a completing
    # frame_generation stamped the listing `timeline_review` / 75% on a graph
    # whose ladder said `generating_frames` / 70%, offering a "Page Layout
    # Approval" no backend would accept.
    try:
        fields = _direct_graph_listing_fields(project_dir)
        return fields if fields is not None else {}
    except Exception as exc:  # pragma: no cover - defensive completion path
        log_exception(
            LOGGER,
            "worker_project_listing_status_derivation_failed",
            exc,
            project_id=project_dir.name,
        )
        # None, not {} -- the caller must not raise a SECOND error signal for a
        # cause already reported here. {} means "nothing was derivable", which
        # is a different (and silent-wedge) condition.
        return None


async def _sync_completed_project_listing(
    persistence: Any,
    project_id: str,
    project_dir: Path,
) -> dict[str, Any]:
    """Persist the post-completion Studio checkpoint without failing the job.

    The queue row is the execution truth, but the Studio project list reads
    ``user_projects``. Keep the listing in sync after terminal success while
    allowing a transient listing write failure to leave the already-complete
    pipeline job terminal and diagnosable.

    Two different failures used to share one silent ``return {}``:

    * the derivation produced no status at all -- a LOGIC failure. This is the
      only writer of ``user_projects`` after a job completes, so the row stays
      frozen on whatever checkpoint preceded the job and the Studio shows
      "in progress" forever with no error and no retry. That is exactly how the
      legacy-``project_manifest.json`` precondition wedged every graph-v5
      project (fixed in #238) and it took a live production audit to find.
    * the write failed -- an INFRA failure, usually transient, and the next
      completion catches up.

    Only the second is soft. A derivation that yields nothing is now a loud,
    queryable error so the next occurrence of this bug class announces itself.
    """
    fields = _completed_project_listing_fields(project_dir)
    if fields is None:
        # Derivation raised; worker_project_listing_status_derivation_failed
        # already carries it. Emitting the contract error too would put two
        # ERROR signals on one cause and blur alerting.
        return {}
    if not fields.get("status"):
        log_event(
            LOGGER,
            logging.ERROR,
            "worker_project_listing_contract_failed",
            project_id=project_id,
            reason=(
                "completed job derived no Studio listing status; user_projects "
                "will stay on its previous checkpoint and the project will read "
                "as still running"
            ),
            has_manifest=(project_dir / "project_manifest.json").is_file(),
        )
        return {}
    updater = getattr(persistence, "update_user_project_listing_fields", None)
    if not callable(updater):
        log_event(
            LOGGER,
            logging.WARNING,
            "worker_project_listing_sync_unavailable",
            project_id=project_id,
        )
        return {}
    try:
        await updater(project_id, fields)
    except Exception as exc:  # pragma: no cover - transient Supabase failure
        log_exception(
            LOGGER,
            "worker_project_listing_sync_failed",
            exc,
            project_id=project_id,
            status=fields["status"],
            progress=fields["progress"],
        )
        return {}
    log_event(
        LOGGER,
        logging.INFO,
        "worker_project_listing_synchronized",
        project_id=project_id,
        status=fields["status"],
        progress=fields["progress"],
    )
    return fields


def _build_pipeline_command(
    project_id: str,
    target_phase: int,
    *,
    project_dir: Path | None = None,
    skeleton_only: bool = False,
    operation: str = "",
    only: Sequence[str] | None = None,
    expected_authoring_revision: str = "",
    media_only: bool = False,
) -> list[str]:
    config = _read_json_file(project_dir / "source_files" / "onboarding_config.json") if project_dir else {}
    command = [
        sys.executable,
        "-m",
        "pipeline.ensemble.worker_bridge",
        "--project-dir",
        str(project_dir),
        "--project-id",
        project_id,
        "--target-phase",
        str(target_phase),
    ]
    if operation in PIPELINE_OPERATIONS:
        command.extend(["--operation", operation])
    elif operation:
        LOGGER.warning(
            "worker_operation_dropped project_id=%s operation=%s target_phase=%s",
            project_id,
            operation,
            target_phase,
        )
    if str(expected_authoring_revision or "").strip():
        command.extend(
            [
                "--expected-authoring-revision",
                str(expected_authoring_revision).strip(),
            ]
        )
    if operation in {"reference_build", "frame_generation", "video_generation", "entity_swap"}:
        for target in dict.fromkeys(
            str(item).strip() for item in only or () if str(item).strip()
        ):
            command.extend(["--only", target])
    if skeleton_only:
        command.append("--skeleton-only")
    if media_only:
        command.append("--media-only")
    if target_phase == 6:
        # Same per-scope flags as web/sidecar_pipeline_jobs: video scopes
        # keep the export step, the comic scope schedules the pages render
        # (and comic export). Onboarding is the record of what the operator
        # chose and the only one that cannot be a stale copy; a missing
        # selection defaults the primary to film.
        from pipeline.ensemble.media_plan import VIDEO_RENDER_SCOPES
        from pipeline.project_runtime_config import active_project_scopes

        primary = str(config.get("projectScope") or "").strip().lower() or "film"
        scopes = set(active_project_scopes(config, primary))
        if VIDEO_RENDER_SCOPES & scopes:
            command.append("--compat-through-export")
        if "comic" in scopes:
            command.append("--comic-pages")
    return command


def _read_json_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: bare-except-ok
        return {}
    return data if isinstance(data, dict) else {}


def _artifact_progress(project_dir: Path, target_phase: int) -> dict[str, Any]:
    """Return durable artifact evidence for a running media phase.

    Markers are the fastest signal, but they are not the only signal: native
    handlers can be inside a provider call while already-written files are the
    only observable progress. This bounded, phase-specific probe gives the
    watchdog an independent semantic signal and survives a marker regression.
    """
    authoring_progress: dict[str, int] = {}
    if target_phase <= 3:
        # Phase 1-3 can spend several minutes inside the vendor before the
        # final graph gate flips from 0 -> 1. Each completed agent call is
        # nevertheless persisted under agents/** as immutable usage/output
        # evidence, including while the graph is not ready to open yet.
        story_atom_root = project_dir / "story_atom"
        if story_atom_root.is_dir():
            usage_paths = [
                path
                for path in story_atom_root.glob("*/agents/**/*.usage.json")
                if path.is_file()
            ]
            output_paths = [
                path
                for path in story_atom_root.glob("*/agents/**/*.output.json")
                if path.is_file()
            ]
            authoring_progress = {
                "agentCallCount": len(usage_paths),
                "agentOutputCount": len(output_paths),
                # Recovery can replay an existing deterministic agent scope,
                # replacing its usage/output record instead of adding a new
                # filename.  Keep that real durable advance separate from the
                # volatile production-state mtime that the semantic watchdog
                # intentionally ignores during authoring.
                "agentLatestMtimeNs": max(
                    [0]
                    + [path.stat().st_mtime_ns for path in usage_paths]
                    + [path.stat().st_mtime_ns for path in output_paths]
                ),
            }

    try:
        from pipeline.storyatom.packages import PackageRegistry, packages_available
        from pipeline.storyatom.packages.planner import COMPLETE, plan_packages

        if packages_available(project_dir) and target_phase >= 4:
            kinds = {
                4: {"cast_base", "cast_variant"},
                5: {"frame"},
            }.get(target_phase, {"clip", "comic_page"})
            planned = plan_packages(
                project_dir,
                PackageRegistry.load(project_dir),
                kinds=kinds,
            )
            if planned:
                done = sum(1 for item in planned if item.readiness == COMPLETE)
                return {
                    "phase": int(target_phase),
                    "done": done,
                    "expected": len(planned),
                    "fileCount": done,
                    "bytes": 0,
                    "latestMtimeNs": 0,
                }
    except Exception:  # noqa: BLE001 - Story Atom graph probe remains
        pass
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        story_atom = open_story_atom_graph(project_dir)
        if story_atom.ready:
            facts = story_atom.gate_facts()
            if target_phase <= 3:
                expected = 1
                done = int(bool(facts["has_story"]))
            elif target_phase == 4:
                expected = int(facts["expected_reference_count"])
                done = int(facts["rendered_reference_count"])
            elif target_phase == 5:
                units = story_atom.frames() or story_atom.panels()
                expected = len(units)
                done = sum(
                    1
                    for unit in units
                    if story_atom.image_available(unit.cid)
                    and story_atom.unit_is_current(unit)
                )
            else:
                clip_units = [unit for unit in story_atom.frames() if unit.video_prompt]
                page_ids = [
                    str(page.get("cid") or "").strip()
                    for page in story_atom.pages()
                    if str(page.get("cid") or "").strip()
                ]
                expected = len(clip_units) + len(page_ids)
                done = sum(
                    1
                    for unit in clip_units
                    if story_atom.video_available(unit.cid)
                    and story_atom.unit_is_current(unit, video=True)
                )
                # The page workflow writes the exact authored page path before
                # its production-state checkpoint.  Observe that bounded path
                # as an in-flight signal too: if checkpoint persistence is
                # delayed or fails, a healthy multi-page render must not look
                # semantically idle and be killed into a duplicate paid run.
                page_paths = {
                    page_id: project_dir / "comic" / "pages" / f"{page_id}.png"
                    for page_id in page_ids
                    if Path(page_id).name == page_id
                }
                done += sum(
                    1
                    for page_id in page_ids
                    if story_atom.page_available(page_id)
                    or (page_id in page_paths and page_paths[page_id].is_file())
                )
            state_path = project_dir / "graph" / "production_state.json"
            observed_files = (
                [path for path in page_paths.values() if path.is_file()]
                if target_phase > 5
                else []
            )
            latest = max(
                [state_path.stat().st_mtime_ns if state_path.is_file() else 0]
                + [path.stat().st_mtime_ns for path in observed_files]
            )
            progress = {
                "phase": int(target_phase),
                "done": done,
                "expected": expected,
                "fileCount": done,
                "bytes": sum(path.stat().st_size for path in observed_files),
                "latestMtimeNs": latest,
            }
            if authoring_progress:
                progress.update(authoring_progress)
            return progress
    except Exception:  # noqa: BLE001 - an unreadable graph reports no evidence
        pass

    # Story Atom is the only story model. A project whose packages and graph
    # both declined to answer has no durable artifact evidence to report yet;
    # the authoring counters above are the whole signal.
    return {
        "phase": int(target_phase),
        "done": 0,
        "expected": 0,
        "fileCount": 0,
        "bytes": 0,
        "latestMtimeNs": 0,
        **authoring_progress,
    }


def _phase1_skeleton_success_contract_issues(project_dir: Path) -> list[str]:
    # atom_outline / Stage 1 success = Story Atom's outline plan landed on
    # graph-v5. That plan is now the same for every scope — read the source,
    # declare the world, index the chronology, and stop before wave 4 cuts
    # anything — so this contract no longer branches on scope and never asks for
    # scenes. Scenes are authored in stage 3, after the reference images.
    # Demanding them here failed every trailer job when the per-scope plans
    # landed (live: "Interknotted ep1", 2026-08-04), and would now fail every
    # job for the same reason.
    # Measured against Story Atom through the shared readiness monitor.
    # File existence is not graphing-done. The outline owes chronology,
    # cast, and locations. Ask the writer whether it wrote, not a derived copy.
    try:
        from pipeline.storyatom.readiness import outline_issues
        from pipeline.storyatom.adapter import stage1_complete
        from pipeline.storyatom.v15_graph import find_sandbox_dir

        issues = outline_issues(project_dir)
        if issues == ["atom_outline missing cast after Story Atom enrich"]:
            sandbox = find_sandbox_dir(project_dir)
            if sandbox is not None and stage1_complete(sandbox):
                return []
        return issues
    except Exception:  # noqa: BLE001 - a contract must never crash the job
        LOGGER.warning(
            "phase1_contract_story_counts_failed project_dir=%s", project_dir, exc_info=True
        )
        return ["Story Atom outline completion could not be verified; operator must inspect the checkpoint"]


_ATOM_OUTLINE_REVIEW_PATHS = (
    "creative_output/atom_outline.md",
    "creative_output/outline_skeleton.md",
    "bible/bible_cast.json",
    "bible/bible_locations.json",
    "bible/bible_props.json",
    "bible/bible_summary.json",
)


async def _publish_atom_outline_review_artifacts(
    persistence: Any,
    project_dir: Path,
    *,
    project_id: str,
    owner_user_id: str,
    input_authoring_revision: str,
    heartbeat: Callable[[], Awaitable[bool]],
) -> dict[str, Any]:
    """Bind the authored outline to Studio's six durable review artifacts.

    The pipeline job row remains the completion authority. This result is
    evidence carried on that row, not a second mutable job-status file.
    """
    from core.windows_path import path_for_io
    from pipeline.storyatom.adapter import current_authoring_revision
    from pipeline.storyatom.outline_artifacts import materialize_atom_outline_artifacts
    from pipeline.storyatom.v15_graph import find_sandbox_dir, load_project_graph

    if project_dir.name != project_id or not owner_user_id:
        raise ValueError("terminal_bind_outline_identity_mismatch")
    bucket = str(persistence.settings.asset_bucket or "")
    if not bucket:
        raise ValueError("terminal_bind_outline_bucket_missing")
    output_revision = str(current_authoring_revision(project_dir) or "")
    if not output_revision:
        raise ValueError("terminal_bind_outline_revision_missing")
    sandbox = find_sandbox_dir(project_dir)
    graph = load_project_graph(sandbox) if sandbox is not None else None
    if not isinstance(graph, dict) or not graph.get("nodes"):
        raise ValueError("terminal_bind_missing_outline: authored Story Atom graph is unavailable")
    materialize_atom_outline_artifacts(project_dir, graph)
    if str(current_authoring_revision(project_dir) or "") != output_revision:
        raise ValueError("terminal_bind_outline_revision_changed")
    artifacts: dict[str, dict[str, Any]] = {}
    for rel in _ATOM_OUTLINE_REVIEW_PATHS:
        if not await heartbeat():
            raise ProjectFenceOwnershipLost("project fence lost during outline publication")
        body = path_for_io(project_dir / rel).read_bytes()
        if not body.strip():
            raise ValueError(f"terminal_bind_missing_outline: {rel} is empty")
        if rel.endswith(".json"):
            if not isinstance(json.loads(body), dict):
                raise ValueError(f"terminal_bind_missing_outline: {rel} is not a JSON object")
        elif rel.endswith(".md") and b"## Chronology" not in body:
            raise ValueError(f"terminal_bind_missing_outline: {rel} has no authored chronology")
        checksum = hashlib.sha256(body).hexdigest()
        row = await persistence.ensure_asset_synced(project_dir, rel)
        if (
            not isinstance(row, dict)
            or not str(row.get("id") or "").strip()
            or str(row.get("checksum_sha256") or "") != checksum
            or int(row.get("byte_size") or 0) != len(body)
            or row.get("project_id") != project_id
            or row.get("logical_path") != rel
            or row.get("storage_bucket") != bucket
            or row.get("storage_object_path") != f"{project_id}/{rel}"
        ):
            raise ValueError(f"terminal_bind_outline_publication_mismatch: {rel}")
        artifacts[rel] = {"assetId": row["id"], "sha256": checksum, "bytes": len(body),
                          "bucket": bucket, "objectPath": row["storage_object_path"]}
    if not await heartbeat():
        raise ProjectFenceOwnershipLost("project fence lost after outline publication")
    if str(current_authoring_revision(project_dir) or "") != output_revision:
        raise ValueError("terminal_bind_outline_revision_changed")
    if artifacts[_ATOM_OUTLINE_REVIEW_PATHS[0]]["sha256"] != artifacts[_ATOM_OUTLINE_REVIEW_PATHS[1]]["sha256"]:
        raise ValueError("terminal_bind_outline_mismatch: Studio outline copies differ")
    return {
        "operation": "atom_outline",
        "projectId": project_id,
        "ownerUserId": owner_user_id,
        "inputAuthoringRevision": input_authoring_revision,
        "outputAuthoringRevision": output_revision,
        "artifacts": artifacts,
    }


async def _publish_script_creative_output(
    persistence: Any,
    project_dir: Path,
    *,
    project_id: str,
    owner_user_id: str,
    input_authoring_revision: str,
    heartbeat: Callable[[], Awaitable[bool]],
) -> dict[str, Any]:
    """Bind script authoring to the deterministic Creative Output read model."""
    from core.windows_path import path_for_io
    from pipeline.storyatom.adapter import current_authoring_revision, project_scope
    from pipeline.storyatom.authoring_checkpoint import stage3_authorship_complete
    from pipeline.storyatom.outline_artifacts import materialize_creative_output
    from pipeline.storyatom.v15_graph import find_sandbox_dir, load_project_graph

    rel = "creative_output/creative_output.md"
    if project_dir.name != project_id or not owner_user_id:
        raise ValueError("terminal_bind_script_identity_mismatch")
    bucket = str(persistence.settings.asset_bucket or "")
    if not bucket:
        raise ValueError("terminal_bind_script_bucket_missing")
    output_revision = str(current_authoring_revision(project_dir) or "").strip()
    if not output_revision:
        raise ValueError("terminal_bind_script_revision_missing")
    sandbox = find_sandbox_dir(project_dir)
    scope = project_scope(project_dir)
    if sandbox is None or not stage3_authorship_complete(sandbox, scope):
        raise ValueError("terminal_bind_script_authorship_incomplete")
    graph = load_project_graph(sandbox)
    if not isinstance(graph, dict) or not graph.get("nodes"):
        raise ValueError("terminal_bind_script_graph_unavailable")
    materialized = materialize_creative_output(project_dir, graph)
    if scope == "trailer":
        script_count = int(materialized.get("cutCount") or 0)
    elif scope == "comic":
        script_count = int(materialized.get("pageCount") or 0) + int(materialized.get("panelCount") or 0)
    else:
        script_count = int(materialized.get("beatCount") or 0)
    if script_count < 1:
        raise ValueError("terminal_bind_script_projection_empty")

    if not await heartbeat():
        raise ProjectFenceOwnershipLost("project fence lost before script publication")
    if str(current_authoring_revision(project_dir) or "").strip() != output_revision:
        raise ValueError("terminal_bind_script_revision_changed")
    body = path_for_io(project_dir / rel).read_bytes()
    checksum = hashlib.sha256(body).hexdigest()
    if not body.strip() or checksum != materialized.get("sha256") or len(body) != materialized.get("bytes"):
        raise ValueError("terminal_bind_script_projection_mismatch")
    row = await persistence.ensure_asset_synced(project_dir, rel)
    if (
        not isinstance(row, dict)
        or not str(row.get("id") or "").strip()
        or str(row.get("checksum_sha256") or "") != checksum
        or int(row.get("byte_size") or 0) != len(body)
        or row.get("project_id") != project_id
        or row.get("logical_path") != rel
        or row.get("storage_bucket") != bucket
        or row.get("storage_object_path") != f"{project_id}/{rel}"
    ):
        raise ValueError(f"terminal_bind_script_publication_mismatch: {rel}")
    if not await heartbeat():
        raise ProjectFenceOwnershipLost("project fence lost after script publication")
    if str(current_authoring_revision(project_dir) or "").strip() != output_revision:
        raise ValueError("terminal_bind_script_revision_changed")
    return {
        "operation": "script_generation",
        "projectId": project_id,
        "ownerUserId": owner_user_id,
        "inputAuthoringRevision": input_authoring_revision,
        "outputAuthoringRevision": output_revision,
        "scope": scope,
        "projection": materialized,
        "artifacts": {
            rel: {
                "assetId": row["id"], "sha256": checksum, "bytes": len(body),
                "bucket": bucket, "objectPath": row["storage_object_path"],
            }
        },
    }


def _media_job_empty_progress_contract_issues(
    job_key: str,
    payload: dict[str, Any] | None,
) -> list[str]:
    """Refuse fake ``complete`` when a scoped/forced media job produced no units.

    Live Orchid/Brandon (2026-08-20/21): ``video_generation`` reached
    ``status=complete`` / ``progress=100`` with ``completedCount=0``. Multi-user
    queues cannot treat that as success — operators see a finished film with no
    clips. Scoped ``retryTargets`` and forced phase-6 regeneration must produce
    at least one completed unit (or a non-zero failedCount) before complete.
    """
    operation = str(job_key or "").strip()
    if operation not in {"reference_build", "frame_generation", "video_generation"}:
        return []
    body = payload if isinstance(payload, dict) else {}
    completed = int(body.get("completedCount") or 0)
    failed = int(body.get("failedCount") or 0)
    if completed > 0 or failed > 0:
        return []
    targets = body.get("retryTargets")
    if not isinstance(targets, list):
        targets = body.get("retry_targets")
    scoped = [str(item).strip() for item in (targets or []) if str(item).strip()]
    forced = bool(
        body.get("forcePhase6Regeneration")
        or body.get("force_phase6_regeneration")
    )
    if scoped:
        return [
            f"{operation} claimed success with retryTargets={len(scoped)} but "
            "completedCount=0 and failedCount=0"
        ]
    if operation == "video_generation" and forced:
        return [
            "video_generation claimed success under forcePhase6Regeneration "
            "with completedCount=0 and failedCount=0"
        ]
    return []


def _merge_artifact_progress_evidence(
    payload: dict[str, Any], artifact_progress: dict[str, Any] | None
) -> dict[str, Any]:
    """Merge durable artifacts without allowing volatile markers to regress."""
    merged = dict(payload)
    evidence = artifact_progress if isinstance(artifact_progress, dict) else {}
    if evidence:
        merged["artifactProgress"] = dict(evidence)
        merged["completedCount"] = max(
            int(merged.get("completedCount") or 0),
            int(evidence.get("done") or 0),
        )
    return merged


# The gate fact each OPERATION exists to make true.
#
# Keyed on the operation, not the target phase, because the two disagree: the
# references gate spawns `script_generation` with target_phase=5
# (web/sidecar_app.py) even though that job authors beats and renders nothing
# by design -- `RENDER_BY_OPERATION["script_generation"] is None` and its gate
# contract is `resume_phase=3` (pipeline/ensemble/spec.py). Grading it against
# the phase-5 frames contract therefore failed EVERY first script-authoring
# run: subprocess exits 0, beats land, job goes `error`. Seen on both the
# broken 2026-07-27 project and the working 2026-07-26 one, which failed here
# and then completed frame_generation normally.
_GATE_FACT_BY_OPERATION = {
    "reference_build": "references_rendered",
    "script_generation": "beats_compiled",
    "frame_generation": "frames_rendered",
    "video_generation": "deliverable_lanes",
}
_GATE_FACT_BY_TARGET_PHASE = {
    4: "references_rendered",
    5: "frames_rendered",
    6: "deliverable_lanes",
}
def _native_gate_unresolved_context(project_dir: Path, story_atom: Any, required: str) -> str:
    """Name the exact unresolved units (and why) behind a false native gate fact.

    "deliverable_lanes is still false" told an operator nothing: live on
    2026-08-19 the real cause was seven clips authored with duration_s 12-14
    against the renderer's 2..10 window, displayed as "waiting for the story
    package". The recovery decisions already know the unit ids and the
    planner's exact reason -- put the first few in the failure text.
    """
    lanes = {
        "references_rendered": ("references",),
        "frames_rendered": ("frames", "pages"),
        "deliverable_lanes": ("clips", "pages"),
    }.get(required, ())
    if not lanes:
        return ""
    try:
        from pipeline.storyatom.recovery import reconcile_storyatom_production

        recovery = reconcile_storyatom_production(project_dir, graph=story_atom)
    except Exception:  # noqa: BLE001 - context is best-effort, never the failure
        return ""
    parts: list[str] = []
    for lane in lanes:
        row = recovery.get(lane) or {}
        if not isinstance(row, dict):
            continue
        decisions = {
            str(entry.get("packageId") or entry.get("itemId") or ""): entry
            for entry in (row.get("details") or {}).get("decisions") or []
            if isinstance(entry, dict)
        }
        for unit_id in (
            *(row.get("missing") or ()),
            *(row.get("failed") or ()),
            *(row.get("stale") or ()),
            *(row.get("blocked") or ()),
        ):
            entry = decisions.get(str(unit_id)) or {}
            detail = str(entry.get("detail") or entry.get("reasonCode") or "unresolved")
            parts.append(f"{unit_id}: {detail}"[:220])
    if not parts:
        return ""
    shown = "; ".join(parts[:3])
    more = f" (+{len(parts) - 3} more)" if len(parts) > 3 else ""
    return f" -- unresolved: {shown}{more}"


def _current_reference_retry_targets(project_dir: Path) -> list[str]:
    """Return canonical unresolved reference packages at execution time.

    Queue payloads are snapshots. A partially successful retry can leave an
    older ``retryTargets`` list naming packages that are already complete.
    Reconcile immediately before spawn so recovery follows durable state and
    never repeats paid work. If reconciliation is unavailable, the caller
    keeps the narrower queued scope rather than broadening the run.
    """
    try:
        from pipeline.storyatom.recovery import reconcile_storyatom_production

        recovery = reconcile_storyatom_production(project_dir)
        references = recovery.get("references") or {}
        if not isinstance(references, dict):
            return []
        return list(
            dict.fromkeys(
                str(item).strip()
                for item in references.get("retryTargets") or ()
                if str(item).strip()
            )
        )
    except Exception as exc:  # noqa: BLE001 - queued scope is the safe fallback
        log_exception(
            LOGGER,
            "worker_reference_retry_reconcile_failed",
            exc,
            project_dir=str(project_dir),
            level=logging.WARNING,
        )
        return []


def _reference_retry_impact_closure(
    project_dir: Path, retry_targets: Sequence[str]
) -> list[str]:
    """Include reference siblings that an upstream refresh can invalidate.

    A scoped retry still auto-adds its parent DAG. If hydration or source
    reconciliation refreshes that parent, every state/age child for the same
    entity receives a new binding fingerprint. Executing only the originally
    stale children makes the gate oscillate between sibling subsets forever.

    Include the complete reference family in the execution plan. Complete
    siblings remain free/skipped; ``execute_packages`` replans them after each
    parent materialization and renders only those that actually became stale.
    """
    requested = list(
        dict.fromkeys(str(item).strip() for item in retry_targets if str(item).strip())
    )
    if not requested:
        return []
    try:
        from pipeline.storyatom.packages import PackageRegistry

        registry = PackageRegistry.load(project_dir)
        requested_records = [
            registry.records[item]
            for item in requested
            if item in registry.records
        ]
        roots: set[tuple[str, str]] = set()
        for record in requested_records:
            package = record.package
            kind = str(package.get("package_kind") or record.kind or "")
            family = kind.split("_", 1)[0]
            entity_id = str(package.get(f"{family}_id") or "").strip()
            if family in {"cast", "prop", "location"} and entity_id:
                roots.add((family, entity_id))
        if not roots:
            return requested
        closure: list[str] = []
        for identity in registry.order:
            record = registry.records[identity]
            package = record.package
            kind = str(package.get("package_kind") or record.kind or "")
            family = kind.split("_", 1)[0]
            entity_id = str(package.get(f"{family}_id") or "").strip()
            if (family, entity_id) in roots:
                closure.append(identity)
        return list(dict.fromkeys([*closure, *requested]))
    except Exception as exc:  # noqa: BLE001 - unresolved targets remain safe
        log_exception(
            LOGGER,
            "worker_reference_retry_impact_closure_failed",
            exc,
            project_dir=str(project_dir),
            level=logging.WARNING,
        )
        return requested


# deliverable_lanes is deliberately NOT in _GATE_FACT_FAILURE_TEXT: it is a
# per-lane predicate (clips and pages), not one simple graph fact.
_NATIVE_DELIVERABLE_GATE_FAILURE_TEXT = (
    "deliverable_lanes is still false after video_generation -- one or "
    "more canonical Story Atom clips (or comic pages) have no current "
    "durable artifact, so the deliverable gate can never open"
)

_GATE_FACT_FAILURE_TEXT = {
    "references_rendered": (
        "references_rendered is still false after reference_build -- rendered "
        "media did not reach the graph (cast/prop/location reference stamps "
        "missing), so the references gate can never open"
    ),
    "beats_compiled": (
        "beats_compiled is still false after script_generation -- the "
        "scope-specific Story Atom Stage 3 output is missing (film beats, "
        "comic pages/panels, or trailer cuts), so the script gate can never open"
    ),
    "frames_rendered": (
        "frames_rendered is still false after frame_generation -- one or more "
        "authored frames carry no image_artifact_id, so the timeline gate can "
        "never open"
    ),
}

# Operations that own no gate fact. A restyle re-draws media the project
# already had and re-renders the clips those frames feed; it advances nothing,
# so grading it on `deliverable_lanes` (its target phase's fact) would fail a
# successful restyle on a project whose video lane was already incomplete, and
# pass one that converted nothing on a project whose lane was already closed.
# Its own report is the contract.
_GATELESS_OPERATIONS = frozenset({"media_restyle"})


def _required_gate_fact(operation: str, target_phase: int) -> str | None:
    """Which fact to assert for this job, preferring the operation over the phase.

    An unrecognised or absent operation keeps the old target-phase behaviour, so
    legacy queue rows enqueued without one are graded exactly as before.
    """
    if str(operation or "").strip() in _GATELESS_OPERATIONS:
        return None
    required = _GATE_FACT_BY_OPERATION.get(str(operation or "").strip())
    if required is not None:
        return required
    return _GATE_FACT_BY_TARGET_PHASE.get(target_phase)


async def _storyatom_usage_success_contract_issues(
    persistence: Any,
    usage_handle: Any,
    expected_calls: int,
) -> list[str]:
    """Require one durable, attributed cost row per new Story Atom call."""
    expected = max(0, int(expected_calls or 0))
    if expected == 0:
        return []
    if usage_handle is None or not str(getattr(usage_handle, "id", "") or "").strip():
        return [
            f"{expected} Story Atom provider call(s) were made without a durable "
            "usage job, so wallet settlement cannot be evaluated"
        ]
    if not hasattr(persistence, "list_usage_unit_costs"):
        return [
            f"{expected} Story Atom provider call(s) were made but the durable "
            "usage reader is unavailable"
        ]
    units = await persistence.list_usage_unit_costs(usage_handle.id)
    recorded = sum(
        1
        for unit in units
        if str(
            (
                unit.get("metadata") if isinstance(unit.get("metadata"), dict) else {}
            ).get("source")
            or ""
        ).strip()
        == "storyatom_harvest"
    )
    if recorded < expected:
        return [
            f"{expected} Story Atom provider call(s) were made but only {recorded} "
            "durable billing row(s) were attributed to this usage job"
        ]
    return []


def _gate_fact_success_contract_issues(
    project_dir: Path,
    target_phase: int,
    operation: str = "",
) -> list[str]:
    """Assert the gate fact this JOB exists to satisfy is actually true.

    A media phase used to be declared complete purely because the subprocess
    exited 0 -- nothing re-read the graph it had just written. When a stamp was
    lost (see the _save_graph detach fixed in pipeline/ensemble/runner.py), the
    render succeeded, the images landed in Storage, the job went `complete` with
    failedCount=0, and the project silently wedged forever behind a gate that
    could never open. Observed live on railway-dev 2026-07-24.

    The criterion here is deliberately the SAME function the Studio gates on
    (``StoryAtomGraph.gate_facts``), so "job complete" and "gate open" can no
    longer disagree.

    ``operation`` is the queue row's job_key -- the same string
    ``_build_pipeline_command`` passes as ``--operation``. It selects the fact,
    because target_phase alone does not identify the work (see
    _GATE_FACT_BY_OPERATION). Omitted or unrecognised, the target-phase
    contract applies unchanged.
    """
    required = _required_gate_fact(operation, target_phase)
    if required is None:
        return []
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        story_atom = open_story_atom_graph(project_dir)
        if story_atom.ready:
            from pipeline.project_runtime_config import (
                project_scopes_from_config,
                read_onboarding_config,
            )

            facts = story_atom.gate_facts()
            scopes = set(project_scopes_from_config(read_onboarding_config(project_dir)))
            renders_video = bool(scopes & {"film", "short_story", "trailer"})
            renders_comic = "comic" in scopes
            native_fact = {
                "references_rendered": bool(facts["references_complete"]),
                "beats_compiled": bool(facts["beats_compiled"]),
                "frames_rendered": (
                    not renders_video or bool(facts["frames_rendered"])
                ) and (not renders_comic or bool(facts["has_pages"])),
                "deliverable_lanes": (
                    not renders_video or bool(facts["clips_complete"])
                ) and (not renders_comic or bool(facts["pages_rendered"])),
            }.get(required, True)
            if native_fact:
                return []
            issue = _GATE_FACT_FAILURE_TEXT.get(required) or (
                _NATIVE_DELIVERABLE_GATE_FAILURE_TEXT
                if required == "deliverable_lanes"
                else required
            )
            issue += _native_gate_unresolved_context(project_dir, story_atom, required)
            return [issue]
        if story_atom.sandbox_dir is not None:
            # A Story Atom package exists but is empty/unreadable. That is an
            # active project with a broken authored graph; grading a paid empty
            # call on exit code alone is what marked script_generation complete.
            return [
                "the Story Atom authored package is present but contains no "
                f"readable nodes after {operation or f'phase {target_phase}'} -- "
                "the native gate fact could not be evaluated, so this job "
                "cannot complete"
            ]
    except Exception as exc:  # noqa: BLE001 - SA authority stays fail-closed
        log_exception(
            LOGGER,
            "worker_storyatom_gate_contract_failed",
            exc,
            level=logging.WARNING,
            target_phase=target_phase,
        )
        return [
            "Story Atom gate facts could not be evaluated after "
            f"{operation or f'phase {target_phase}'} "
            f"({type(exc).__name__}); refusing to grade this media phase on "
            "its exit code alone"
        ]
    # No readable Story Atom package at all. Story Atom is the only story
    # model, so this is a broken project rather than a legacy one, and
    # completing the job here would grade a media phase on its exit code
    # alone -- exactly the wedge this contract exists to prevent.
    return [
        "no readable Story Atom package after "
        f"{operation or f'phase {target_phase}'} -- the gate fact could not be "
        "evaluated, so this job cannot complete"
    ]


async def _current_job_row(persistence, project_id: str, job_key: str) -> dict | None:
    return await persistence.get_pipeline_job(project_id, job_key)


class ProjectFenceOwnershipLost(RuntimeError):
    """The local attempt no longer owns the project's execution authority."""


_FENCE_NEXT_ELIGIBLE_UNSET = object()


def _job_fence_binding(job: dict[str, Any] | None) -> tuple[str, int | None]:
    if not isinstance(job, dict):
        return "", None
    token = str(job.get("project_fence_token") or "").strip()
    try:
        version = int(job.get("project_fence_version"))
    except (TypeError, ValueError):
        version = None
    return token, version


def _job_expected_authoring_revision(job: dict[str, Any] | None) -> str:
    if not isinstance(job, dict):
        return ""
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    return str(
        job.get("expected_authoring_revision")
        or payload.get("expected_authoring_revision")
        or payload.get("expectedAuthoringRevision")
        or ""
    ).strip()


async def _heartbeat_claimed_job(
    persistence: Any,
    job: dict[str, Any],
    *,
    project_id: str,
    job_key: str,
    progress: int | None = None,
    message: str | None = None,
    active_phase: int | None = None,
    target_phase: int | None = None,
    payload: dict[str, Any] | None = None,
    payload_drop_keys: frozenset[str] | None = None,
) -> bool:
    token, version = _job_fence_binding(job)
    return await persistence.update_pipeline_job_if_owned(
        project_id=project_id,
        job_key=job_key,
        worker_name=str(job.get("worker_name") or job.get("claimed_by") or WORKER_NAME),
        status="running",
        progress=progress,
        message=message,
        active_phase=active_phase,
        target_phase=target_phase,
        payload=payload,
        payload_drop_keys=payload_drop_keys,
        project_fence_token=token or None,
        project_fence_version=version,
    )


async def _journal_director_result(persistence, job: dict, *, project_id: str, job_key: str, value: dict) -> None:
    from workers.director_result import safe_result_journal
    job["payload"] = {**(job.get("payload") or {}), "ms_director_result": safe_result_journal(value)}
    if not await _heartbeat_claimed_job(persistence, job, project_id=project_id, job_key=job_key,
            payload=job["payload"]):
        raise ProjectFenceOwnershipLost("Project fence lost before director result journal")


def _parse_director_outcome(lines, *, binding, exit_code):
    from core.production_outcomes import worker_outcome
    from workers.director_result import parse_director_result
    try:
        return parse_director_result(
            lines, run_id=binding["run_id"],
            operation=binding["operation"], exit_code=exit_code)
    except Exception:  # bare-except-ok: log fixed protocol failure, preserve the exception
        log_event(
            LOGGER, logging.ERROR, "worker_director_outcome",
            **worker_outcome(binding, fault_code="result_protocol_invalid"))
        raise


async def _verify_director_outcome(persistence, *, project_id, user_id, binding, value, job=None):
    from core.production_outcomes import worker_outcome
    from workers.director_result import verify_director_result
    outcome = {}
    try:
        counts = await verify_director_result(
            persistence, project_id=project_id, user_id=user_id,
            binding=binding, value=value, outcome=outcome, job=job)
    except Exception:  # bare-except-ok: log fixed verification failure, preserve the exception
        log_event(
            LOGGER, logging.ERROR, "worker_director_outcome",
            **worker_outcome(binding, fault_code="result_verification_failed"))
        raise
    log_event(
        LOGGER, logging.ERROR if outcome["outcome_class"] == "fault" else logging.INFO,
        "worker_director_outcome", **outcome)
    return counts


async def _transition_claimed_job(
    persistence: Any,
    job: dict[str, Any],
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
    attempt_count: int | None = None,
    next_eligible_at: Any = _FENCE_NEXT_ELIGIBLE_UNSET,
    owner_user_id: str | None = None,
    owner_email: str | None = None,
    expected_authoring_revision: str | None = None,
    retry_scope_revision: str | None = None,
) -> bool:
    """Transition only this claim; never stamp over a newer fence version."""
    token, version = _job_fence_binding(job)
    transition = getattr(persistence, "transition_pipeline_job_if_owned", None)
    if callable(transition):
        kwargs: dict[str, Any] = {
            "project_id": project_id,
            "job_key": job_key,
            "worker_name": str(
                job.get("worker_name") or job.get("claimed_by") or WORKER_NAME
            ),
            "project_fence_token": token or None,
            "project_fence_version": version,
            "status": status,
            "progress": progress,
            "message": message,
            "active_phase": active_phase,
            "target_phase": target_phase,
            "cancel_requested": cancel_requested,
            "payload": payload,
            "result": result,
            "attempt_count": attempt_count,
            "owner_user_id": owner_user_id,
            "owner_email": owner_email,
            "expected_authoring_revision": (
                expected_authoring_revision
                or str((payload or {}).get("expected_authoring_revision") or "").strip()
                or _job_expected_authoring_revision(job)
                or None
            ),
            "retry_scope_revision": (
                retry_scope_revision
                or str((payload or {}).get("retry_scope_revision") or "").strip()
                or str(job.get("retry_scope_revision") or "").strip()
                or None
            ),
        }
        if next_eligible_at is not _FENCE_NEXT_ELIGIBLE_UNSET:
            kwargs["next_eligible_at"] = next_eligible_at
        transitioned = await transition(**kwargs)
        if not transitioned:
            raise ProjectFenceOwnershipLost(
                f"project fence lost for {project_id}/{job_key}"
            )
        return True

    # Lightweight test doubles and a draining pre-migration row retain the
    # prior path. Production persistence always exposes the fenced method.
    fallback_kwargs: dict[str, Any] = {
        "project_id": project_id,
        "job_key": job_key,
        "status": status,
        "progress": progress,
        "message": message,
        "active_phase": active_phase,
        "target_phase": target_phase,
        "cancel_requested": cancel_requested,
        "payload": payload,
        "result": result,
        "worker_name": (
            None if status in {"queued", "complete", "error"} else WORKER_NAME
        ),
        "owner_user_id": owner_user_id,
        "owner_email": owner_email,
        "attempt_count": attempt_count,
        "expected_authoring_revision": expected_authoring_revision,
        "retry_scope_revision": retry_scope_revision,
    }
    if next_eligible_at is not _FENCE_NEXT_ELIGIBLE_UNSET:
        fallback_kwargs["next_eligible_at"] = next_eligible_at
    await persistence.update_pipeline_job(**fallback_kwargs)
    return True


_MEDIA_STYLE_MUTATION_JOBS = frozenset({"media_style_change", "media_restyle"})
_MEDIA_STYLE_MUTATION_HEARTBEAT_SECONDS = 10.0
_MEDIA_STYLE_AUTHORITY_RELS = (
    "graph/production_state.json",
    "source_files/onboarding_config.json",
)
_MEDIA_STYLE_JOURNAL_ROOT = "media_style_mutation_journals"


class ClaimedMediaStyleMutationError(RuntimeError):
    """A claimed style mutation failed before any provider child started."""

    def __init__(self, step: str, cause: BaseException | str) -> None:
        self.step = str(step or "unknown").strip() or "unknown"
        self.cause = cause
        super().__init__(f"{self.step}: {cause}")


def _media_style_mutation_id(
    payload: dict[str, Any],
) -> str:
    existing = str(
        payload.get("media_style_mutation_id")
        or payload.get("mediaStyleMutationId")
        or ""
    ).strip()
    if existing:
        try:
            return str(uuid.UUID(existing))
        except ValueError:
            pass
    return str(uuid.uuid4())


def _media_style_journal_rel(mutation_id: str) -> str:
    return f"{_MEDIA_STYLE_JOURNAL_ROOT}/{mutation_id}/journal.json"


def _media_style_journal_path(project_dir: Path, mutation_id: str) -> Path:
    return project_dir / _media_style_journal_rel(mutation_id)


def _read_media_style_journal(
    project_dir: Path,
    mutation_id: str,
) -> dict[str, Any] | None:
    try:
        value = json.loads(
            _media_style_journal_path(project_dir, mutation_id).read_text(
                encoding="utf-8"
            )
        )
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _write_media_style_journal(project_dir: Path, journal: dict[str, Any]) -> None:
    mutation_id = str(journal.get("mutationId") or "").strip()
    if not mutation_id:
        raise ValueError("media-style journal is missing mutationId")
    path = _media_style_journal_path(project_dir, mutation_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(journal, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _authority_file_snapshot(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"exists": False, "sha256": "", "contentBase64": ""}
    content = path.read_bytes()
    return {
        "exists": True,
        "sha256": hashlib.sha256(content).hexdigest(),
        "contentBase64": base64.b64encode(content).decode("ascii"),
    }


def _restore_authority_file(path: Path, snapshot: dict[str, Any]) -> None:
    if not bool(snapshot.get("exists")):
        path.unlink(missing_ok=True)
        return
    encoded = str(snapshot.get("contentBase64") or "")
    content = base64.b64decode(encoded.encode("ascii"), validate=True)
    expected_sha = str(snapshot.get("sha256") or "")
    if expected_sha and hashlib.sha256(content).hexdigest() != expected_sha:
        raise ValueError(f"media-style journal checksum mismatch for {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".media-style-rollback.tmp")
    temporary.write_bytes(content)
    temporary.replace(path)


def _authority_file_matches_snapshot(path: Path, snapshot: dict[str, Any]) -> bool:
    if not bool(snapshot.get("exists")):
        return not path.exists()
    if not path.is_file():
        return False
    expected_sha = str(snapshot.get("sha256") or "")
    if not expected_sha:
        return False
    return hashlib.sha256(path.read_bytes()).hexdigest() == expected_sha


def _copy_tree_with_checkpoint(
    source: Path,
    destination: Path,
    checkpoint: Callable[[], None],
) -> None:
    checkpoint()
    destination.mkdir(parents=True, exist_ok=True)
    for item in sorted(source.rglob("*")):
        checkpoint()
        relative = item.relative_to(source)
        target = destination / relative
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        if not item.is_file():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, target)
        checkpoint()


def _prepare_media_style_mutation_journal(
    project_dir: Path,
    *,
    mutation_id: str,
    target_media_style: str,
    checkpoint: Callable[[], None],
) -> dict[str, Any]:
    """Capture exact rollback inputs before the first destructive style write."""
    existing = _read_media_style_journal(project_dir, mutation_id)
    if existing is not None:
        if str(existing.get("targetMediaStyle") or "") != target_media_style:
            raise ValueError("media-style journal target does not match queue target")
        return existing

    from persistence.media_branches import branch_dir, iter_media_rel_paths
    from web.media_style_service import current_media_style, quote_style_change

    checkpoint()
    source_style, source_prefix = current_media_style(project_dir)
    quote = quote_style_change(project_dir, target_media_style)
    journal_dir = _media_style_journal_path(project_dir, mutation_id).parent
    if journal_dir.exists():
        shutil.rmtree(journal_dir)
    journal_dir.mkdir(parents=True, exist_ok=True)

    source_branch = branch_dir(project_dir, source_style) if source_style else None
    branch_backup = journal_dir / "outgoing_branch_backup"
    original_branch_files: list[str] = []
    if source_branch is not None and source_branch.is_dir():
        original_branch_files = sorted(
            path.relative_to(project_dir).as_posix()
            for path in source_branch.rglob("*")
            if path.is_file()
        )
        _copy_tree_with_checkpoint(source_branch, branch_backup, checkpoint)

    live_head_files: list[str] = []
    if str(getattr(quote, "mode", "") or "") == "restore":
        live_head_files = iter_media_rel_paths(project_dir)
        live_heads_backup = journal_dir / "live_heads_backup"
        for rel in live_head_files:
            source = project_dir / rel
            if not source.is_file():
                continue
            checkpoint()
            destination = live_heads_backup / rel
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            checkpoint()

    authorities = {
        rel: _authority_file_snapshot(project_dir / rel)
        for rel in _MEDIA_STYLE_AUTHORITY_RELS
    }
    journal = {
        "schema": "morpheuswire.media_style_mutation_journal/v1",
        "mutationId": mutation_id,
        "state": "prepared",
        "sourceMediaStyle": source_style,
        "sourceMediaStylePrefix": source_prefix,
        "targetMediaStyle": target_media_style,
        "quoteMode": str(getattr(quote, "mode", "") or ""),
        "authorities": authorities,
        "outgoingBranchExisted": bool(original_branch_files),
        "outgoingBranchOriginalFiles": original_branch_files,
        "liveHeadFiles": live_head_files,
        "preparedAt": _utc_iso(),
    }
    checkpoint()
    _write_media_style_journal(project_dir, journal)
    checkpoint()
    return journal


def _rollback_media_style_mutation_local(
    project_dir: Path,
    journal: dict[str, Any],
    checkpoint: Callable[[], None],
) -> tuple[dict[str, Any], list[str]]:
    """Restore heads, branch replacement, and exact authority bytes locally."""
    from persistence.media_branches import branch_dir, iter_media_rel_paths

    source_style = str(journal.get("sourceMediaStyle") or "").strip()
    quote_mode = str(journal.get("quoteMode") or "").strip()
    source_branch = branch_dir(project_dir, source_style) if source_style else None
    stale_branch_assets: list[str] = []
    authorities = journal.get("authorities")
    if not isinstance(authorities, dict):
        raise ValueError("media-style journal is missing authority snapshots")
    # A restore can be interrupted after only some target heads reached local
    # disk/cloud. Restore from the durable journal copy, never from the
    # outgoing style branch: that branch may predate the live render set that
    # existed when this mutation was approved.
    if quote_mode == "restore":
        original_heads = {
            str(rel)
            for rel in (journal.get("liveHeadFiles") or [])
            if str(rel).strip()
        }
        current_heads = set(iter_media_rel_paths(project_dir))
        for rel in sorted(current_heads - original_heads):
            checkpoint()
            (project_dir / rel).unlink(missing_ok=True)
            stale_branch_assets.append(rel)
        heads_backup = _media_style_journal_path(
            project_dir, str(journal.get("mutationId") or "")
        ).parent / "live_heads_backup"
        for rel in sorted(original_heads):
            source = heads_backup / rel
            if not source.is_file():
                raise FileNotFoundError(
                    f"media-style journal is missing live head backup {rel}"
                )
            checkpoint()
            destination = project_dir / rel
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            checkpoint()

    if source_branch is not None:
        current_files = {
            path.relative_to(project_dir).as_posix()
            for path in source_branch.rglob("*")
            if path.is_file()
        } if source_branch.is_dir() else set()
        original_files = {
            str(rel)
            for rel in (journal.get("outgoingBranchOriginalFiles") or [])
            if str(rel).strip()
        }
        stale_branch_assets.extend(sorted(current_files - original_files))
        checkpoint()
        if source_branch.exists():
            shutil.rmtree(source_branch)
        checkpoint()
        backup = _media_style_journal_path(
            project_dir, str(journal.get("mutationId") or "")
        ).parent / "outgoing_branch_backup"
        if bool(journal.get("outgoingBranchExisted")) and backup.is_dir():
            _copy_tree_with_checkpoint(backup, source_branch, checkpoint)

    for rel in _MEDIA_STYLE_AUTHORITY_RELS:
        snapshot = authorities.get(rel)
        if not isinstance(snapshot, dict):
            raise ValueError(f"media-style journal is missing {rel}")
        checkpoint()
        _restore_authority_file(project_dir / rel, snapshot)
        checkpoint()

    restored = dict(journal)
    restored["state"] = "rolled_back"
    restored["rolledBackAt"] = _utc_iso()
    _write_media_style_journal(project_dir, restored)
    return restored, sorted(set(stale_branch_assets))


def _target_media_style(payload: dict[str, Any] | None) -> str:
    source = payload if isinstance(payload, dict) else {}
    return str(
        source.get("target_media_style")
        or source.get("targetMediaStyle")
        or ""
    ).strip()


def _media_style_mutation_files_match(
    project_dir: Path,
    target_media_style: str,
) -> tuple[bool, int]:
    """Verify both authoritative style files and return production revision."""
    from pipeline.storyatom.production_state import load_production_state

    production = load_production_state(project_dir)
    production_style = str(production.get("media_style") or "").strip()
    try:
        onboarding = json.loads(
            (project_dir / "source_files" / "onboarding_config.json").read_text(
                encoding="utf-8"
            )
        )
    except (OSError, ValueError):
        onboarding = {}
    if not isinstance(onboarding, dict):
        onboarding = {}
    onboarding_style = str(onboarding.get("mediaStyle") or "").strip()
    try:
        production_revision = int(production.get("revision") or 0)
    except (TypeError, ValueError):
        production_revision = 0
    return (
        production_style == target_media_style
        and onboarding_style == target_media_style,
        production_revision,
    )


async def _require_media_style_mutation_ownership(
    persistence: Any,
    job: dict[str, Any],
    *,
    project_id: str,
    job_key: str,
    target_phase: int,
    progress: int,
    message: str,
    payload: dict[str, Any],
    honor_cancel: bool = True,
) -> None:
    try:
        still_owned = await _heartbeat_claimed_job(
            persistence,
            job,
            project_id=project_id,
            job_key=job_key,
            progress=progress,
            message=message,
            active_phase=target_phase,
            target_phase=target_phase,
            payload=payload,
        )
    except ProjectFenceOwnershipLost:
        raise
    except Exception as exc:  # noqa: BLE001 - uncertainty fails closed
        raise ClaimedMediaStyleMutationError("lease_heartbeat", exc) from exc
    if not still_owned:
        raise ProjectFenceOwnershipLost(
            f"project fence lost during media-style mutation for "
            f"{project_id}/{job_key}"
        )
    get_job = getattr(persistence, "get_pipeline_job", None)
    if honor_cancel and callable(get_job):
        try:
            current = await get_job(project_id, job_key)
        except Exception as exc:  # noqa: BLE001 - uncertain cancel state fails closed
            raise ClaimedMediaStyleMutationError("lease_heartbeat", exc) from exc
        if isinstance(current, dict) and job_has_user_stop(current):
            raise ClaimedMediaStyleMutationError(
                "cancel_requested",
                "media-style mutation was stopped by the operator",
            )


async def _sync_media_style_journal(
    persistence: Any,
    job: dict[str, Any],
    *,
    project_id: str,
    job_key: str,
    target_phase: int,
    project_dir: Path,
    payload: dict[str, Any],
    mutation_id: str,
    include_backups: bool = True,
) -> None:
    """Publish backup bytes first and the journal commit marker last."""
    journal_path = _media_style_journal_path(project_dir, mutation_id)
    journal_dir = journal_path.parent
    paths = (
        sorted(
            (
                path
                for path in journal_dir.rglob("*")
                if path.is_file() and path != journal_path
            ),
            key=lambda path: path.relative_to(journal_dir).as_posix(),
        )
        if include_backups
        else []
    )
    if journal_path.is_file():
        paths.append(journal_path)
    for path in paths:
        await _require_media_style_mutation_ownership(
            persistence,
            job,
            project_id=project_id,
            job_key=job_key,
            target_phase=target_phase,
            progress=max(1, int(job.get("progress") or 0)),
            message="Persisting media-style recovery journal",
            payload=payload,
        )
        rel = path.relative_to(project_dir).as_posix()
        try:
            await persistence.ensure_asset_synced(
                project_dir,
                rel,
                local_path=path,
                _skip_ensure_project=True,
            )
        except Exception as exc:  # noqa: BLE001 - journal durability is required
            raise ClaimedMediaStyleMutationError("sync_mutation_journal", exc) from exc


async def _sync_media_style_tree_then_authorities(
    persistence: Any,
    job: dict[str, Any],
    *,
    project_id: str,
    job_key: str,
    target_phase: int,
    project_dir: Path,
    payload: dict[str, Any],
    message_prefix: str,
    stale_asset_paths: Sequence[str] = (),
    honor_cancel: bool = True,
) -> None:
    """Publish branch/head bytes first, then switch the two style pointers."""
    delete_asset = getattr(persistence, "delete_asset_by_rel_path", None)
    if delete_asset is not None:
        for rel in stale_asset_paths:
            await _require_media_style_mutation_ownership(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                target_phase=target_phase,
                progress=max(1, int(job.get("progress") or 0)),
                message=f"{message_prefix} stale branch cleanup",
                payload=payload,
                honor_cancel=honor_cancel,
            )
            try:
                await delete_asset(project_id, str(rel))
            except Exception as exc:  # noqa: BLE001 - stale branch revival is unsafe
                raise ClaimedMediaStyleMutationError(
                    "delete_stale_branch_asset", exc
                ) from exc

    async def _style_tree_sync_heartbeat(snapshot: dict[str, int]) -> None:
        await _require_media_style_mutation_ownership(
            persistence,
            job,
            project_id=project_id,
            job_key=job_key,
            target_phase=target_phase,
            progress=max(1, int(job.get("progress") or 0)),
            message=(
                f"{message_prefix} project tree "
                f"({snapshot.get('synced', 0)}/{snapshot.get('total', 0)} files)"
            ),
            payload=payload,
            honor_cancel=honor_cancel,
        )

    try:
        await persistence.sync_project_tree(
            project_dir,
            unlink_uploaded=False,
            heartbeat=_style_tree_sync_heartbeat,
            heartbeat_interval_seconds=5.0,
            exclude_rel_paths=frozenset(_MEDIA_STYLE_AUTHORITY_RELS),
            _skip_ensure_project=True,
        )
    except ProjectFenceOwnershipLost:
        raise
    except ClaimedMediaStyleMutationError:
        raise
    except Exception as exc:  # noqa: BLE001 - no pointer may publish after this
        raise ClaimedMediaStyleMutationError("sync_project_tree", exc) from exc

    await _require_media_style_mutation_ownership(
        persistence,
        job,
        project_id=project_id,
        job_key=job_key,
        target_phase=target_phase,
        progress=max(1, int(job.get("progress") or 0)),
        message=f"{message_prefix} production state",
        payload=payload,
        honor_cancel=honor_cancel,
    )
    for rel, label in (
        ("graph/production_state.json", "production_state"),
        ("source_files/onboarding_config.json", "onboarding_config"),
    ):
        path = project_dir / rel
        try:
            if path.is_file():
                await persistence.ensure_asset_synced(
                    project_dir,
                    rel,
                    local_path=path,
                    _skip_ensure_project=True,
                )
            elif delete_asset is not None:
                await delete_asset(project_id, rel)
            else:
                raise FileNotFoundError(rel)
        except Exception as exc:  # noqa: BLE001 - pointer publication is atomic-by-order
            raise ClaimedMediaStyleMutationError(f"sync_{label}", exc) from exc
        await _require_media_style_mutation_ownership(
            persistence,
            job,
            project_id=project_id,
            job_key=job_key,
            target_phase=target_phase,
            progress=max(1, int(job.get("progress") or 0)),
            message=f"{message_prefix} {label.replace('_', ' ')}",
            payload=payload,
            honor_cancel=honor_cancel,
        )


async def _commit_claimed_media_style_mutation(
    persistence: Any,
    job: dict[str, Any],
    *,
    project_id: str,
    job_key: str,
    target_phase: int,
    project_dir: Path,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Apply and publish a durable style switch while this claim owns the project.

    The endpoint only plans and authorizes the prospective target. Mutation is
    deliberately delayed until the queue row owns the project-wide token and
    monotonic fence version. A crash can therefore replay from
    ``target_media_style``; a commit is trusted only when both hydrated
    authorities still name that target.
    """
    if job_key not in _MEDIA_STYLE_MUTATION_JOBS:
        return dict(payload)

    target_media_style = _target_media_style(payload)
    if not target_media_style:
        raise ClaimedMediaStyleMutationError(
            "payload",
            "target_media_style is required for a media-style job",
        )

    committed_style = str(
        payload.get("committed_media_style")
        or payload.get("committedMediaStyle")
        or ""
    ).strip()
    already_committed = bool(
        payload.get("media_style_mutation_committed")
        or payload.get("mediaStyleMutationCommitted")
    )
    if already_committed and committed_style == target_media_style:
        try:
            matches, production_revision = _media_style_mutation_files_match(
                project_dir, target_media_style
            )
        except Exception:  # noqa: BLE001 - reapply below repairs stale hydrate
            matches, production_revision = False, 0
        if matches:
            committed_payload = dict(payload)
            committed_payload.update(
                {
                    "media_style_mutation_state": "committed",
                    "mediaStyleMutationState": "committed",
                    "media_style_mutation_committed": True,
                    "mediaStyleMutationCommitted": True,
                    "committed_media_style": target_media_style,
                    "committedMediaStyle": target_media_style,
                    "media_style_mutation_production_revision": production_revision,
                    "mediaStyleMutationProductionRevision": production_revision,
                }
            )
            await _require_media_style_mutation_ownership(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                target_phase=target_phase,
                progress=max(1, int(job.get("progress") or 0)),
                message=f"Media style {target_media_style} already committed",
                payload=committed_payload,
            )
            return committed_payload

    started_at = _utc_iso()
    mutation_id = _media_style_mutation_id(payload)
    prepared_payload = dict(payload)
    prepared_payload.update(
        {
            "target_media_style": target_media_style,
            "targetMediaStyle": target_media_style,
            "media_style_mutation_state": "applying",
            "mediaStyleMutationState": "applying",
            "media_style_mutation_committed": False,
            "mediaStyleMutationCommitted": False,
            "media_style_mutation_started_at": started_at,
            "mediaStyleMutationStartedAt": started_at,
            "media_style_mutation_id": mutation_id,
            "mediaStyleMutationId": mutation_id,
            "media_style_mutation_journal": _media_style_journal_rel(mutation_id),
            "mediaStyleMutationJournal": _media_style_journal_rel(mutation_id),
            "wait_reason": "media_style_mutation",
        }
    )
    # Keep the caller's recovery context current if an exception escapes.
    payload.update(prepared_payload)
    mutation_progress = max(1, int(job.get("progress") or 0))
    await _require_media_style_mutation_ownership(
        persistence,
        job,
        project_id=project_id,
        job_key=job_key,
        target_phase=target_phase,
        progress=mutation_progress,
        message=f"Applying media style {target_media_style}",
        payload=prepared_payload,
    )

    heartbeat_failure: list[BaseException] = []
    lease_cancelled = threading.Event()

    async def _lease_keepalive() -> None:
        while True:
            await asyncio.sleep(_MEDIA_STYLE_MUTATION_HEARTBEAT_SECONDS)
            try:
                await _require_media_style_mutation_ownership(
                    persistence,
                    job,
                    project_id=project_id,
                    job_key=job_key,
                    target_phase=target_phase,
                    progress=mutation_progress,
                    message=f"Applying media style {target_media_style}",
                    payload=prepared_payload,
                )
            except asyncio.CancelledError:
                raise
            except BaseException as exc:  # noqa: BLE001 - relayed on main task
                heartbeat_failure.append(exc)
                lease_cancelled.set()
                return

    def _raise_keepalive_failure() -> None:
        if not heartbeat_failure:
            return
        failure = heartbeat_failure[0]
        if isinstance(failure, ProjectFenceOwnershipLost):
            raise failure
        if isinstance(failure, ClaimedMediaStyleMutationError):
            raise failure
        raise ClaimedMediaStyleMutationError("lease_heartbeat", failure)

    keepalive_task = asyncio.create_task(_lease_keepalive())
    try:
        def _lease_checkpoint() -> None:
            if not lease_cancelled.is_set():
                return
            failure = heartbeat_failure[0] if heartbeat_failure else None
            if isinstance(
                failure,
                (ProjectFenceOwnershipLost, ClaimedMediaStyleMutationError),
            ):
                raise failure
            raise ProjectFenceOwnershipLost(
                f"project fence lost during media-style mutation for "
                f"{project_id}/{job_key}"
            )

        try:
            journal = await asyncio.to_thread(
                _prepare_media_style_mutation_journal,
                project_dir,
                mutation_id=mutation_id,
                target_media_style=target_media_style,
                checkpoint=_lease_checkpoint,
            )
        except (ProjectFenceOwnershipLost, ClaimedMediaStyleMutationError):
            raise
        except Exception as exc:  # noqa: BLE001 - mutation cannot start unjournaled
            raise ClaimedMediaStyleMutationError(
                "prepare_mutation_journal", exc
            ) from exc
        prepared_payload.update(
            {
                "source_media_style": str(
                    journal.get("sourceMediaStyle") or ""
                ) or None,
                "sourceMediaStyle": str(
                    journal.get("sourceMediaStyle") or ""
                ) or None,
                "media_style_mutation_mode": str(
                    journal.get("quoteMode") or ""
                ) or None,
                "mediaStyleMutationMode": str(
                    journal.get("quoteMode") or ""
                ) or None,
                "media_style_mutation_state": "journal_prepared",
                "mediaStyleMutationState": "journal_prepared",
            }
        )
        payload.update(prepared_payload)
        await _sync_media_style_journal(
            persistence,
            job,
            project_id=project_id,
            job_key=job_key,
            target_phase=target_phase,
            project_dir=project_dir,
            payload=prepared_payload,
            mutation_id=mutation_id,
        )
        await _require_media_style_mutation_ownership(
            persistence,
            job,
            project_id=project_id,
            job_key=job_key,
            target_phase=target_phase,
            progress=mutation_progress,
            message="Media-style recovery journal committed",
            payload=prepared_payload,
        )

        try:
            from web.media_style_service import apply_style_change

            # Branch archive/restore copies can be large. Keep the event loop
            # free so the lease heartbeat continues while local files move.
            result = await asyncio.to_thread(
                apply_style_change,
                project_dir,
                target_media_style,
                checkpoint=_lease_checkpoint,
                replay=True,
            )
        except (ProjectFenceOwnershipLost, ClaimedMediaStyleMutationError):
            raise
        except Exception as exc:  # noqa: BLE001 - typed terminal path below
            raise ClaimedMediaStyleMutationError("apply_style_change", exc) from exc
        _raise_keepalive_failure()

        mutation_mode = str(getattr(getattr(result, "quote", None), "mode", "") or "").strip()
        if job_key == "media_style_change" and bool(
            getattr(result, "needs_restyle_job", False)
        ):
            raise ClaimedMediaStyleMutationError(
                "mutation_mode",
                "style change became payable after planning; re-approval is required",
            )
        journal = dict(journal)
        journal.update(
            {
                "state": "applied",
                "appliedAt": _utc_iso(),
                "appliedMode": mutation_mode or None,
            }
        )
        _write_media_style_journal(project_dir, journal)

        from persistence.media_branches import branch_dir

        source_style = str(journal.get("sourceMediaStyle") or "").strip()
        new_branch_files = {
            path.relative_to(project_dir).as_posix()
            for path in branch_dir(project_dir, source_style).rglob("*")
            if source_style and path.is_file()
        }
        original_branch_files = {
            str(rel)
            for rel in (journal.get("outgoingBranchOriginalFiles") or [])
            if str(rel).strip()
        }
        stale_branch_assets = sorted(original_branch_files - new_branch_files)
        prepared_payload.update(
            {
                "media_style_mutation_state": "publishing",
                "mediaStyleMutationState": "publishing",
                "media_style_mutation_mode": mutation_mode or None,
                "mediaStyleMutationMode": mutation_mode or None,
            }
        )
        payload.update(prepared_payload)
        await _sync_media_style_tree_then_authorities(
            persistence,
            job,
            project_id=project_id,
            job_key=job_key,
            target_phase=target_phase,
            project_dir=project_dir,
            payload=prepared_payload,
            message_prefix="Publishing media-style",
            stale_asset_paths=stale_branch_assets,
        )
        _raise_keepalive_failure()

        try:
            matches, production_revision = _media_style_mutation_files_match(
                project_dir, target_media_style
            )
        except Exception as exc:  # noqa: BLE001 - verification is authoritative
            raise ClaimedMediaStyleMutationError("verify_style_authorities", exc) from exc
        if not matches:
            raise ClaimedMediaStyleMutationError(
                "verify_style_authorities",
                "production and onboarding do not both name the durable target",
            )
    finally:
        keepalive_task.cancel()
        with suppress(asyncio.CancelledError):
            await keepalive_task

    _raise_keepalive_failure()
    committed_at = _utc_iso()
    committed_payload = dict(prepared_payload)
    committed_payload.update(
        {
            "media_style_mutation_state": "committed",
            "mediaStyleMutationState": "committed",
            "media_style_mutation_committed": True,
            "mediaStyleMutationCommitted": True,
            "committed_media_style": target_media_style,
            "committedMediaStyle": target_media_style,
            "media_style_mutation_mode": mutation_mode or None,
            "mediaStyleMutationMode": mutation_mode or None,
            "media_style_mutation_production_revision": production_revision,
            "mediaStyleMutationProductionRevision": production_revision,
            "media_style_mutation_committed_at": committed_at,
            "mediaStyleMutationCommittedAt": committed_at,
            "wait_reason": "media_style_mutation_committed",
        }
    )
    journal = dict(journal)
    journal.update({"state": "committed", "committedAt": committed_at})
    _write_media_style_journal(project_dir, journal)
    await _sync_media_style_journal(
        persistence,
        job,
        project_id=project_id,
        job_key=job_key,
        target_phase=target_phase,
        project_dir=project_dir,
        payload=committed_payload,
        mutation_id=mutation_id,
        include_backups=False,
    )
    await _require_media_style_mutation_ownership(
        persistence,
        job,
        project_id=project_id,
        job_key=job_key,
        target_phase=target_phase,
        progress=mutation_progress,
        message=f"Media style {target_media_style} committed",
        payload=committed_payload,
    )
    log_event(
        LOGGER,
        logging.INFO,
        "worker_media_style_mutation_committed",
        project_id=project_id,
        job_key=job_key,
        target_media_style=target_media_style,
        mutation_mode=mutation_mode or None,
        production_revision=production_revision,
    )
    return committed_payload


async def _rollback_claimed_media_style_mutation(
    persistence: Any,
    job: dict[str, Any],
    *,
    project_id: str,
    job_key: str,
    target_phase: int,
    project_dir: Path,
    payload: dict[str, Any],
    failed_step: str,
) -> dict[str, Any]:
    """Compensate a pre-provider style failure while the same fence is held."""
    mutation_id = str(
        payload.get("media_style_mutation_id")
        or payload.get("mediaStyleMutationId")
        or ""
    ).strip()
    journal = (
        _read_media_style_journal(project_dir, mutation_id)
        if mutation_id
        else None
    )
    # Journal preparation itself is read/copy-only. If it failed before the
    # durable marker existed, no style authority or head was changed.
    if journal is None:
        unchanged = dict(payload)
        unchanged.update(
            {
                "media_style_mutation_state": "rolled_back",
                "mediaStyleMutationState": "rolled_back",
                "media_style_mutation_rollback": "not_required",
                "mediaStyleMutationRollback": "not_required",
            }
        )
        return unchanged

    rollback_payload = dict(payload)
    rollback_payload.update(
        {
            "media_style_mutation_state": "rolling_back",
            "mediaStyleMutationState": "rolling_back",
            "media_style_mutation_rollback_step": failed_step,
            "mediaStyleMutationRollbackStep": failed_step,
            "provider_work_started": False,
            "providerWorkStarted": False,
            "wait_reason": "media_style_mutation_rollback",
        }
    )
    await _require_media_style_mutation_ownership(
        persistence,
        job,
        project_id=project_id,
        job_key=job_key,
        target_phase=target_phase,
        progress=max(1, int(job.get("progress") or 0)),
        message="Rolling back media-style mutation",
        payload=rollback_payload,
        honor_cancel=False,
    )

    heartbeat_failure: list[BaseException] = []
    lease_cancelled = threading.Event()

    async def _keepalive() -> None:
        while True:
            await asyncio.sleep(_MEDIA_STYLE_MUTATION_HEARTBEAT_SECONDS)
            try:
                await _require_media_style_mutation_ownership(
                    persistence,
                    job,
                    project_id=project_id,
                    job_key=job_key,
                    target_phase=target_phase,
                    progress=max(1, int(job.get("progress") or 0)),
                    message="Rolling back media-style mutation",
                    payload=rollback_payload,
                    honor_cancel=False,
                )
            except asyncio.CancelledError:
                raise
            except BaseException as exc:  # noqa: BLE001 - thread checkpoint reads it
                heartbeat_failure.append(exc)
                lease_cancelled.set()
                return

    def _checkpoint() -> None:
        if not lease_cancelled.is_set():
            return
        failure = heartbeat_failure[0] if heartbeat_failure else None
        if isinstance(
            failure,
            (ProjectFenceOwnershipLost, ClaimedMediaStyleMutationError),
        ):
            raise failure
        raise ProjectFenceOwnershipLost(
            f"project fence lost during media-style rollback for "
            f"{project_id}/{job_key}"
        )

    keepalive_task = asyncio.create_task(_keepalive())
    try:
        try:
            restored_journal, stale_assets = await asyncio.to_thread(
                _rollback_media_style_mutation_local,
                project_dir,
                journal,
                _checkpoint,
            )
        except (ProjectFenceOwnershipLost, ClaimedMediaStyleMutationError):
            raise
        except Exception as exc:  # noqa: BLE001 - do not release before recovery
            raise ClaimedMediaStyleMutationError("rollback_local", exc) from exc
        if heartbeat_failure:
            raise heartbeat_failure[0]

        await _sync_media_style_tree_then_authorities(
            persistence,
            job,
            project_id=project_id,
            job_key=job_key,
            target_phase=target_phase,
            project_dir=project_dir,
            payload=rollback_payload,
            message_prefix="Rolling back media-style",
            stale_asset_paths=stale_assets,
            honor_cancel=False,
        )
        if heartbeat_failure:
            raise heartbeat_failure[0]
    finally:
        keepalive_task.cancel()
        with suppress(asyncio.CancelledError):
            await keepalive_task

    rolled_back_at = str(restored_journal.get("rolledBackAt") or _utc_iso())
    rollback_payload.update(
        {
            "media_style_mutation_state": "rolled_back",
            "mediaStyleMutationState": "rolled_back",
            "media_style_mutation_rollback": "complete",
            "mediaStyleMutationRollback": "complete",
            "media_style_mutation_rolled_back_at": rolled_back_at,
            "mediaStyleMutationRolledBackAt": rolled_back_at,
            "wait_reason": "media_style_mutation_rolled_back",
        }
    )
    await _require_media_style_mutation_ownership(
        persistence,
        job,
        project_id=project_id,
        job_key=job_key,
        target_phase=target_phase,
        progress=max(1, int(job.get("progress") or 0)),
        message="Media-style mutation rolled back",
        payload=rollback_payload,
        honor_cancel=False,
    )
    return rollback_payload


async def _fail_claimed_media_style_mutation(
    persistence: Any,
    job: dict[str, Any],
    *,
    project_id: str,
    job_key: str,
    target_phase: int,
    payload: dict[str, Any],
    error: ClaimedMediaStyleMutationError,
    tracker: Any = None,
    usage_handle: Any = None,
    economy_hold_id: str = "",
    expected_authoring_revision: str = "",
) -> None:
    """Commit a typed pre-provider failure and release any unused hold."""
    target_media_style = _target_media_style(payload)
    detail = _redact_secrets(str(error.cause or type(error.cause).__name__))[:500]
    failed_at = _utc_iso()
    cancelled = error.step == "cancel_requested"
    reason_code = (
        "media_style_mutation_cancelled"
        if cancelled
        else "media_style_mutation_failed"
    )
    failure_payload = dict(payload)
    failure_payload.update(
        {
            "failure_cause": reason_code,
            "failure_detail": detail or error.step,
            "reason_code": reason_code,
            "media_style_mutation_state": "cancelled" if cancelled else "error",
            "mediaStyleMutationState": "cancelled" if cancelled else "error",
            "media_style_mutation_committed": False,
            "mediaStyleMutationCommitted": False,
            "media_style_mutation_failed_step": error.step,
            "mediaStyleMutationFailedStep": error.step,
            "media_style_mutation_failed_at": failed_at,
            "mediaStyleMutationFailedAt": failed_at,
            "target_media_style": target_media_style or None,
            "targetMediaStyle": target_media_style or None,
            "provider_work_started": False,
            "providerWorkStarted": False,
            "resolutionAction": "retry_media_style_mutation",
            "wait_reason": "media_style_mutation_failed",
        }
    )
    if economy_hold_id:
        released_hold: Any = None
        release_error: BaseException | None = None
        try:
            from core.economy_settlement import release_hold as _economy_release_hold

            released_hold = await _economy_release_hold(
                economy_hold_id,
                f"{project_id}:{job_key}",
                expected_authoring_revision=expected_authoring_revision or None,
            )
        except Exception as exc:  # noqa: BLE001 - retry remains fence-owned
            release_error = exc
        if not released_hold:
            recovery_payload = dict(failure_payload)
            recovery_payload.update(
                {
                    "failure_cause": "media_style_hold_release_required",
                    "reason_code": "media_style_hold_release_required",
                    "media_style_mutation_state": "hold_release_recovery",
                    "mediaStyleMutationState": "hold_release_recovery",
                    "wait_reason": "media_style_hold_release_recovery",
                    "resolutionAction": "retry_hold_release",
                }
            )
            # Do not release the project fence or terminalize the row while an
            # unused provider hold is still live. Leaving the exact row/token
            # attached lets stale-claim recovery retry the refund safely.
            await _require_media_style_mutation_ownership(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                target_phase=target_phase,
                progress=max(1, int(job.get("progress") or 0)),
                message="Waiting to release unused media-style credit hold",
                payload=recovery_payload,
                honor_cancel=False,
            )
            LOGGER.warning(
                "economy_media_style_mutation_release_deferred "
                "hold=%s project=%s job=%s err=%s",
                economy_hold_id,
                project_id,
                job_key,
                release_error or "release returned no transition",
                exc_info=release_error is not None,
            )
            with suppress(Exception):
                await persistence.append_pipeline_event(
                    project_id=project_id,
                    event="worker_media_style_hold_release_deferred",
                    level="warning",
                    job_key=job_key,
                    phase=f"phase_{target_phase}",
                    stage="media_style_mutation",
                    error_type="media_style_hold_release_required",
                    message=(
                        "Media-style provider work never started; credit hold "
                        "release will be retried before terminal completion."
                    ),
                    details={
                        "hold_id": economy_hold_id,
                        "provider_work_started": False,
                        "worker_name": WORKER_NAME,
                    },
                )
            return

    await _transition_claimed_job(
        persistence,
        job,
        project_id=project_id,
        job_key=job_key,
        status="error",
        progress=100,
        message=(
            "Media style change stopped and rolled back"
            if cancelled
            else (
                f"Media style mutation failed before provider work ({error.step}). "
                "Retry the style change."
            )
        ),
        active_phase=target_phase,
        target_phase=target_phase,
        cancel_requested=True if cancelled else None,
        payload=failure_payload,
        result={
            "reasonCode": reason_code,
            "failedStep": error.step,
            "targetMediaStyle": target_media_style or None,
            "providerWorkStarted": False,
        },
    )
    if usage_handle is not None and tracker is not None:
        with suppress(Exception):
            await tracker.complete_job(
                usage_handle,
                status="canceled" if cancelled else "failed",
                metadata={
                    "reason": reason_code,
                    "failed_step": error.step,
                    "target_media_style": target_media_style or None,
                    "provider_work_started": False,
                },
            )
    with suppress(Exception):
        await persistence.append_pipeline_event(
            project_id=project_id,
            event=(
                "worker_media_style_mutation_cancelled"
                if cancelled
                else "worker_media_style_mutation_failed"
            ),
            level="info" if cancelled else "error",
            job_key=job_key,
            phase=f"phase_{target_phase}",
            stage="media_style_mutation",
            error_type=reason_code,
            message=(
                "Media-style mutation was stopped and rolled back before provider work."
                if cancelled
                else f"Media-style mutation failed at {error.step} before provider work."
            ),
            details={
                "failed_step": error.step,
                "target_media_style": target_media_style or None,
                "provider_work_started": False,
                "worker_name": WORKER_NAME,
            },
        )


async def _publish_completed_job_while_owned(
    persistence: Any,
    job: dict[str, Any],
    *,
    project_id: str,
    job_key: str,
    target_phase: int,
    project_dir: Path,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Publish the Studio checkpoint before releasing the project fence.

    ``user_projects`` is derived from the worker's local project tree. A
    terminal queue transition releases the project-wide fence, so doing this
    write afterwards lets a newer same-project worker start and then have its
    listing overwritten by this stale attempt. Refresh the lease, perform the
    soft listing write, and only then commit the terminal transition.

    Listing publication remains best-effort and terminal transition retries
    retain their existing failure semantics: an exhausted terminal write still
    raises, while a listing failure never prevents a completed job from being
    marked complete.
    """
    still_owned = await _heartbeat_claimed_job(
        persistence,
        job,
        project_id=project_id,
        job_key=job_key,
        progress=99,
        message="Publishing completed project listing",
        active_phase=target_phase,
        target_phase=target_phase,
    )
    if not still_owned:
        raise ProjectFenceOwnershipLost(
            f"project fence lost before listing publication for {project_id}/{job_key}"
        )

    try:
        listing_fields = await _sync_completed_project_listing(
            persistence,
            project_id,
            project_dir,
        )
    except Exception as exc:  # pragma: no cover - defensive soft publication
        log_exception(
            LOGGER,
            "worker_project_listing_sync_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            job_key=job_key,
        )
        listing_fields = {}

    complete_payload = dict(payload or {})
    for stale_key in (
        "failure_cause",
        "failureCause",
        "replanRequired",
        "replan_required",
        "resolutionAction",
        "resolution_action",
        "recovery",
        "revisionState",
        "revision_state",
    ):
        complete_payload.pop(stale_key, None)
    output_revision = ""
    with suppress(Exception):
        from pipeline.storyatom.adapter import current_authoring_revision

        output_revision = str(current_authoring_revision(project_dir) or "").strip()
    if output_revision:
        complete_payload["output_authoring_revision"] = output_revision
        complete_payload["outputAuthoringRevision"] = output_revision
        complete_payload["current_authoring_revision"] = output_revision
        complete_payload["currentAuthoringRevision"] = output_revision

    for mark_attempt in range(1, WORKER_ERROR_MARK_RETRIES + 1):
        try:
            await _transition_claimed_job(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                status="complete",
                progress=100,
                message="Pipeline job completed",
                active_phase=target_phase,
                target_phase=target_phase,
                payload=complete_payload,
                expected_authoring_revision=output_revision or None,
            )
            break
        except ProjectFenceOwnershipLost:
            raise
        except Exception:
            if mark_attempt >= WORKER_ERROR_MARK_RETRIES:
                LOGGER.exception(
                    "Failed to mark job %s/%s complete after %d attempts",
                    project_id,
                    job_key,
                    mark_attempt,
                )
                raise
            await asyncio.sleep(0.5 * (2 ** (mark_attempt - 1)))
    return listing_fields


async def _hold_if_user_stopped(
    persistence,
    row: dict[str, Any] | None,
    *,
    project_id: str,
    job_key: str,
    target_phase: int,
    active_phase: int | None = None,
    progress: int = 100,
    payload: dict[str, Any] | None = None,
    message: str = "Stopped by user",
    worker_name: str | None = None,
    owner_user_id: str | None = None,
    owner_email: str | None = None,
    result: dict[str, Any] | None = None,
) -> bool:
    """Finalize a user Stop instead of requeueing. Return True when held.

    Recovery writers that were about to stamp ``status='queued'`` (stuck
    watchdog, SIGTERM/-15, shutdown drain, transient 5xx) must return when
    this is True. A re-read covers the race where the snapshot predates
    the Stop click.
    """
    if persistence is None:
        return False
    held = row
    if not job_has_user_stop(held):
        try:
            held = await _current_job_row(persistence, project_id, job_key)
        except Exception:
            held = row
        if not job_has_user_stop(held):
            return False
    hold_payload = dict(payload or {})
    if not hold_payload and isinstance((held or {}).get("payload"), dict):
        hold_payload = dict(held.get("payload") or {})
    hold_payload["cancelRequested"] = True
    hold_payload["cancel_requested"] = True
    hold_payload["pause_hold_at"] = _utc_iso()
    hold_payload["pause_hold_by"] = WORKER_NAME
    existing_result = (
        result
        if result is not None
        else (
            dict(held.get("result") or {})
            if isinstance((held or {}).get("result"), dict)
            else {}
        )
    )
    transition_job = dict(held or row or {})
    await _transition_claimed_job(
        persistence,
        transition_job,
        project_id=project_id,
        job_key=job_key,
        status="error",
        progress=max(0, min(int(progress or 0), 100)),
        message=str(message or "").strip() or "Stopped by user",
        active_phase=int(active_phase or (held or {}).get("active_phase") or target_phase or 0)
        or None,
        target_phase=int(target_phase or (held or {}).get("target_phase") or 0) or None,
        cancel_requested=True,
        payload=hold_payload,
        result=existing_result,
        owner_user_id=owner_user_id
        or str((held or {}).get("owner_user_id") or "").strip()
        or None,
        owner_email=owner_email
        or str((held or {}).get("owner_email") or "").strip()
        or None,
    )
    log_event(
        LOGGER,
        logging.WARNING,
        "worker_job_cancelled",
        project_id=project_id,
        job_key=job_key,
        target_phase=target_phase,
        reason="pause_hold",
    )
    return True


def _job_ownership_lost(row: dict | None, claimed_job: dict | None = None) -> bool:
    """True when a running job row no longer belongs to this worker.

    ``repair_stale_running_jobs`` on another pod may have requeued the row
    (status flips to ``queued``, ``worker_name`` cleared) or a second worker
    may have re-claimed it after our heartbeats failed. In both cases the
    local subprocess must stop — stamping the row back would leave two
    workers racing the same job (double generation, double Replicate/xAI
    billing, last-writer-wins terminal status).
    """
    if not isinstance(row, dict):
        return False
    claimed = str(row.get("worker_name") or row.get("claimed_by") or "").strip()
    if claimed and claimed != WORKER_NAME:
        return True
    row_status = str(row.get("status") or "").strip().lower()
    if row_status and row_status not in {"running", "cancel_requested"}:
        return True
    expected_token, expected_version = _job_fence_binding(claimed_job)
    current_token, current_version = _job_fence_binding(row)
    if expected_token and (
        current_token != expected_token or current_version != expected_version
    ):
        return True
    return False


# pipeline/orchestrator.py and the skills it spawns emit human log lines plus marker
# lines that carry structured progress payloads. We sniff for [SUBSTAGE] /
# [ACTIVITY] / [CHECKPOINT] prefixes so the worker can build the rich payload
# the UI consumes without needing a side channel.
#
# Wire format (single line each, key=value pairs after the prefix):
#   [SUBSTAGE] phase=3 stage=3a label="Cast composites"
#   [ACTIVITY] kind=cast id=cast_lyron action=replicate_call model=prunaai/p-image
#   [CHECKPOINT] kind=cast id=cast_lyron status=succeeded path=cast/composites/cast_lyron_ref.png duration_ms=4823
#   [CHECKPOINT] kind=cast id=cast_morgan status=failed error_type=SAFETY_FILTER attempts=3
_MARKER_PATTERN = re.compile(r"^\[(SUBSTAGE|ACTIVITY|CHECKPOINT)\]\s+(.*)$")
_KV_PATTERN = re.compile(r'(\w+)=("([^"]*)"|(\S+))')
# pipeline/orchestrator.py wraps subprocess output with ANSI dim codes and a
# [label] prefix (e.g. "\x1b[2m[sw_generate_frame]\x1b[0m [CHECKPOINT] ...").
# Strip both before marker parsing so [ACTIVITY]/[CHECKPOINT] lines are
# recognised even after wrapping.
_ANSI_RE = re.compile(r'\x1b\[[0-9;]*m')
_LABEL_PREFIX_RE = re.compile(r'^\[[a-z_][a-z0-9_]*\]\s+')
_LEADING_INT_RE = re.compile(r"^-?\d+")


def _parse_marker(text: str) -> tuple[str, dict[str, str]] | None:
    match = _MARKER_PATTERN.match(text)
    if not match:
        return None
    kind = match.group(1)
    body = match.group(2)
    fields: dict[str, str] = {}
    for kv in _KV_PATTERN.finditer(body):
        key = kv.group(1)
        value = kv.group(3) if kv.group(3) is not None else kv.group(4)
        if key:
            fields[key] = value or ""
    return kind, fields


def _safe_marker_int(value: str | None, default: int = 0) -> int:
    text = str(value or "").strip()
    match = _LEADING_INT_RE.match(text)
    if not match:
        return default
    try:
        return int(match.group(0))
    except ValueError:
        return default


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _utc_file_stamp() -> str:
    # Filename-safe UTC stamp: ISO's colons are illegal in Windows paths.
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def _exception_chain(exc: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        chain.append(current)
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return chain


def _has_transient_supabase_5xx_text(*parts: object) -> bool:
    text = "\n".join(str(part or "") for part in parts if part is not None)
    if not text:
        return False
    lower = text.lower()
    has_supabase_marker = any(
        marker in lower
        for marker in (
            "supabase",
            "postgrest",
            "cloudflare",
            "/rest/v1/",
            "/rpc/",
            "morpheuswire_pipeline_jobs",
            "morpheuswire_project",
        )
    )
    if not has_supabase_marker:
        return False
    if _TRANSIENT_SUPABASE_STATUS_RE.search(text):
        return True
    return "transport failed" in lower or "server disconnected" in lower


def _is_transient_supabase_error(exc: BaseException) -> bool:
    for item in _exception_chain(exc):
        if isinstance(item, httpx.HTTPStatusError):
            response = getattr(item, "response", None)
            response_text = ""
            with suppress(Exception):
                response_text = response.text[:1000] if response is not None else ""
            if (
                response is not None
                and response.status_code in _TRANSIENT_SUPABASE_STATUS_CODES
                and _has_transient_supabase_5xx_text(item, getattr(response, "url", ""), response_text)
            ):
                return True
        if isinstance(item, httpx.TransportError) and _has_transient_supabase_5xx_text(item):
            return True
    return _has_transient_supabase_5xx_text(
        *(f"{type(item).__name__}: {item}" for item in _exception_chain(exc))
    )


def _transient_supabase_summary(*parts: object) -> str:
    text = "\n".join(str(part or "") for part in parts if part is not None)
    for line in reversed([line.strip() for line in text.splitlines() if line.strip()]):
        if _has_transient_supabase_5xx_text(line):
            return line[:500]
    return text.strip()[:500]


async def _with_transient_supabase_retry(
    operation: Callable[[], Awaitable[_T]],
    *,
    operation_name: str,
    project_id: str | None = None,
    job_key: str | None = None,
) -> _T:
    for attempt in range(1, WORKER_SUPABASE_TRANSIENT_RETRIES + 1):
        try:
            return await operation()
        except Exception as exc:
            if attempt >= WORKER_SUPABASE_TRANSIENT_RETRIES or not _is_transient_supabase_error(exc):
                raise
            delay = min(
                WORKER_SUPABASE_TRANSIENT_MAX_DELAY_SECONDS,
                WORKER_SUPABASE_TRANSIENT_BASE_DELAY_SECONDS * (2 ** (attempt - 1)),
            )
            log_exception(
                LOGGER,
                "worker_supabase_transient_retry",
                exc,
                level=logging.WARNING,
                operation=operation_name,
                attempt=attempt,
                next_attempt=attempt + 1,
                delay_seconds=round(delay, 2),
                project_id=project_id,
                job_key=job_key,
            )
            if delay > 0:
                await asyncio.sleep(delay)
    raise RuntimeError(f"{operation_name} failed without returning")


async def _requeue_transient_supabase_job(
    persistence,
    job: dict[str, Any],
    *,
    project_id: str,
    job_key: str,
    target_phase: int,
    active_phase: int | None = None,
    progress: int = 0,
    payload: dict[str, Any] | None = None,
    reason: str,
    error_summary: str,
    project_dir: Path | None = None,
    requeue_message: str | None = None,
) -> bool:
    if _authorized_initial_storyatom_launch(job):
        log_event(
            LOGGER, logging.WARNING, "worker_initial_launch_retry_refused",
            project_id=project_id, job_key=job_key, reason=reason,
        )
        return False
    current = None
    try:
        current = await _current_job_row(persistence, project_id, job_key)
    except Exception:
        current = job if isinstance(job, dict) else None
    if await _hold_if_user_stopped(
        persistence,
        current if isinstance(current, dict) else job,
        project_id=project_id,
        job_key=job_key,
        target_phase=target_phase,
        active_phase=active_phase,
        progress=progress,
        payload=payload,
        message="Stopped by user",
        owner_user_id=str(job.get("owner_user_id") or "").strip() or None,
        owner_email=str(job.get("owner_email") or "").strip() or None,
    ):
        return True
    requeue_payload = _clear_dispatch_revision_metadata(dict(payload or {}))
    # Story Atom writes this marker only after its child process has crossed
    # the hard execution deadline. The ordinary periodic tree sync has already
    # stopped by then, so requeueing without an explicit flush leaves the
    # semantic wave frontier only on ephemeral worker disk. A container handoff
    # could then hydrate an older tree and replay paid, completed waves.
    # Persist the tiny marker before releasing the ownership fence. If storage
    # is unavailable, fail closed and let the normal terminal failure path run;
    # silently re-running the whole authoring plan is not a safe recovery.
    if project_dir is not None:
        retry_markers = sorted(
            path
            for path in project_dir.rglob(".morpheuswire_retry_checkpoint.json")
            if path.is_file()
        )
        for extra_name in ("usage.json", "status.json"):
            retry_markers.extend(
                sorted(
                    path
                    for path in project_dir.glob(f"story_atom/*/{extra_name}")
                    if path.is_file()
                )
            )
        try:
            for marker_path in retry_markers:
                marker_rel = marker_path.relative_to(project_dir).as_posix()
                await _with_transient_supabase_retry(
                    lambda marker_path=marker_path, marker_rel=marker_rel: persistence.ensure_asset_synced(
                        project_dir,
                        marker_rel,
                        local_path=marker_path,
                        _skip_ensure_project=True,
                    ),
                    operation_name="persist_recovery_checkpoint",
                    project_id=project_id,
                    job_key=job_key,
                )
                log_event(
                    LOGGER,
                    logging.INFO,
                    "worker_recovery_checkpoint_persisted",
                    project_id=project_id,
                    job_key=job_key,
                    logical_path=marker_rel,
                    reason=reason,
                )
        except Exception as exc:
            log_exception(
                LOGGER,
                "worker_recovery_checkpoint_persist_failed",
                exc,
                project_id=project_id,
                job_key=job_key,
                reason=reason,
                marker_count=len(retry_markers),
            )
            return False
    if project_dir is not None:
        try:
            from pipeline.storyatom.consumption import resolve_presentation_revision

            packaged, _source, _available = resolve_presentation_revision(project_dir)
        except Exception:
            packaged = ""
        packaged = str(packaged or "").strip()
        if packaged:
            requeue_payload["expected_authoring_revision"] = packaged
            requeue_payload["expectedAuthoringRevision"] = packaged
            requeue_payload["current_authoring_revision"] = packaged
            requeue_payload["currentAuthoringRevision"] = packaged
            requeue_payload["revisionState"] = "current"
    interrupted_at = _utc_iso()
    is_supabase_recovery = "supabase" in reason.lower()
    requeue_payload.update(
        {
            "interrupted_at": interrupted_at,
            "interrupted_by": WORKER_NAME,
            "interrupt_reason": reason,
            "recovery": {
                "strategy": "checkpoint_retry",
                "reason": reason,
                "checkpointPreserved": project_dir is not None,
                "scheduledAt": interrupted_at,
                "nextEligibleAt": None,
            },
        }
    )
    # Preserve the legacy Supabase-specific fields for existing dashboards,
    # but never stamp them on xAI/Replicate/Story Atom recovery. That false
    # label previously sent operators down the wrong branch of the search tree.
    if is_supabase_recovery:
        requeue_payload["transient_supabase_retry"] = True
        requeue_payload["transient_supabase_error"] = error_summary[:500]
    else:
        requeue_payload.pop("transient_supabase_retry", None)
        requeue_payload.pop("transient_supabase_error", None)
    next_eligible = datetime.now(timezone.utc) + timedelta(seconds=30)
    requeue_payload["recovery"]["nextEligibleAt"] = next_eligible.isoformat()
    try:
        await _with_transient_supabase_retry(
            lambda: _transition_claimed_job(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                status="queued",
                progress=max(0, min(int(progress or 0), 99)),
                message=requeue_message
                or (
                    "Transient Supabase 5xx interrupted the video job; "
                    "requeued for retry."
                ),
                active_phase=int(active_phase or target_phase or 0) or None,
                target_phase=int(target_phase or 0) or None,
                cancel_requested=False,
                payload=requeue_payload,
                owner_user_id=str(job.get("owner_user_id") or "").strip() or None,
                owner_email=str(job.get("owner_email") or "").strip() or None,
                next_eligible_at=next_eligible.isoformat(),
            ),
            operation_name="requeue_transient_supabase_job",
            project_id=project_id,
            job_key=job_key,
        )
    except Exception as exc:
        log_exception(
            LOGGER,
            "worker_transient_supabase_requeue_failed",
            exc,
            project_id=project_id,
            job_key=job_key,
            target_phase=target_phase,
            reason=reason,
        )
        return False

    recovery_event = (
        "worker_transient_supabase_requeued"
        if is_supabase_recovery
        else "worker_checkpoint_recovery_requeued"
    )
    log_event(
        LOGGER,
        logging.WARNING,
        recovery_event,
        project_id=project_id,
        job_key=job_key,
        target_phase=target_phase,
        reason=reason,
        error_summary=error_summary[:500],
    )
    with suppress(Exception):
        await persistence.append_pipeline_event(
            project_id=project_id,
            event=recovery_event,
            level="warning",
            job_key=job_key,
            message=(
                "Transient Supabase 5xx interrupted the video job; "
                "queued for retry."
                if is_supabase_recovery
                else "A transient dependency interrupted the pipeline; the preserved checkpoint was queued for retry."
            ),
            details={
                "target_phase": target_phase,
                "active_phase": active_phase,
                "reason": reason,
                "error_summary": error_summary[:500],
                "worker_name": WORKER_NAME,
            },
        )
    return True


async def _settle_cancelled_job_hold(
    hold_id: str | None,
    project_id: str,
    job_key: str,
    usage_handle: Any | None,
    expected_authoring_revision: str = "",
) -> None:
    """Charge only durable output and release the rest of a canceled hold."""
    try:
        from core.economy_settlement import settle_failed_job

        resolved_hold = str(hold_id or "").strip()
        if not resolved_hold:
            return
        await settle_failed_job(
            resolved_hold,
            f"{project_id}:{job_key}",
            usage_job_id=usage_handle.id if usage_handle is not None else None,
            expected_authoring_revision=str(expected_authoring_revision or "").strip() or None,
        )
    except Exception as exc:  # noqa: BLE001 - cancellation must still terminate
        LOGGER.warning(
            "economy_cancelled_job_settlement_failed hold=%s project=%s job=%s err=%s",
            hold_id,
            project_id,
            job_key,
            exc,
            exc_info=True,
        )


async def _settle_supervisor_failed_job_hold(job: dict[str, Any]) -> None:
    """Release the exact hold when failure escapes the claimed-job body.

    The normal terminal branches settle with their in-scope usage handle. A
    supervisor exception happens outside that scope, so no exact usage attempt
    is available. ``settle_failed_job(..., usage_job_id=None)`` deliberately
    releases the hold in that case instead of charging unrelated retries of
    the same stable project/job key.
    """
    project_id = str(job.get("project_id") or "").strip()
    job_key = str(job.get("job_key") or job.get("id") or "").strip()
    queue_data = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    hold_id = str(queue_data.get("economy_hold_id") or "").strip()
    if not (project_id and job_key):
        return
    try:
        from core.economy_settlement import settle_failed_job

        if not hold_id:
            return
        await settle_failed_job(
            hold_id,
            f"{project_id}:{job_key}",
            usage_job_id=None,
            expected_authoring_revision=_job_expected_authoring_revision(job) or None,
        )
    except Exception as exc:  # noqa: BLE001 - supervisor must still free its slot
        LOGGER.warning(
            "economy_supervisor_job_settlement_failed hold=%s project=%s job=%s err=%s",
            hold_id,
            project_id,
            job_key,
            exc,
            exc_info=True,
        )


async def _replan_fenced_authoring_transition(
    persistence: Any,
    job: dict[str, Any],
    *,
    project_dir: Path,
    project_id: str,
    job_key: str,
    target_phase: int,
    progress: int,
    expected_authoring_revision: str,
    economy_hold_id: str,
    stderr_tail: list[str],
    stdout_tail: list[str],
) -> dict[str, Any] | None:
    """Atomically turn an A-authored child into a media-only B claim.

    The bridge proves no media child ran by emitting its transition marker
    before returning code 75. A normal first run carries an unbound voucher
    and hold; an exact-revision retry may carry A-bound artifacts but can only
    continue when its authoring output is still A. Only then does one database
    transaction bind the unspent hold (when present) and queue media-only work
    against the output revision while releasing the project fence.
    """
    def _decline(guard: str, **detail: Any) -> None:
        """Name the fail-closed guard that refused this transition.

        Every rejection below used to be a bare ``return None``, so a declined
        replan was indistinguishable from one that never ran: the job just
        hard-failed with ``authoring_revision_replan_required`` and waited for a
        human to press Retry. WARNING level so core.logging write-through puts
        the guard name in morpheuswire_pipeline_events, where it is queryable
        per project instead of only tailable in a deploy log.
        """
        log_event(
            LOGGER,
            logging.WARNING,
            "worker_authoring_revision_auto_replan_declined",
            project_id=project_id,
            job_key=job_key,
            guard=guard,
            expected_authoring_revision=expected_authoring_revision or None,
            **detail,
        )
        return None

    from workers.checkpoint_publication_bridge import registered_checkpoint_job
    if registered_checkpoint_job(job):
        return _decline("registered_publication_requires_atomic_revision_transition")

    transition_match = _AUTHORING_REVISION_TRANSITION_RE.search(
        "\n".join(stdout_tail[-40:] + stderr_tail[-40:])
    )
    if transition_match is None:
        return _decline("transition_marker_absent")
    old_revision = str(transition_match.group("old") or "").strip()
    new_revision = str(transition_match.group("new") or "").strip()
    if (
        not old_revision
        or not new_revision
        or old_revision != expected_authoring_revision
    ):
        return _decline(
            "transition_endpoints_unusable",
            old_revision=old_revision or None,
            new_revision=new_revision or None,
        )

    current_payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    binding_mode = str(
        current_payload.get("authoringSpendBinding")
        or current_payload.get("authoring_spend_binding")
        or ""
    ).strip().lower()
    retry_targets = current_payload.get("retryTargets")
    if not isinstance(retry_targets, list):
        retry_targets = current_payload.get("retry_targets")
    has_retry_targets = bool(
        isinstance(retry_targets, list)
        and any(str(item or "").strip() for item in retry_targets)
    )
    already_media_only = bool(
        current_payload.get("mediaOnly")
        or current_payload.get("media_only")
        or current_payload.get("skipAuthoringOnce")
        or current_payload.get("skip_authoring_once")
    )
    targeted_retry = has_retry_targets and binding_mode != "deferred"
    if targeted_retry or already_media_only:
        # Targeted and media-only retries never run the authoring child. A
        # forged transition marker may not turn their exact A authorization
        # into authority for another revision. Deferred first-run rows can
        # inherit stale retry diagnostics from a prior terminal upsert; their
        # unbound voucher/hold is the authoritative evidence, and those stale
        # keys are stripped from the media-only handoff below.
        return _decline(
            "authoring_child_did_not_run",
            targeted_retry=targeted_retry,
            already_media_only=already_media_only,
        )
    postpaid_unspent_rebind = False
    if not economy_hold_id:
        from pipeline.media.billing import per_item_media_billing_enabled

        if per_item_media_billing_enabled():
            settled_items = await persistence.select_rows(
                "morpheuswire_media_item_charges",
                columns="id",
                filters={
                    "project_id": f"eq.{project_id}",
                    "pipeline_job_id": f"eq.{project_id}:{job_key}",
                    "status": "eq.settled",
                    "limit": "1",
                },
            )
            postpaid_unspent_rebind = not bool(settled_items)
    if binding_mode == "deferred":
        pass
    elif binding_mode == "bound" and old_revision == new_revision:
        pass
    elif binding_mode == "bound" and postpaid_unspent_rebind:
        # Postpaid authorization is a consent/revision fence, not stored
        # value. Before any item settles, a package-only recovery may bind the
        # newly published revision without rolling forward spent authority.
        pass
    else:
        # Bound A may finance A, but never B. Missing binding evidence is also
        # fail-closed so rolling deploys cannot infer authority from a hold.
        return _decline(
            "spend_binding_not_authorized",
            binding_mode=binding_mode or None,
            postpaid_unspent_rebind=postpaid_unspent_rebind,
        )

    from pipeline.ensemble.spend import (
        authorization_database_row,
        bind_spend_authorization_from_gate_approval,
        bind_spend_authorization_for_authoring_transition,
        build_spend_plan,
        stage_spend_required,
    )
    from pipeline.media.items import paid_stage_scopes_for_job
    from pipeline.storyatom.adapter import current_authoring_revision

    tree_revision = str(current_authoring_revision(project_dir) or "").strip()
    if tree_revision != new_revision:
        return _decline(
            "tree_revision_is_not_the_transition_output",
            tree_revision=tree_revision or None,
            new_revision=new_revision,
        )

    plans: list[Any] = []
    required_max_usd = 0.0
    for stage, stage_only in paid_stage_scopes_for_job(
        project_dir, job_key, only=None
    ):
        if not stage_spend_required(
            None,
            stage,
            project_dir=project_dir,
            only=stage_only,
        ):
            continue
        plan = build_spend_plan(
            None,
            stage,
            project_dir=project_dir,
            only=stage_only,
        )
        plan_revision = str(getattr(plan, "authoring_revision", "") or "").strip()
        if plan_revision != new_revision:
            return _decline(
                "spend_plan_revision_mismatch",
                stage=str(stage),
                plan_revision=plan_revision or None,
                new_revision=new_revision,
            )
        plans.append(plan)
        required_max_usd += float(plan.estimated_max_usd or 0.0)
    if not plans:
        return _decline("no_paid_stage_requires_spend")

    if economy_hold_id:
        hold_rows = await persistence.select_rows(
            "morpheuswire_credit_holds",
            columns=(
                "id,pipeline_job_id,status,authoring_revision,estimated_cost_usd,"
                "actual_cost_usd,settled_credits"
            ),
            filters={"id": f"eq.{economy_hold_id}", "limit": "1"},
        )
        hold = hold_rows[0] if hold_rows else None
        if not isinstance(hold, dict):
            return _decline("hold_row_missing", hold_id=economy_hold_id)
        hold_revision = str(hold.get("authoring_revision") or "").strip()
        required_hold_revision = "" if binding_mode == "deferred" else old_revision
        hold_estimated_usd = float(hold.get("estimated_cost_usd") or 0.0)
        if (
            str(hold.get("pipeline_job_id") or "") != f"{project_id}:{job_key}"
            or str(hold.get("status") or "") != "held"
            or hold_revision != required_hold_revision
            or float(hold.get("actual_cost_usd") or 0.0) != 0.0
            or hold.get("settled_credits") is not None
        ):
            return _decline(
                "hold_not_an_unspent_claim_for_this_job",
                hold_id=economy_hold_id,
                hold_status=str(hold.get("status") or "") or None,
                hold_revision=hold_revision or None,
                required_hold_revision=required_hold_revision or None,
            )
        if hold_estimated_usd + 1e-9 < required_max_usd:
            # The hold was sized against revision A; required_max_usd is
            # re-derived from revision B. Authoring is *expected* to change the
            # shot count, so B can legitimately cost more than the voucher the
            # first claim took out. That is not authority to overspend, so the
            # transition still stops here — but the caller requeues instead of
            # dead-ending, which re-dispatches against B and takes a correctly
            # sized hold. Observed 2026-08-21 on frame_generation: hold
            # $1.156 vs required $1.224 hard-failed a recoverable job.
            return _decline(
                "hold_too_small_for_the_new_revision",
                hold_id=economy_hold_id,
                hold_estimated_usd=round(hold_estimated_usd, 6),
                required_max_usd=round(required_max_usd, 6),
                shortfall_usd=round(required_max_usd - hold_estimated_usd, 6),
            )

    for plan in plans:
        if binding_mode == "deferred" and old_revision != new_revision:
            record = bind_spend_authorization_for_authoring_transition(
                project_dir,
                plan,
                input_authoring_revision=old_revision,
                output_authoring_revision=new_revision,
            )
        else:
            record = bind_spend_authorization_from_gate_approval(
                project_dir, plan
            )
        await persistence.upsert_rows(
            "morpheuswire_media_spend_authorizations",
            authorization_database_row(record),
            on_conflict="project_id,stage,plan_hash",
        )

    async def _replan_sync_heartbeat(snapshot: dict[str, int]) -> None:
        still_owned = await _heartbeat_claimed_job(
            persistence,
            job,
            project_id=project_id,
            job_key=job_key,
            progress=progress,
            message=(
                "Publishing authored revision transition "
                f"({snapshot.get('synced', 0)}/{snapshot.get('total', 0)} files)"
            ),
            active_phase=target_phase,
            target_phase=target_phase,
        )
        if not still_owned:
            raise ProjectFenceOwnershipLost(
                f"project fence lost publishing revision {new_revision}"
            )

    await persistence.sync_project_tree(
        project_dir,
        unlink_uploaded=False,
        include_story_atom_store=True,
        heartbeat=_replan_sync_heartbeat,
    )
    if str(current_authoring_revision(project_dir) or "").strip() != new_revision:
        return None

    token, version = _job_fence_binding(job)
    if not token or version is None:
        return None
    replan_payload = dict(job.get("payload") or {})
    replan_payload.update(
        {
            "expected_authoring_revision": new_revision,
            "expectedAuthoringRevision": new_revision,
            "retry_scope_revision": new_revision,
            "retryScopeRevision": new_revision,
            "economy_hold_authoring_revision": new_revision,
            "economyHoldAuthoringRevision": new_revision,
            "mediaOnly": True,
            "media_only": True,
            "skipAuthoringOnce": True,
            "skip_authoring_once": True,
            "authoringRevisionTransition": {
                "input": old_revision,
                "output": new_revision,
            },
            "authoring_revision_transition": {
                "input": old_revision,
                "output": new_revision,
            },
            "authoringSpendBinding": "bound",
            "authoring_spend_binding": "bound",
            "revisionState": "replanned",
            "replanRequired": False,
            "resolutionAction": "execute_current_revision",
            "replanned_at": _utc_iso(),
            "replanned_by": WORKER_NAME,
            "wait_reason": "revision_replanned",
        }
    )
    for stale_key in (
        "failure_cause",
        "failure_detail",
        "dead_lettered",
        "dead_lettered_at",
        "dead_lettered_by",
        "failedItems",
        "failed_items",
        "failedCount",
        "failed_count",
        "retryTargets",
        "retry_targets",
        "failed_items_summary",
    ):
        replan_payload.pop(stale_key, None)
    replanner = getattr(persistence, "replan_pipeline_job_revision_if_owned", None)
    if not callable(replanner):
        return _decline("persistence_cannot_replan")
    transitioned = await replanner(
        project_id=project_id,
        job_key=job_key,
        worker_name=str(job.get("worker_name") or job.get("claimed_by") or WORKER_NAME),
        project_fence_token=token,
        project_fence_version=version,
        hold_id=economy_hold_id or None,
        old_authoring_revision=old_revision,
        new_authoring_revision=new_revision,
        required_max_usd=round(required_max_usd, 6),
        progress=max(0, min(int(progress or 0), 99)),
        message="Authored revision updated; queued media-only execution against the new revision.",
        active_phase=target_phase,
        target_phase=target_phase,
        payload=replan_payload,
    )
    if not transitioned:
        raise ProjectFenceOwnershipLost(
            f"project fence lost replanning {project_id}/{job_key}"
        )
    return {
        "input_authoring_revision": old_revision,
        "output_authoring_revision": new_revision,
        "required_max_usd": round(required_max_usd, 6),
        "stages": [str(plan.stage) for plan in plans],
    }


class JobProgressState:
    """Accumulates rich progress for one running job.

    Owned by the worker loop; the streaming readers feed it markers, the
    update task reads it to build the Supabase payload. Nothing here is
    serialised cross-process — if the worker dies, the next claim rebuilds
    state from manifest + Supabase storage.
    """

    def __init__(self, *, target_phase: int) -> None:
        self.target_phase = target_phase
        self.sub_stage: dict[str, str] | None = None
        self.current_activity: dict[str, Any] | None = None
        self.last_completed: dict[str, Any] | None = None
        self.completed_items: list[dict[str, Any]] = []
        self.failed_items: list[dict[str, Any]] = []
        self.completed_keys: set[str] = set()
        self.started_at = _utc_iso()
        self.sync_requested = False
        # Successful media checkpoints are published independently. Keeping
        # exact paths avoids making one finished frame wait behind a full
        # project-tree walk before Studio can paint its thumbnail.
        self.pending_sync_paths: list[str] = []
        self._pending_sync_path_set: set[str] = set()
        # CHECKPOINT markers are only intents until their bytes and the
        # production-state pointer are in cloud storage. Keep a separate
        # queue so the worker can publish a durable Story Atom event only
        # after both uploads have succeeded.
        self.pending_checkpoint_events: list[dict[str, str]] = []
        self.dirty = True
        self.carry_payload: dict[str, Any] = {}

    def _key(self, fields: dict[str, str]) -> str:
        return f"{fields.get('kind','')}::{fields.get('id','')}"

    def apply_substage(self, fields: dict[str, str]) -> None:
        self.sub_stage = {
            "phase": fields.get("phase", str(self.target_phase)),
            "stage": fields.get("stage", ""),
            "label": fields.get("label", ""),
            "startedAt": _utc_iso(),
        }
        # A new sub-stage clears any stale "currently doing X" indicator that
        # would otherwise hang around if the prior sub-stage didn't emit a
        # final CHECKPOINT (e.g. validation steps that finish in bulk).
        self.current_activity = None
        self.dirty = True

    def apply_activity(self, fields: dict[str, str]) -> None:
        next_identity = (
            fields.get("kind", ""),
            fields.get("id", ""),
            fields.get("action", ""),
            fields.get("model", ""),
        )
        current_identity = None
        if isinstance(self.current_activity, dict):
            current_identity = (
                str(self.current_activity.get("kind") or ""),
                str(self.current_activity.get("id") or ""),
                str(self.current_activity.get("action") or ""),
                str(self.current_activity.get("model") or ""),
            )
        # Story Atom publishes periodic elapsed-time ACTIVITY markers while a
        # single vendor child is running.  They are lease/liveness updates, not
        # new activities.  Preserve the original boundary so reconnecting
        # clients and recovery diagnostics see the real age of this branch
        # rather than a timestamp that jumps forward every heartbeat.
        started_at = (
            str(self.current_activity.get("startedAt") or "")
            if current_identity == next_identity and self.current_activity
            else ""
        ) or _utc_iso()
        self.current_activity = {
            "kind": fields.get("kind", ""),
            "id": fields.get("id", ""),
            "action": fields.get("action", ""),
            "model": fields.get("model", ""),
            "detail": fields.get("detail", ""),
            "done": _safe_marker_int(fields.get("done"), 0),
            "total": _safe_marker_int(fields.get("total"), 0),
            "startedAt": started_at,
        }
        self.dirty = True

    def apply_checkpoint(self, fields: dict[str, str]) -> None:
        status = (fields.get("status") or "succeeded").lower()
        entry = {
            "kind": fields.get("kind", ""),
            "id": fields.get("id", ""),
            "status": status,
            "path": fields.get("path", ""),
            "model": fields.get("model", ""),
            "errorType": fields.get("error_type", ""),
            "attempts": _safe_marker_int(fields.get("attempts"), 1),
            "durationMs": _safe_marker_int(fields.get("duration_ms"), 0),
            "completedAt": _utc_iso(),
        }
        key = self._key(fields)
        if status == "succeeded":
            if key not in self.completed_keys:
                self.completed_keys.add(key)
                self.completed_items.append(entry)
                # Trim oldest first to stay under the JSONB row size budget.
                if len(self.completed_items) > MAX_COMPLETED_ITEMS:
                    drop = len(self.completed_items) - MAX_COMPLETED_ITEMS
                    for stale in self.completed_items[:drop]:
                        self.completed_keys.discard(self._key({"kind": stale["kind"], "id": stale["id"]}))
                    self.completed_items = self.completed_items[drop:]
            self.last_completed = entry
            checkpoint_path = str(entry.get("path") or "").strip().lstrip("./")
            if checkpoint_path:
                if checkpoint_path not in self._pending_sync_path_set:
                    self._pending_sync_path_set.add(checkpoint_path)
                    self.pending_sync_paths.append(checkpoint_path)
                self.pending_checkpoint_events.append({
                    "kind": str(entry.get("kind") or ""),
                    "id": str(entry.get("id") or ""),
                    "status": status,
                    "path": checkpoint_path,
                })
                self.sync_requested = True
        else:
            self.failed_items.append(entry)
        # Once an item finishes the "now doing" pointer should stop pointing
        # at it — UI looks weird if "Currently: cast_lyron" lingers next to
        # "Last completed: cast_lyron".
        if (
            self.current_activity
            and self.current_activity.get("kind") == entry["kind"]
            and self.current_activity.get("id") == entry["id"]
        ):
            self.current_activity = None
        self.dirty = True

    def take_pending_sync_paths(self) -> list[str]:
        paths = self.pending_sync_paths
        self.pending_sync_paths = []
        self._pending_sync_path_set.clear()
        return paths

    def restore_pending_sync_paths(self, paths: Sequence[str]) -> None:
        for raw_path in paths:
            path = str(raw_path or "").strip().lstrip("./")
            if path and path not in self._pending_sync_path_set:
                self._pending_sync_path_set.add(path)
                self.pending_sync_paths.append(path)
        if self.pending_sync_paths:
            self.sync_requested = True

    def take_pending_checkpoint_events(self) -> list[dict[str, str]]:
        events = self.pending_checkpoint_events
        self.pending_checkpoint_events = []
        return events

    def restore_pending_checkpoint_events(self, events: Sequence[dict[str, str]]) -> None:
        self.pending_checkpoint_events = [*events, *self.pending_checkpoint_events]
        if events:
            self.sync_requested = True

    def absorb(self, marker_kind: str, fields: dict[str, str]) -> None:
        if marker_kind == "SUBSTAGE":
            self.apply_substage(fields)
        elif marker_kind == "ACTIVITY":
            self.apply_activity(fields)
        elif marker_kind == "CHECKPOINT":
            self.apply_checkpoint(fields)

    def snapshot_payload(self, *, target_phase: int, cancel_requested: bool = False) -> dict[str, Any]:
        self.dirty = False
        snapshot = {
            "phaseNumbers": [target_phase],
            "cancelRequested": cancel_requested,
            "workerName": WORKER_NAME,
            "workerOrigin": WORKER_ORIGIN,
            "subStage": self.sub_stage,
            "currentActivity": self.current_activity,
            "lastCompleted": self.last_completed,
            "completedItems": list(self.completed_items[-50:]),
            "failedItems": list(self.failed_items[-25:]),
            "completedCount": len(self.completed_items),
            "failedCount": len(self.failed_items),
            "phaseStartedAt": self.started_at,
        }
        if self.carry_payload:
            snapshot.update(self.carry_payload)
        return snapshot


_STORY_ATOM_PROGRESS_JOB_KEYS = frozenset({
    "atom_outline", "skeleton_generation", "script_generation",
})


async def _append_story_atom_checkpoint_event(
    persistence: Any,
    *,
    project_id: str,
    owner_user_id: str,
    job_id: str,
    job_key: str,
    target_phase: int,
    checkpoint: dict[str, str],
) -> None:
    """Append an owner-scoped, idempotent event for a cloud-committed step.

    Callers must invoke this only after the checkpoint object and authoritative
    production-state pointer have both been durably uploaded. Marker content is
    untrusted, so the event contains only a bounded type and optional opaque
    step label; it never includes checkpoint paths or graph content.
    """
    project = str(project_id or "").strip()
    owner = str(owner_user_id or "").strip()
    job = str(job_id or "").strip()
    if not project or not owner or not job:
        raise ValueError("Story Atom progress event requires trusted project, owner, and job identity")
    # These values originate from the claimed durable job row. Parse UUIDs to
    # reject malformed payload values before calling the privileged RPC.
    owner_uuid = str(uuid.UUID(owner))
    job_uuid = str(uuid.UUID(job))
    step_kind = re.sub(r"[^A-Za-z0-9_.:-]", "", str(checkpoint.get("kind") or ""))[:48] or "step"
    raw_step_id = str(checkpoint.get("id") or "")
    step_id = raw_step_id[:96] if re.fullmatch(r"[A-Za-z0-9_.:-]{1,96}", raw_step_id) else ""
    rel_path = str(checkpoint.get("path") or "").strip().replace("\\", "/")
    digest = hashlib.sha256(
        f"{job_uuid}\0{step_kind}\0{step_id}\0{rel_path}".encode("utf-8")
    ).hexdigest()
    await persistence.rpc(
        "morpheuswire_append_progressive_project_event",
        {
            "p_project_id": project,
            "p_owner_user_id": owner_uuid,
            "p_event_id": f"story_atom:{job_uuid}:{digest}",
            "p_kind": "story_atom",
            "p_operation_id": str(job_key or "")[:80],
            "p_metadata": {
                "format": "ms.story_atom_step_completed/v1",
                "stepType": step_kind,
                "stepLabel": step_id or step_kind.replace("_", " ").title(),
                "status": "succeeded",
                "targetPhase": int(target_phase),
            },
        },
    )


async def _sync_checkpoint_batch_and_publish_story_events(
    persistence: Any,
    project_dir: Path,
    *,
    checkpoint_paths: Sequence[str],
    checkpoint_events: Sequence[dict[str, str]],
    project_id: str,
    owner_user_id: str,
    job_id: str,
    job_key: str,
    target_phase: int,
) -> dict[str, int]:
    """Upload checkpoint bytes and pointer before publishing UI events."""
    synced_paths: set[str] = set()
    synced = 0
    for rel in checkpoint_paths:
        local_path = project_dir / rel
        if not local_path.is_file():
            continue
        await persistence.ensure_asset_synced(
            project_dir, rel, local_path=local_path, _skip_ensure_project=True,
        )
        synced += 1
        synced_paths.add(rel)

    production_rel = "graph/production_state.json"
    production_path = project_dir / production_rel
    production_pointer_synced = production_path.is_file()
    if production_pointer_synced:
        await persistence.ensure_asset_synced(
            project_dir, production_rel, local_path=production_path,
            _skip_ensure_project=True,
        )
        synced += 1

    eligible_events = [
        event for event in checkpoint_events
        if event.get("status") == "succeeded" and event.get("path") in synced_paths
    ]
    if eligible_events and not production_pointer_synced:
        raise RuntimeError("Story Atom checkpoint event requires a durable production-state pointer")
    for checkpoint_event in eligible_events:
        await _append_story_atom_checkpoint_event(
            persistence,
            project_id=project_id,
            owner_user_id=owner_user_id,
            job_id=job_id,
            job_key=job_key,
            target_phase=target_phase,
            checkpoint=checkpoint_event,
        )
    return {
        "synced": synced,
        "total": len(checkpoint_paths) + int(production_pointer_synced),
        "published_events": len(eligible_events),
    }


class StuckProgressWatchdog:
    """Detect a live subprocess that keeps heartbeating without progress.

    The database row's ``updated_at`` can stay fresh because the worker parent
    process is alive, even while the child process is hung in one asset call.
    This watchdog watches semantic progress instead: phase, percent, visible
    message, current item, and checkpoint counters. When that signature is
    unchanged for the threshold, the owning worker can stop the child and
    requeue the job from checkpoints without creating a duplicate runner.
    """

    def __init__(
        self,
        *,
        target_phase: int,
        threshold_seconds: float,
        enabled_phases: set[int],
    ) -> None:
        self.target_phase = int(target_phase or 0)
        self.threshold_seconds = max(0.0, float(threshold_seconds or 0.0))
        self.enabled_phases = set(enabled_phases)
        self.last_signature: str | None = None
        self.last_changed_at: float | None = None

    def enabled(self) -> bool:
        return self.threshold_seconds > 0 and self.target_phase in self.enabled_phases

    @staticmethod
    def _stable_activity(value: Any) -> dict[str, Any] | None:
        if not isinstance(value, dict):
            return None
        detail = str(value.get("detail") or "")
        # Story Atom emits an elapsed-time marker while its child process is
        # silent so the parent can continue publishing lease heartbeats.  The
        # changing elapsed value is proof of process liveness, not proof that
        # the graph, checkpoint, or provider work advanced.  Keeping it in the
        # semantic signature lets a hung vendor evade recovery forever.
        if (
            str(value.get("kind") or "") == "storyatom"
            and str(value.get("id") or "") == "vendor"
            and str(value.get("action") or "") == "running"
            and re.fullmatch(r"elapsed_\d+s", detail)
        ):
            detail = "elapsed_liveness"
        return {
            "kind": str(value.get("kind") or ""),
            "id": str(value.get("id") or ""),
            "action": str(value.get("action") or ""),
            "model": str(value.get("model") or ""),
            "detail": detail,
            "status": str(value.get("status") or ""),
            "path": str(value.get("path") or ""),
            "attempts": value.get("attempts"),
            "done": value.get("done"),
            "total": value.get("total"),
        }

    def signature(
        self,
        *,
        active_phase: int,
        progress: int,
        message: str,
        payload: dict[str, Any],
    ) -> str:
        sub_stage = payload.get("subStage") if isinstance(payload, dict) else None
        if isinstance(sub_stage, dict):
            stable_sub_stage = {
                "phase": str(sub_stage.get("phase") or ""),
                "stage": str(sub_stage.get("stage") or ""),
                "label": str(sub_stage.get("label") or ""),
            }
        else:
            stable_sub_stage = None
        artifact_progress = (
            dict(payload.get("artifactProgress") or {})
            if isinstance(payload, dict)
            and isinstance(payload.get("artifactProgress"), dict)
            else None
        )
        if artifact_progress and int(artifact_progress.get("phase") or 0) <= 3:
            # Story Atom's production-state file is also a lease/liveness
            # checkpoint during authoring.  Its mtime can advance every sync
            # while the story graph and authored counts remain unchanged.
            # Treating that timestamp as semantic progress defeats this
            # watchdog in exactly the phases where a silent vendor can hang.
            # Media phases retain byte/mtime evidence because a partially
            # written image/video is real provider progress before settlement.
            artifact_progress.pop("latestMtimeNs", None)
            artifact_progress.pop("bytes", None)
        stable = {
            "activePhase": int(active_phase or 0),
            "progress": int(progress or 0),
            "message": str(message or ""),
            "subStage": stable_sub_stage,
            "currentActivity": self._stable_activity(payload.get("currentActivity")),
            "lastCompleted": self._stable_activity(payload.get("lastCompleted")),
            "completedCount": int(payload.get("completedCount") or 0),
            "failedCount": int(payload.get("failedCount") or 0),
            "artifactProgress": artifact_progress,
        }
        return json.dumps(stable, sort_keys=True, separators=(",", ":"))

    def observe(
        self,
        *,
        active_phase: int,
        progress: int,
        message: str,
        payload: dict[str, Any],
        now_seconds: float | None = None,
    ) -> tuple[bool, float, str]:
        if not self.enabled():
            return False, 0.0, ""
        now = time.monotonic() if now_seconds is None else float(now_seconds)
        signature = self.signature(
            active_phase=active_phase,
            progress=progress,
            message=message,
            payload=payload,
        )
        if self.last_signature != signature:
            self.last_signature = signature
            self.last_changed_at = now
            return False, 0.0, signature
        if self.last_changed_at is None:
            self.last_changed_at = now
            return False, 0.0, signature
        idle_seconds = max(0.0, now - self.last_changed_at)
        return idle_seconds >= self.threshold_seconds, idle_seconds, signature


_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Bearer / api-key headers and query params, plus the provider key shapes
    # that actually appear in these tails (xAI `xai-`, Replicate `r8_`).
    re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._\-]{8,}"),
    re.compile(r"(?i)\b(api[-_]?key|apikey|authorization|token|secret|password)"
               r"(\s*[:=]\s*|\"\s*:\s*\"?)([A-Za-z0-9._\-]{8,})"),
    re.compile(r"\bxai-[A-Za-z0-9]{16,}"),
    re.compile(r"\br8_[A-Za-z0-9]{16,}"),
    re.compile(r"\bey[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
)


def _redact_secrets(text: str) -> str:
    """Blank credential-shaped substrings so a tail can be persisted safely."""
    cleaned = str(text or "")
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub(lambda m: m.group(0)[: m.start(0) - m.start(0)] + "[REDACTED]", cleaned)
    return cleaned


async def _stream_subprocess_output(
    stream: asyncio.StreamReader | None,
    *,
    level: int,
    event: str,
    project_id: str,
    job_key: str,
    progress_state: JobProgressState | None = None,
    tail_buffer: list[str] | None = None,
    tail_limit: int = 40,
    private_director: bool = False,
) -> None:
    if stream is None:
        return
    while True:
        line = await stream.readline()
        if not line:
            return
        text = line.decode(errors="ignore").rstrip()
        if not text:
            continue
        if progress_state is not None and not private_director:
            cleaned = _LABEL_PREFIX_RE.sub("", _ANSI_RE.sub("", text))
            marker = _parse_marker(cleaned)
            if marker is not None:
                marker_kind, fields = marker
                progress_state.absorb(marker_kind, fields)
                # Markers are noisy in logs; drop them down to DEBUG and skip
                # the standard subprocess line event so Railway log search
                # stays focused on the model/skill output.
                log_event(
                    LOGGER,
                    logging.DEBUG,
                    f"worker_pipeline_{marker_kind.lower()}",
                    project_id=project_id,
                    job_key=job_key,
                    **{k: fields.get(k, "") for k in ("phase", "stage", "label", "kind", "id", "action", "status", "model", "error_type")},
                )
                continue
        if tail_buffer is not None:
            tail_buffer.append(text)
            if len(tail_buffer) > tail_limit:
                # Rolling window — drop the oldest lines so we keep the last
                # `tail_limit` entries only. Used to fingerprint failure
                # shapes for the stuck-retry circuit breaker.
                del tail_buffer[: len(tail_buffer) - tail_limit]
        extra_fields: dict[str, Any] = {
            "line_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "line_chars": len(text),
        }
        if level >= logging.WARNING or os.getenv("MORPHEUSWIRE_LOG_RAW_OUTPUT") == "1":
            sanitized = _redact_secrets(text[:1000])
            extra_fields["line_text"] = sanitized
            extra_fields["message"] = sanitized
        log_event(
            LOGGER,
            level,
            event,
            project_id=project_id,
            job_key=job_key,
            **extra_fields,
        )


# Event name strings are inlined at log_event call sites so the registry
# scan in tests/test_event_name_registry.py can see them as literals.

# Circuit breaker: after N consecutive failures with the same stderr
# fingerprint the worker refuses to re-run the job. Three is deliberate —
# one is noise, two is bad luck, three means the subprocess is stuck in
# the same error and burning worker-hours + LLM spend retrying. Counter
# + hash live on the job row's `payload.circuit_breaker` so the check
# survives worker restarts. Reset the moment a different error shape or
# a success shows up, so transient hiccups don't quarantine healthy jobs.
CIRCUIT_BREAKER_MAX_SAME_FAILURES = int(
    os.getenv("MORPHEUSWIRE_WORKER_MAX_SAME_FAILURES") or "3"
)
# Extended breaker: some bugs (e.g. MISSING_APPEARS_IN) produce a *different*
# stderr signature on every retry, so the same-signature breaker never trips.
# Quarantine also when total failures or distinct signatures cross a threshold
# within a single job session.
CIRCUIT_BREAKER_MAX_TOTAL_FAILURES = int(
    os.getenv("MORPHEUSWIRE_WORKER_MAX_TOTAL_FAILURES") or "10"
)
CIRCUIT_BREAKER_MAX_DISTINCT_SIGNATURES = int(
    os.getenv("MORPHEUSWIRE_WORKER_MAX_DISTINCT_SIGNATURES") or "5"
)
REPEATED_FAILURE_ALERT_MIN_COUNT = max(
    2,
    int(os.getenv("MORPHEUSWIRE_WORKER_REPEATED_FAILURE_ALERT_MIN_COUNT") or "2"),
)


def _read_circuit_breaker(job: dict) -> dict[str, Any]:
    """Return the circuit-breaker dict from a pipeline_jobs row's payload.

    The shape is always {"signature": <hash>, "same_count": <int>, ...} —
    callers downstream use those two fields. Missing or malformed payloads
    yield an empty dict so the job can run without the quarantine check
    tripping on its first go.
    """
    payload = job.get("payload") or {}
    if not isinstance(payload, dict):
        return {}
    breaker = payload.get("circuit_breaker")
    if not isinstance(breaker, dict):
        return {}
    return breaker


def _should_alert_repeated_failure(signature: str, same_count: int) -> bool:
    return bool(signature) and int(same_count or 0) >= REPEATED_FAILURE_ALERT_MIN_COUNT


def _compute_stderr_signature(lines: list[str], *, width: int = 20) -> str:
    """Fingerprint the tail of stderr for stuck-retry detection.

    Strips timestamps, pid-like numbers, and paths with variable prefixes so
    a run that fails the same way in a different project dir still hashes
    identically. Returns a short hex digest; an empty tail returns "" so
    the caller treats it as no-signal rather than a false match.
    """
    if not lines:
        return ""
    tail = lines[-width:]
    normalised: list[str] = []
    for raw in tail:
        stripped = re.sub(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b", "<ts>", raw)
        stripped = re.sub(r"\b(?:PID|pid)[=:\s]+\d+\b", "<pid>", stripped)
        stripped = re.sub(r"0x[0-9a-fA-F]{6,}", "<hex>", stripped)
        stripped = re.sub(r"[A-Za-z]:\\[^\s]+|/[^\s]+/", "<path>/", stripped)
        # Schema-validation errors quote the model's generated text and the
        # offending float ('<prose…> is too long', '-1.2 is less than…'), so
        # the same failure hashed differently every attempt and
        # same_failure_count never advanced past 1 (2026-07-14 drive).
        # Long quoted literals and float values are content, not shape.
        stripped = re.sub(r"'[^']{12,}'", "'<str>'", stripped)
        stripped = re.sub(r"-?\b\d+\.\d+\b", "<num>", stripped)
        stripped = stripped.strip()
        if stripped:
            normalised.append(stripped)
    if not normalised:
        return ""
    import hashlib
    digest = hashlib.sha1("\n".join(normalised).encode("utf-8", errors="ignore")).hexdigest()
    return digest[:16]


# ---------------------------------------------------------------------------
# Failure classification (Fix 3A / Pillar 2.4D)
# ---------------------------------------------------------------------------
#
# Turn a raw subprocess stderr tail + return_code into one of a closed set of
# semantic failure buckets. Pure function — no I/O, no side effects — so it
# can be unit-tested in isolation (see
# tests/test_worker_failure_classification.py). The downstream consumers
# (pipeline_jobs.payload.failure_cause + the morpheuswire_pipeline_events row
# emitted at the failure site) use the bucket name verbatim. See
# docs/03-runbooks/Deploy.md and the graph-v5 contract.
#
# Precedence is EXPLICIT and ORDERED: callers rely on pydantic_validation
# winning over replicate_api when both signatures appear in the same stderr
# (a Replicate call feeding into a ValidationError). Dict insertion order
# would technically preserve this under Python 3.7+ but the contract is
# stronger when the order lives in code review.

_FAILURE_PYDANTIC_MARKERS: tuple[str, ...] = (
    "pydantic.validationerror",
    "pydantic_core._pydantic_core.validationerror",
    "graph contract validation failed",
)
_FAILURE_PROVIDER_TRANSIENT_MARKERS: tuple[str, ...] = (
    "modelratelimiterror",
    "service is currently unavailable due to high demand",
    "please try again later",
    "rate limit",
    " 429",
    "\n429",
)
_FAILURE_REPLICATE_MARKERS: tuple[str, ...] = (
    "replicate.exceptions.replicateerror",
    "replicate prediction failed",
    "prediction.error",
)
_FAILURE_XAI_MARKERS: tuple[str, ...] = (
    "openai.apierror",
    "openai.apitimeouterror",
    "openai.ratelimiterror",
    "openai.apiconnectionerror",
    "xai_client",
    "xai.error",
    "grok-imagine",
)
_FAILURE_OOM_MARKERS: tuple[str, ...] = (
    "memoryerror",
)
_FAILURE_DISK_FULL_MARKERS: tuple[str, ...] = (
    "oserror: [errno 28]",
    "no space left on device",
)
_AUTHORING_REVISION_TRANSITION_RE = re.compile(
    r"AUTHORING_REVISION_TRANSITION\s+old=(?P<old>\S+)\s+new=(?P<new>\S+)",
    re.IGNORECASE,
)
# Phase-3 graph validators raise RuntimeError("Phase 3 video-direction
# validation failed...") and similar shapes (cast continuity, dialogue
# duration, scene-pack alignment). These are RECOVERABLE gates, not
# crashes — operator should fix the flagged content via chat agent and
# re-approve. Bucket them under `graph_validation` so the UI can render
# an actionable "needs your input" banner instead of "unknown failure".
_FAILURE_GRAPH_VALIDATION_MARKERS: tuple[str, ...] = (
    "phase 3 video-direction validation failed",
    "phase 3 graph validation failed",
    "phase 3 dialogue validation failed",
    "phase 3 cast continuity validation failed",
    "graph_validate_video_direction",
    "graph_validate_dialogue",
    "graph_validate_continuity",
    "graph_validate_contracts",
    "[pipeline halt]",
    "validator reported:",
)


def _humanize_validator_message(detail: str) -> str:
    """Translate validator-speak into plain English a beta user can act on.

    The validators emit operator-targeted copy with internal node IDs
    ("dlg_009"), Grok model specifics ("Grok model maximum of 10s"),
    and CLI flags ("--fix"). End users have no shared vocabulary for
    any of that. This catches the recognizable patterns and rewrites
    them into "ask Morpheus to do X" copy. Falls back to the original
    string if no pattern matches — better noise than nothing.
    """
    if not detail:
        return ""
    text = detail.strip()
    lowered = text.lower()

    # Dialogue-too-long: "Node ID: dlg_009 — Calculated duration 12s
    # exceeds Grok model maximum of 10s by 2s..."
    if "calculated duration" in lowered and "exceeds" in lowered:
        # Try to extract the seconds-over count for natural framing.
        import re as _re
        over_match = _re.search(r"by\s*(\d+)s", text)
        seconds_over = over_match.group(1) if over_match else None
        node_match = _re.search(r"node\s*id[:\s]+([a-z0-9_]+)", text, _re.IGNORECASE)
        node = node_match.group(1) if node_match else "a piece of dialogue"
        over_phrase = f"about {seconds_over} second{'s' if seconds_over != '1' else ''} too long" if seconds_over else "longer than the video step allows"
        return (
            f"One dialogue line ({node}) is {over_phrase} for the video step. "
            f"Open Morpheus chat in apply mode and ask it to shorten that dialogue, "
            f"then approve the skeleton again."
        )

    # Pose / composition reuse
    if "pose signature" in lowered and "reused" in lowered:
        return (
            "Two frames in one scene are using the exact same camera pose. "
            "Ask Morpheus to vary one of them so the scene reads with motion."
        )

    # Missing composition / directing payloads
    if "missing required video direction data" in lowered or "missing composition" in lowered:
        return (
            "One or more frames are missing camera/composition details. "
            "Ask Morpheus to fill in the missing camera direction for the flagged frame, "
            "then approve the skeleton again."
        )

    # Cast bible mismatch
    if "cast" in lowered and ("bible" in lowered or "alignment" in lowered) and "fail" in lowered:
        return (
            "A character's description doesn't match between the outline and the bible. "
            "Ask Morpheus to align the cast description across both, then approve again."
        )

    # No story source (Phase 0 / Phase 1 preflight)
    if "no story source" in lowered:
        return (
            "No script or treatment was uploaded. Add a source file in onboarding, "
            "then start the build again."
        )

    # Phase 6 video clip absence — the gate fires when generation produces
    # no .mp4 clips at all (transient Replicate failure, quota, etc.).
    # Surface a retry hint instead of operator-only "Quality gate Phase 6: N
    # issue(s) found:" jargon.
    if "quality gate phase 6" in lowered or (
        "phase 6" in lowered
        and ("issue" in lowered or "missing" in lowered)
    ):
        return (
            "Video generation didn't produce any clips this attempt. "
            "Hit Retry on the build — this is usually a transient model hiccup."
        )

    # Phase 4 reference / cast composite gate.
    if "quality gate phase 4" in lowered:
        return (
            "Reference image generation hit a snag. Hit Retry on the build "
            "to rerun the reference generation step."
        )

    # Default: strip [PIPELINE HALT] prefix + Re-run with --fix… footer so
    # the operator-only hints don't leak.
    cleaned = text
    cleaned = cleaned.replace("[PIPELINE HALT]", "").strip(" -—")
    cleaned = re.sub(r"\s*Re-run with --fix.*$", "", cleaned, flags=re.IGNORECASE | re.DOTALL).strip()
    cleaned = re.sub(r"\s*Validator reported:\s*", " ", cleaned, flags=re.IGNORECASE).strip()
    return cleaned or text
# `pipeline.runtime.log.fail()` print()s "FAIL: ..." to stdout and sys.exit(1)
# (the function lived in pipeline.legacy_runner before B.2 slice 2 — moved
# with the log helpers), so these markers will only show up in the stdout
# corpus. The bucket distinguishes a deterministic pipeline-level abort
# (missing skeleton, unmet prerequisite, etc.) from a random Python
# exception — operators should treat the message verbatim as the actionable
# diagnosis.
_FAILURE_MEDIA_PATH_MARKERS: tuple[str, ...] = (
    "non-canonical",
    "validate_graph_media_path",
    "media path for",
)
_FAILURE_PIPELINE_FAIL_MARKERS: tuple[str, ...] = (
    "fail: phase",
    "fail: prerequisite not met",
    "fail: cannot run phase",
    "fail: project_manifest.json",
    "fail: onboarding_config.json",
    "fail: no story source",
    "fail: could not detect any scenes",
    "fail: prompt file not found",
    "fail: server did not come up",
)
# Pydantic v2 error-header line: "<N> validation error[s] for <ClassName>".
_PYDANTIC_HEADER_RE = re.compile(
    r"(\d+)\s+validation\s+error[s]?\s+for\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.IGNORECASE,
)
_PYDANTIC_TYPE_SUFFIX_RE = re.compile(r"\s*\[type=[^\]]*\]\s*$")


# Phase-4 partial checkpoint (2026-04-24): pipeline/orchestrator.py exits 42 when
# Phase 4's reference-asset gate detects a partial checkpoint and writes
# `manifest.phase_4.status='blocked'` via block_phase(). The worker MUST
# treat this as a terminal, classified failure (not "unknown") so the UI
# surfaces an actionable banner and the retry behavior matches an
# explicit clear-failure + retry rather than the previous infinite
# catch-up loop.
_PHASE_4_REFERENCES_BLOCKED_EXIT_CODE = 42
# Phase-6 video block: every clip generation failed (typically a Replicate
# outage / API key revocation). Same shape as the phase-4 partial checkpoint —
# manifest is stamped phase_6.status='blocked' before the deterministic exit.
_PHASE_6_VIDEO_BLOCKED_EXIT_CODE = 43


_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_LOG_PREFIX_RE = re.compile(r"^\s*\[\d{2}:\d{2}:\d{2}\]\s*")
# A Python traceback's final exception line, e.g. ``ValueError: bad``,
# ``RuntimeError: ...`` or a fully-qualified
# ``pipeline.ensemble.spend.SpendAuthorizationError: ...``. Anchored at
# column 0 (traceback frames are indented; the exception line is not) so it
# survives even when the exception message is a multi-line dict/JSON whose
# last physical line is a bare ``}``.
_EXCEPTION_LINE_RE = re.compile(
    r"^(?:[A-Za-z_]\w*\.)*[A-Za-z_]\w*(?:Error|Exception)(?::|\b)"
)
# Lines carrying no diagnostic text — only closing brackets/quotes/commas
# (the tail of a pretty-printed dict/JSON). Never a useful one-line summary.
_STRUCTURAL_ONLY_RE = re.compile(r"^[\s)\]}\"',]*$")


def ingest_media_cli_report(
    stdout_tail: list[str],
    progress_state: JobProgressState,
) -> dict[str, Any] | None:
    """Absorb ``pipeline.media.cli``'s trailing JSON report into job progress.

    Media renders do not emit CHECKPOINT markers. Their only structured
    result is the pretty-printed WorkflowReport dumped on stdout just
    before exit 1. Without this, failedItems stays empty and the operator
    message degrades to the last httpx INFO line.
    """
    if not stdout_tail:
        return None
    text = "\n".join(stdout_tail).strip()
    # The media CLI prints a pretty JSON report and may then print a usage
    # line. Earlier stdout can also contain JSON-shaped progress messages.
    # Decode every plausible object start and keep the last workflow-shaped
    # object instead of assuming the first ``{`` and last ``}`` belong
    # together.
    decoder = json.JSONDecoder()
    report: dict[str, Any] | None = None
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            candidate, _end = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        if not isinstance(candidate, dict):
            continue
        if isinstance(candidate.get("failed"), list):
            report = candidate
        elif isinstance(candidate.get("failures"), list) and (
            "itemErrors" in candidate or "operation" in candidate
        ):
            report = candidate
    if report is None:
        return None
    if not isinstance(report, dict):
        return None
    failed = report.get("failed")
    if not isinstance(failed, list):
        failures = report.get("failures")
        item_errors = report.get("itemErrors")
        if not isinstance(failures, list):
            return None
        if not isinstance(item_errors, dict):
            item_errors = {}
        failed = [
            {
                "id": str(item_id),
                "error": str(item_errors.get(item_id) or "render failed"),
            }
            for item_id in failures
            if str(item_id or "").strip()
        ]
    report_kind = str(report.get("kind") or report.get("operation") or "").strip().lower()
    item_kind = {
        "clip_generation": "clip",
        "video_generation": "clip",
        "image_generation": "frame",
        "frame_generation": "frame",
        "page_generation": "page",
        "reference_generation": "reference",
        "reference_build": "reference",
    }.get(report_kind, "media")
    for item in failed:
        if isinstance(item, dict):
            item_id = str(item.get("id") or item.get("cid") or "").strip()
            error = str(item.get("error") or item.get("detail") or "render failed").strip()
        else:
            item_id = str(item or "").strip()
            error = "render failed"
        if not item_id:
            continue
        already = any(
            str(existing.get("id") or "") == item_id
            for existing in progress_state.failed_items
        )
        if already:
            continue
        progress_state.failed_items.append(
            {
                "kind": item_kind,
                "id": item_id,
                "status": "failed",
                "errorType": error[:240],
                "errorDetail": error[:2000],
            }
        )
        progress_state.dirty = True
    return report


def _failed_items_summary(progress_state: Any) -> str:
    """One-line, operator-readable summary of which items failed and why.

    The run already tracks every failure as a structured record
    ({id, kind, errorType}); nothing surfaced it, so a phase that lost a single
    entity reported only the subprocess exit code. This is what replaces the
    old always-None stderr/stdout tail summaries.
    """
    items = list(getattr(progress_state, "failed_items", None) or [])
    if not items:
        return ""
    parts: list[str] = []
    for item in items[:5]:
        if not isinstance(item, dict):
            continue
        item_id = str(item.get("id") or "").strip() or "?"
        kind = str(item.get("kind") or "").strip()
        error_type = str(item.get("errorType") or item.get("error_type") or "").strip()
        label = f"{item_id} ({kind})" if kind else item_id
        parts.append(f"{label}: {error_type}" if error_type else label)
    if not parts:
        return ""
    summary = "; ".join(parts)
    if len(items) > 5:
        summary = f"{summary}; +{len(items) - 5} more"
    return summary[:240]


def _last_stderr_line_summary(
    stderr_tail: list[str],
    stdout_tail: list[str] | None = None,
) -> str:
    """Pick the most diagnostic line from the subprocess's tails of output.

    Heuristic: walk the tails in reverse and return the first non-empty
    line that isn't an ANSI escape, an httpx debug ping, or a stack-trace
    "File ..." frame. The intent is to surface the human-actionable
    sentence ("FAIL: Prerequisite not met...", "PaymentError: ...",
    "ValueError: ...") instead of structural noise.

    `pipeline.runtime.log.fail()` writes "FAIL:" to stdout (not stderr) before
    sys.exit(1), so a pure-stderr scan misses the operator's first-line
    diagnostic on every pipeline-level abort. We prefer a "FAIL:" / known
    error-prefix line from either stream when present, then fall back to
    the last non-noise stderr line, then the last non-noise stdout line.

    Strips ANSI color codes and the pipeline/orchestrator.py timestamp prefix
    (`[19:11:45]`) so the message reads cleanly when surfaced into the
    worker activity strip and the toast.error popup. Capped at 240 chars
    so it stays readable in a one-line UI surface — full context still
    lives in `payload.stderr_tail_summary` and the events table.
    """
    skip_prefixes = ("File \"", "  File \"", "Traceback", "  ")
    skip_substrings = (
        "HTTP/1.1\" 200",
        "HTTP/1.1\" 201",
        "HTTP/1.1 200",
        "HTTP/1.1 201",
        " INFO httpx:",
        "DEBUG ",
        "asyncio",
    )
    diagnostic_prefixes = ("FAIL:", "ERROR:", "Error:", "Exception:")
    diagnostic_substrings = (
        "storyatom_package_incomplete",
        "waiting_for_story_atom",
        "dialogue_check_failed",
        "dialogue_incomplete",
    )

    def _clean(raw: str) -> str:
        line = _ANSI_ESCAPE_RE.sub("", raw or "").rstrip()
        return _LOG_PREFIX_RE.sub("", line)

    streams: list[list[str]] = []
    if stderr_tail:
        streams.append(list(stderr_tail[-40:]))
    if stdout_tail:
        streams.append(list(stdout_tail[-40:]))

    # Pass 1: a line that starts with a known diagnostic prefix, scanned
    # from the end of either stream. This catches `FAIL: Phase 1 ...`
    # printed to stdout right before sys.exit(1).
    for stream in streams:
        for raw in reversed(stream):
            line = _clean(raw)
            if any(line.startswith(p) for p in diagnostic_prefixes):
                return line[:240]
            if any(marker in line for marker in diagnostic_substrings):
                return line[:240]

    # Pass 1b: the traceback's final exception line (`RuntimeError: ...`,
    # `pipeline.ensemble.spend.SpendAuthorizationError: ...`). Scanned before
    # the generic last-line passes so a multi-line exception message (a
    # pretty-printed dict/JSON ending in a bare `}`) surfaces the exception
    # sentence instead of the structural `}` tail.
    for stream in streams:
        for raw in reversed(stream):
            line = _clean(raw)
            if _EXCEPTION_LINE_RE.match(line):
                return line[:240]

    # Pass 2: last non-noise line from stderr.
    if stderr_tail:
        for raw in reversed(stderr_tail[-40:]):
            line = _clean(raw)
            if not line.strip():
                continue
            if _STRUCTURAL_ONLY_RE.match(line):
                continue
            if any(line.startswith(p) for p in skip_prefixes):
                continue
            if any(s in line for s in skip_substrings):
                continue
            return line[:240]

    # Pass 3: last non-noise line from stdout.
    if stdout_tail:
        for raw in reversed(stdout_tail[-40:]):
            line = _clean(raw)
            if not line.strip():
                continue
            if _STRUCTURAL_ONLY_RE.match(line):
                continue
            if any(line.startswith(p) for p in skip_prefixes):
                continue
            if any(s in line for s in skip_substrings):
                continue
            return line[:240]

    # Fall back to the last non-empty line if nothing matched the
    # filters — better to show stack-trace noise than nothing.
    for stream in streams:
        for raw in reversed(stream):
            line = _clean(raw)
            if line.strip():
                return line[:240]
    return ""

FAILURE_EXCERPT_MAX_LINES = 12
FAILURE_EXCERPT_MAX_CHARS = 2000


def _failure_excerpt(
    stderr_tail: list[str] | None,
    stdout_tail: list[str] | None = None,
) -> str:
    """A bounded, redacted tail to persist when the classifier says ``unknown``.

    Subprocess output is normally reduced to a sha256 on purpose -- it can carry
    authored story text or raw provider bodies, and `_stream_subprocess_output`
    keeps the exact lines only in memory for mechanical classification.

    That is right up until `_classify_failure_cause` returns ``unknown``, which
    means no known marker matched and a human has to read it. At that point the
    fingerprint is precisely the wrong artifact: it proves two failures are the
    same without saying what either was. Live `Brandon` 2026-08-17 died with
    `exit 2, unknown`, 30 clips reporting a generic "render failed", and a
    stderr_signature -- and the provider's actual message existed only in a
    process that had already exited. The same job had been quarantined on five
    distinct signatures, every one `cause=unknown`.

    So: only on ``unknown``, only the last few lines, redacted and capped.
    """
    lines: list[str] = []
    for stream in (stderr_tail or [], stdout_tail or []):
        lines.extend(str(line).rstrip() for line in stream[-FAILURE_EXCERPT_MAX_LINES:])
    kept = [line for line in lines if line.strip()][-FAILURE_EXCERPT_MAX_LINES:]
    if not kept:
        return ""
    return _redact_secrets("\n".join(kept))[:FAILURE_EXCERPT_MAX_CHARS]


def _classify_failure_cause(
    stderr_tail: list[str],
    return_code: int,
    stdout_tail: list[str] | None = None,
) -> str:
    """Classify a subprocess failure into a closed failure-bucket vocabulary.

    Returns one of ``insufficient_credits`` | ``authoring_revision_mismatch`` |
    ``authoring_revision_replan_required`` |
    ``storyatom_package_incomplete`` | ``waiting_for_story_atom`` |
    ``dialogue_check_failed`` | ``dialogue_incomplete`` |
    ``phase_4_references_blocked`` |
    ``phase_6_video_generation_blocked`` | ``pydantic_validation`` |
    ``project_path_too_long`` | ``project_files_missing`` |
    ``media_path_validation`` | ``media_authorization_missing`` |
    ``director_binding_required`` |
    ``provider_configuration_missing`` |
    ``provider_transient`` | ``replicate_api`` |
    ``xai_api`` | ``oom`` | ``disk_full`` | ``supabase_timeout`` |
    ``graph_validation`` | ``pipeline_fail`` | ``provider_output_invalid`` |
    ``storyatom_wrap_incomplete`` | ``storyatom_timeout`` |
    ``storyatom_authoring_incomplete`` | ``provider_transport_timeout`` | ``unknown``.

    ``stderr_tail`` and ``stdout_tail`` are the last N lines from each
    stream captured by ``_stream_subprocess_output``; only the final 40
    of each are considered so a legitimate warning from an earlier stage
    can't false-positive the final cause of death. The match is
    case-insensitive substring on the joined tails. Precedence is the
    declaration order above.

    stdout is included because ``pipeline.runtime.log.fail()`` writes
    ``FAIL: ...`` to stdout via print() before sys.exit(1). Without
    scanning stdout, deterministic pipeline-level aborts (missing
    skeleton, missing source script, unmet phase prerequisite) all
    classify as ``unknown`` with an empty stderr signature, which makes
    them invisible in the UI failure strip and breaks the
    same-signature circuit breaker.
    """
    # The phase-N blocked exits happen via sys.exit(42 | 43) in pipeline/orchestrator.py
    # right after block_phase() writes the manifest. They're deterministic,
    # not subprocess crashes — classify first so pydantic/replicate regex
    # markers on the preceding stderr can't hijack the bucket.
    if return_code == _PHASE_4_REFERENCES_BLOCKED_EXIT_CODE:
        return "phase_4_references_blocked"
    if return_code == _PHASE_6_VIDEO_BLOCKED_EXIT_CODE:
        return "phase_6_video_generation_blocked"

    err_tail = list(stderr_tail[-40:]) if stderr_tail else []
    out_tail = list(stdout_tail[-40:]) if stdout_tail else []
    non_empty = [line for line in err_tail if line.strip()]
    joined_err = "\n".join(err_tail).lower()
    joined_out = "\n".join(out_tail).lower()
    joined_all = f"{joined_err}\n{joined_out}"

    if "insufficient_credits:" in joined_all and "item=" in joined_all:
        return "insufficient_credits"
    # Exit 75 is the bridge's deliberate authoring/media fence.  When Story
    # Atom changes the package revision it emits this marker and stops before
    # any paid media child runs so the worker can atomically bind the existing
    # hold to the new revision.  Missing this classification bypasses the
    # already-implemented auto-replan path and turns a healthy handoff into an
    # opaque terminal failure.
    if (
        return_code == 75
        and "authoring_revision_transition old=" in joined_all
        and " new=" in joined_all
    ):
        return "authoring_revision_replan_required"
    if "authoring_revision_replan_required" in joined_all:
        return "authoring_revision_replan_required"
    if "authoring_revision_mismatch" in joined_all:
        return "authoring_revision_mismatch"
    if (
        "leftover_clips" in joined_all
        or "leftover_video_v2_gap" in joined_all
        or "video_produce" in joined_all
    ):
        return "waiting_for_story_atom"
    if "waiting_for_story_atom" in joined_all:
        return "waiting_for_story_atom"
    if "storyatom_package_incomplete" in joined_all:
        return "storyatom_package_incomplete"
    if "dialogue_check_failed" in joined_all:
        return "dialogue_check_failed"
    if "dialogue_unverified" in joined_all:
        return "dialogue_unverified"
    if "dialogue_incomplete" in joined_all:
        return "dialogue_incomplete"
    if "storyatom_subprocess_timeout" in joined_all:
        return "storyatom_timeout"
    # CPython on Windows can surface the legacy MAX_PATH ceiling as
    # FileNotFoundError rather than WinError 206. Detect the operation's exact
    # path from the unabridged in-memory tail before it is reduced to a UI-safe
    # summary. This was observed when Story Atom successfully wrote three call
    # artifacts at 256-258 characters and failed on main.problems.json at 260.
    if "filenotfounderror" in joined_all:
        windows_paths = re.findall(r"[a-z]:\\\\[^'\"\r\n]+", joined_all)
        if any(len(path) >= 248 for path in windows_paths):
            return "project_path_too_long"
        return "project_files_missing"
    if "notadirectoryerror" in joined_all:
        return "project_files_missing"
    if any(marker in joined_all for marker in _FAILURE_PYDANTIC_MARKERS):
        return "pydantic_validation"
    if any(marker in joined_all for marker in _FAILURE_MEDIA_PATH_MARKERS):
        return "media_path_validation"
    # This is a deterministic accounting/revision-handoff failure, never a
    # provider-capacity problem. Classify it before transient markers because
    # a long phase-6 tail can still contain an earlier Replicate rate-limit
    # warning; that stale warning previously caused three futile retries and
    # quarantined the job instead of naming the missing authorization.
    if "media execution authorization missing:" in joined_all:
        return "media_authorization_missing"
    # Frame/video jobs are director-only. Historical or mixed-deploy queue
    # rows can reach the legacy bridge without their durable run binding; name
    # that readiness miss instead of filing the deliberate refusal as unknown.
    if "director_binding_required" in joined_all:
        return "director_binding_required"
    # A media item lease still held by an earlier attempt of this same job
    # (the worker was redeployed mid-render). The lease is provably dead once
    # the project fence has moved on; the retry recovers it. Never terminal.
    if "mediaitemreservationbusy" in joined_all or "media item already reserved:" in joined_all:
        return "media_reservation_busy"
    # Story Atom validates every provider tier needed by the selected waves
    # before making a call.  Keep missing credentials distinct from transient
    # provider/API failures: retries cannot heal configuration, and classifying
    # this as ``unknown`` hides the exact operational action from Studio and
    # observability.  Match the provider-agnostic sentence emitted by the
    # vendor so future configured tiers receive the same deterministic route.
    if (
        " is not set, and model tier " in joined_all
        and " routes to " in joined_all
        and "cannot run without it" in joined_all
    ):
        return "provider_configuration_missing"
    # Rate-limit / high-demand leftovers are retryable. Classify before the
    # generic Replicate bucket so a leftover plate does not look like a
    # terminal API crash.
    if any(marker in joined_all for marker in _FAILURE_PROVIDER_TRANSIENT_MARKERS):
        return "provider_transient"
    if any(marker in joined_all for marker in _FAILURE_REPLICATE_MARKERS):
        return "replicate_api"
    if any(marker in joined_all for marker in _FAILURE_XAI_MARKERS):
        return "xai_api"
    if any(marker in joined_all for marker in _FAILURE_OOM_MARKERS):
        return "oom"
    # OOM via signal 9 / "Killed" with no other explanatory context. This
    # mirrors the Linux OOM-killer pattern: subprocess exits -9 and the only
    # thing on stderr is the shell's "Killed" notice (or nothing at all).
    if return_code == -9 and (
        not non_empty
        or all(line.strip().lower() == "killed" for line in non_empty)
    ):
        return "oom"
    if any(marker in joined_all for marker in _FAILURE_DISK_FULL_MARKERS):
        return "disk_full"
    # Supabase timeout requires BOTH the httpx.ReadTimeout marker AND a
    # supabase.co URL — a ReadTimeout against an unrelated host (xAI,
    # Replicate) is not a supabase timeout.
    if "httpx.readtimeout" in joined_all and "supabase.co" in joined_all:
        return "supabase_timeout"
    # A provider socket can exhaust its own retry/read window before the outer
    # Story Atom subprocess watchdog fires. Keep that distinct from Supabase
    # reads so the owned job can resume from its authored checkpoint instead
    # of falling through as an opaque ``unknown`` terminal error.
    if "httpx.readtimeout" in joined_all or "httpcore.readtimeout" in joined_all:
        return "provider_transport_timeout"
    # ``asyncio.timeout`` raises the built-in TimeoutError with an empty
    # message.  Story Atom's provider wrapper preserves that as the terminal
    # traceback line ``TimeoutError:`` after its bounded transport tree.  Match
    # only the empty form so an explicit file-lock timeout (which carries
    # "Timed out locking ...") is not mislabeled as a provider outage.
    if "storyatom_status_error: timeouterror:" in joined_all or re.search(
        r'(?:^|\n|["\'])timeouterror:\s*(?:["\']|\n|$)',
        joined_all,
    ):
        return "provider_transport_timeout"
    # CPython prints an argument-less exception as its bare class name with no
    # colon at all (``TimeoutError``, ``asyncio.exceptions.TimeoutError``), so
    # the terminal traceback line of ``asyncio.timeout`` never carries the
    # ``timeouterror:`` form above. Live 2026-09-04 (Bauxum, atom_outline):
    # the provider tree exhausted itself, the last stderr line was exactly
    # ``TimeoutError``, and the job was filed ``unknown`` instead of resuming
    # from its checkpoint. A bare class name on its own line is that case;
    # anything with a message after the colon still goes through the strict
    # form so a file-lock timeout keeps its own bucket.
    if _BARE_TIMEOUT_ERROR_LINE_RE.search(joined_all):
        return "provider_transport_timeout"
    # Recoverable graph/dialogue/continuity validator gates. These are
    # operator-fixable (split a long dialogue, swap a duplicate pose,
    # re-tag a cast member) and the chat agent's apply-mode can usually
    # one-shot the fix. Distinct from a hard crash so the UI can render
    # a "needs your input" banner instead of "unknown failure".
    if any(marker in joined_all for marker in _FAILURE_GRAPH_VALIDATION_MARKERS):
        return "graph_validation"
    # Story Atom already performs its own bounded model-call retries. If the
    # final response is still structurally unreadable, the authored package is
    # intact and downstream waves were deliberately not started. Classify the
    # wrapper failure separately so the queue can resume from that checkpoint;
    # do not modify or reinterpret vendor-authored output.
    if (
        "structurally unreadable authoring call" in joined_all
        or ("authoringwavefailed" in joined_all and "exact outputs are preserved" in joined_all)
    ):
        return "provider_output_invalid"
    if (
        "node refused" in joined_all
        and (
            "require radial" in joined_all
            or "require orbital" in joined_all
            or "has_interior and entered require" in joined_all
            or "has_exterior true requires orbital" in joined_all
        )
    ):
        return "storyatom_wrap_incomplete"
    # Story Atom exit 2 with authoring_incomplete is a semantic completeness
    # stop, not an unreadable JSON body and not a generic problem line. Live
    # 2026-09-10 Viewer traces died as ``unknown`` because the vendor wording
    # changed to ``AuthoringWaveFailed: authoring_incomplete: wave 3.5: ...``
    # without ``exact outputs are preserved`` or ``problem [agent]``.
    if return_code == 2 and any(code in joined_all for code in ("chrono_output_capacity", "viewer_output_capacity")):
        return "storyatom_output_capacity"
    if return_code == 2 and "checkpoint_policy_repair" in joined_all:
        return "storyatom_checkpoint_policy"
    if return_code == 2 and "source_authority_repair" in joined_all:
        return "storyatom_source_authority"
    if return_code == 2 and "semantic_repair_limit" in joined_all:
        return "storyatom_repair_limit"
    if return_code == 2 and "semantic_outcome_unknown" in joined_all:
        return "storyatom_outcome_unknown"
    if return_code == 2 and "source_extent_bounds" in joined_all:
        return "storyatom_source_extent_invalid"
    if return_code == 2 and "source_edge_span_invalid" in joined_all:
        return "storyatom_edge_span_invalid"
    if return_code == 2 and "authoring_incomplete:" in joined_all:
        return "storyatom_authoring_incomplete"
    # Story Atom exits 2 when an authoring wave found a problem it refuses to
    # paper over (an empty namespace, a refused node, a rejected argument) and
    # prints each one as ``problem [agent] ...``. That is a needs-input stop,
    # never an unclassified crash (docs/01-architecture/Reliability Contract.md
    # rule 4). Live 0901: three atom_outline jobs died as ``exit 2, unknown``.
    # Sits after the specific vendor buckets (wrap refusals, unreadable
    # authoring calls, missing provider keys) so their own recovery routes win.
    if return_code == 2 and _story_atom_problem_lines(stderr_tail, stdout_tail):
        return "storyatom_authoring_problem"
    # Deterministic pipeline.runtime.log.fail() abort. Last-resort but distinct
    # from "unknown" so the UI can render the FAIL line as a known
    # actionable cause and the breaker can fingerprint it.
    if any(marker in joined_all for marker in _FAILURE_PIPELINE_FAIL_MARKERS):
        return "pipeline_fail"
    return "unknown"


_STORYATOM_PROBLEM_LINE_RE = re.compile(r"^\s*problem\s+\[[^\]]+\]\s*(.+)$")
_AUTHORING_INCOMPLETE_RE = re.compile(
    r"authoring_incomplete:\s*(?:wave\s+(?P<wave>[^:]+):\s*)?"
    r"(?P<agent>[a-z0-9_]+):(?P<subject>[^\s;]+)",
    re.IGNORECASE,
)

# The last line of a traceback for an argument-less timeout, as CPython
# prints it: the (optionally module-qualified) class name alone on the line.
# Matched against the lower-cased joined tail, so the pattern is lower-case.
_BARE_TIMEOUT_ERROR_LINE_RE = re.compile(
    r"(?:^|\n)[ \t]*"
    r"(?:builtins\.|asyncio\.(?:exceptions\.)?|concurrent\.futures\.(?:_base\.)?)?"
    r"timeouterror[ \t]*(?:\r?\n|$)"
)


def _story_atom_problem_lines(
    stderr_tail: list[str] | None,
    stdout_tail: list[str] | None,
    *,
    limit: int = 6,
) -> list[str]:
    """The ``problem [agent] ...`` lines Story Atom printed, oldest first."""
    found: list[str] = []
    for stream in (stdout_tail or [], stderr_tail or []):
        for raw in stream[-80:]:
            match = _STORYATOM_PROBLEM_LINE_RE.match(_ANSI_RE.sub("", str(raw)))
            if match:
                line = match.group(0).strip()
                if line not in found:
                    found.append(line)
    return [_redact_secrets(line)[:400] for line in found[:limit]]


def _story_atom_authoring_incomplete_detail(
    stderr_tail: list[str] | None,
    stdout_tail: list[str] | None,
) -> dict[str, str] | None:
    """Wave/agent/subject from Story Atom's authoring_incomplete sentence."""
    blobs = []
    for stream in (stderr_tail or [], stdout_tail or []):
        blobs.extend(str(line) for line in stream[-80:])
    joined = _ANSI_RE.sub("", "\n".join(blobs))
    match = _AUTHORING_INCOMPLETE_RE.search(joined)
    if not match:
        return None
    return {
        "wave": (match.group("wave") or "").strip(),
        "agent": (match.group("agent") or "").strip(),
        "subject": (match.group("subject") or "").strip(),
    }


def _story_atom_status_failure_line(project_dir: Path) -> str:
    """Read the compact terminal error that rich subprocess output may bury."""
    try:
        from pipeline.storyatom.v15_graph import find_sandbox_dir

        sandbox = find_sandbox_dir(project_dir)
        if sandbox is None:
            return ""
        payload = json.loads((sandbox / "status.json").read_text(encoding="utf-8"))
        error = str(payload.get("error") or "").strip()
        return f"storyatom_status_error: {error}" if error else ""
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return ""


def _story_atom_source_extent_failure(project_dir: Path) -> dict[str, str] | None:
    """Read the first refused source extent from the preserved vendor report.

    The final CLI sentence names only the failed call. The report retains the
    actual contract code and node path. Return identifiers only, never source
    text or a proposed coordinate correction.
    """
    try:
        from pipeline.storyatom.v15_graph import find_sandbox_dir

        sandbox = find_sandbox_dir(project_dir)
        if sandbox is None:
            return None
        report = json.loads((sandbox / "run_report.json").read_text(encoding="utf-8"))
        for wave in report.get("waves", []):
            for agent in wave.get("agents", []):
                for call in agent.get("by_call", []):
                    for problem in call.get("blocking_problems", []):
                        match = re.search(r"SOURCE_EXTENT_BOUNDS at (/nodes/[A-Za-z0-9_]+/extent)", str(problem))
                        if match:
                            return {
                                "wave": str(wave.get("wave") or ""),
                                "agent": str(agent.get("agent") or ""),
                                "subject": str(call.get("target") or "main"),
                                "code": "SOURCE_EXTENT_BOUNDS",
                                "path": match.group(1),
                            }
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None
    return None


def _story_atom_edge_span_failure(project_dir: Path) -> dict[str, str] | None:
    """Locate a refused edge span in the vendor's preserved run report."""
    try:
        from pipeline.storyatom.v15_graph import find_sandbox_dir

        sandbox = find_sandbox_dir(project_dir)
        if sandbox is None:
            return None
        report = json.loads((sandbox / "run_report.json").read_text(encoding="utf-8"))
        for wave in report.get("waves", []):
            for agent in wave.get("agents", []):
                for call in agent.get("by_call", []):
                    for problem in call.get("blocking_problems", []):
                        match = re.search(r"edges\[(\d+)\] carries invalid span", str(problem))
                        if match:
                            return {
                                "wave": str(wave.get("wave") or ""),
                                "agent": str(agent.get("agent") or ""),
                                "subject": str(call.get("target") or "main"),
                                "code": "SOURCE_EDGE_SPAN_INVALID",
                                "path": f"edges[{match.group(1)}].span",
                            }
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None
    return None


# Transient subprocess exits that are safe to resume from the durable project
# checkpoint. Keep this as a closed table instead of scattering cause checks
# through the failure handler: a newly classified transient must deliberately
# declare its retry budget and recovery route here.
_AUTOMATIC_CHECKPOINT_RETRY_LIMITS: dict[str, int] = {
    # Windows may report a deep Story Atom artifact as FileNotFoundError at
    # the legacy MAX_PATH boundary. The Morpheus subprocess adapter corrects
    # the transport path; retain one bounded checkpoint retry for stale workers
    # crossing a deploy so no operator has to press Retry.
    "project_path_too_long": 1,
    "storyatom_timeout": 2,
    "provider_transport_timeout": 4,
    "supabase_timeout": 3,
    "replicate_api": 2,
    "xai_api": 2,
    # A missing/temporarily unavailable transcription executable or provider
    # must not strand an otherwise durable generated clip. The checkpoint is
    # safe to resume, and another healthy worker may satisfy the dependency.
    "dialogue_check_failed": 2,
    # Live 2026-09-02: a redeploy interrupted frame_generation at 14/18; the
    # resumed attempt found one frame's lease still held by the killed
    # attempt and the job ended `unknown`. The lease belongs to a fence token
    # that no longer runs, so the retry reclaims it.
    "media_reservation_busy": 2,
}

_RECOVERY_HISTORY_LIMIT = 12


def _payload_for_recovered_claim(
    payload: dict[str, Any],
    *,
    recovered_at: str,
    worker_name: str,
) -> dict[str, Any]:
    """Archive resolved failure state when a queued checkpoint is reclaimed.

    A claimed row is actively running. Leaving ``failure_cause`` and
    ``resolutionAction`` at the top level makes the API and Studio appear to
    be failed and running simultaneously. Preserve the former decision in a
    bounded ledger, then clear only active failure fields. Retry counters and
    circuit-breaker evidence remain untouched.
    """

    recovered = dict(payload)
    failure_cause = str(
        recovered.get("failure_cause") or recovered.get("failureCause") or ""
    ).strip()
    resolution_action = str(
        recovered.get("resolutionAction") or recovered.get("resolution_action") or ""
    ).strip()
    recovery = recovered.get("recovery")
    if not failure_cause and not resolution_action and not isinstance(recovery, dict):
        return recovered

    entry: dict[str, Any] = {
        "recoveredAt": recovered_at,
        "workerName": worker_name,
    }
    if failure_cause:
        entry["failureCause"] = failure_cause
    if resolution_action:
        entry["resolutionAction"] = resolution_action
    if isinstance(recovery, dict):
        entry["recovery"] = dict(recovery)
    recovery_policy = recovered.get("recoveryPolicy")
    if isinstance(recovery_policy, dict):
        entry["recoveryPolicy"] = dict(recovery_policy)

    raw_history = recovered.get("recovery_history")
    history = (
        [dict(item) for item in raw_history if isinstance(item, dict)]
        if isinstance(raw_history, list)
        else []
    )
    history.append(entry)
    recovered["recovery_history"] = history[-_RECOVERY_HISTORY_LIMIT:]
    recovered["last_recovery"] = entry

    for stale_key in (
        "failure_cause",
        "failureCause",
        "failure_detail",
        "failureDetail",
        "resolutionAction",
        "resolution_action",
        "recovery",
        "recoveryPolicy",
    ):
        recovered.pop(stale_key, None)
    return recovered


def _automatic_checkpoint_retry_policy(
    failure_cause: str,
    payload: dict[str, Any] | None,
    *,
    launch_invocation_authorized: bool = False,
) -> tuple[str, int, int] | None:
    """Return ``(counter_key, next_attempt, limit)`` for a safe retry.

    ``None`` is terminal for automatic recovery: either the cause is not a
    known transient, or its bounded budget is exhausted. Keeping the decision
    pure makes reconnect behavior deterministic and directly testable.
    """
    # An initial durable launch permit is terminal once invocation is
    # authorized. Requeueing its same immutable intent can never dispatch
    # again, and conceals the original failure behind a rejected claim.
    if launch_invocation_authorized:
        return None
    limit = _AUTOMATIC_CHECKPOINT_RETRY_LIMITS.get(failure_cause)
    if limit is None:
        return None
    counter_key = f"{failure_cause}_retry_count"
    prior_count = int((payload or {}).get(counter_key) or 0)
    if prior_count >= limit:
        return None
    return counter_key, prior_count + 1, limit


def _extract_pydantic_failure_detail(
    stderr_tail: list[str],
) -> dict[str, str | None] | None:
    """Extract ``schema_class``, ``field_path``, ``error_msg`` from pydantic v2 stderr.

    Pydantic v2 formats validation errors as::

        <N> validation error[s] for <ClassName>
        <field.path>
          <error message> [type=<...>, input_value=<...>, input_type=<...>]

    Returns ``None`` if no header line matches (e.g. pydantic v1 output or a
    ValidationError wrapped inside another exception that ate the header).
    Pure function — no I/O.
    """
    lines = list(stderr_tail or [])
    for idx, line in enumerate(lines):
        match = _PYDANTIC_HEADER_RE.search(line)
        if not match:
            continue
        schema_class = match.group(2)
        field_path: str | None = None
        error_msg: str | None = None
        # Walk forward to the next non-empty line for the field path, then
        # the following non-empty line for the error message.
        walker = idx + 1
        while walker < len(lines) and not lines[walker].strip():
            walker += 1
        if walker < len(lines):
            field_path = lines[walker].strip() or None
            walker += 1
        while walker < len(lines) and not lines[walker].strip():
            walker += 1
        if walker < len(lines):
            raw = lines[walker].strip()
            cleaned = _PYDANTIC_TYPE_SUFFIX_RE.sub("", raw).strip()
            error_msg = cleaned or raw or None
        return {
            "schema_class": schema_class,
            "field_path": field_path,
            "error_msg": error_msg,
        }
    return None


@dataclass(frozen=True)
class SidecarPreflightResult:
    """Outcome of loopback sidecar preflight for operator telemetry."""

    ready: bool
    wait_ms: float
    attempts: int
    http_status: int | None = None
    last_error: str | None = None
    degraded: bool = False


async def _wait_for_internal_sidecar(
    server_url: str,
    *,
    attempts: int = 40,
    delay_seconds: float = 1.0,
    project_id: str | None = None,
    job_key: str | None = None,
) -> SidecarPreflightResult:
    """Block until the co-located sidecar process answers on loopback.

    pipeline/orchestrator.py fans out to skills that POST to SW_SERVER_URL/internal/*.
    If we enter the pipeline before the sidecar is bound the first skill gets
    ConnectionRefused and the job fails on every asset, leaving Railway logs
    full of red herrings. Poll briefly so the usual case (sidecar ready within
    2-3s of container start) proceeds silently, but surface a structured event
    when it really is down so the ops view makes the cause obvious.

    Reachability contract (2026-07 live incident):
    Sidecar ``GET /health`` is a *deep readiness* probe and returns **503**
    when dependencies are degraded (e.g. missing
    ``MORPHEUSWIRE_INTERNAL_SHARED_SECRET`` on Railway). Preflight previously
    required ``response.is_success`` (2xx only), so a live uvicorn process
    that returned 503 was reported as "sidecar unreachable" and every
    skeleton_generation job failed. Preflight only needs the process to be
    listening — any HTTP response (including 4xx/5xx) proves the bind is up.
    Dependency readiness is the pipeline's problem after spawn.

    Always emits ``worker_sidecar_preflight_wait`` with ``preflight_wait_ms``
    so operators can tell "slot free but still waiting on sidecar" from a
    true queue backlog.

    httpx timeout was raised 2.0s -> 5.0s after live evidence: a busy main
    sidecar (event loop saturated by concurrent workspace polls + per-project
    on-demand sidecar spawns) can take 2-4s to render /health. With the old
    2.0s timeout, every individual GET timed out, the loop ran all 40
    attempts to exhaustion, and a perfectly-alive sidecar was reported
    unreachable. 5.0s fits the observed worst-case while still capping the
    total wait at ~3 minutes (40 × ≤ 5s).
    """
    # Normalize accidental 127.0.0.0 / localhost typos from env overrides.
    normalized = str(server_url or "").strip().rstrip("/")
    if "127.0.0.0" in normalized:
        normalized = normalized.replace("127.0.0.0", "127.0.0.1")
    url = normalized + "/health"
    last_status: int | None = None
    last_error: str | None = None
    started = time.monotonic()
    attempt_used = 0
    degraded = False
    async with httpx.AsyncClient(timeout=5.0) as client:
        for attempt in range(1, attempts + 1):
            attempt_used = attempt
            try:
                response = await client.get(url)
                last_status = int(response.status_code)
                degraded = not response.is_success
                wait_ms = round((time.monotonic() - started) * 1000.0, 1)
                # Any HTTP response means the process is bound and accepting
                # connections. 2xx = fully ready; 503 degraded is still up.
                log_event(
                    LOGGER,
                    logging.INFO if response.is_success else logging.WARNING,
                    "worker_sidecar_ready",
                    sidecar_url=normalized,
                    attempt=attempt,
                    http_status=last_status,
                    degraded=degraded,
                    preflight_wait_ms=wait_ms,
                    project_id=project_id,
                    job_key=job_key,
                )
                log_event(
                    LOGGER,
                    logging.INFO if wait_ms < 5000 else logging.WARNING,
                    "worker_sidecar_preflight_wait",
                    sidecar_url=normalized,
                    attempt=attempt,
                    http_status=last_status,
                    degraded=degraded,
                    preflight_wait_ms=wait_ms,
                    ready=True,
                    project_id=project_id,
                    job_key=job_key,
                )
                return SidecarPreflightResult(
                    ready=True,
                    wait_ms=wait_ms,
                    attempts=attempt,
                    http_status=last_status,
                    degraded=degraded,
                )
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                if attempt == attempts:
                    log_exception(
                        LOGGER,
                        "worker_sidecar_unreachable",
                        exc,
                        sidecar_url=normalized,
                        attempts=attempts,
                        last_status=last_status,
                        preflight_wait_ms=round((time.monotonic() - started) * 1000.0, 1),
                        project_id=project_id,
                        job_key=job_key,
                    )
            await asyncio.sleep(delay_seconds)
    wait_ms = round((time.monotonic() - started) * 1000.0, 1)
    log_event(
        LOGGER,
        logging.ERROR,
        "worker_sidecar_unreachable",
        sidecar_url=normalized,
        attempts=attempts,
        last_status=last_status,
        last_error=last_error,
        preflight_wait_ms=wait_ms,
        project_id=project_id,
        job_key=job_key,
    )
    log_event(
        LOGGER,
        logging.WARNING,
        "worker_sidecar_preflight_wait",
        sidecar_url=normalized,
        attempt=attempt_used,
        http_status=last_status,
        preflight_wait_ms=wait_ms,
        ready=False,
        last_error=last_error,
        project_id=project_id,
        job_key=job_key,
    )
    return SidecarPreflightResult(
        ready=False,
        wait_ms=wait_ms,
        attempts=attempt_used or attempts,
        http_status=last_status,
        last_error=last_error,
        degraded=True,
    )


# ---------------------------------------------------------------------------
# Reclaim hardening (Fix 6 / M5) — per-row attempt_count cap + exponential
# backoff + dead-letter terminal transition.
# ---------------------------------------------------------------------------
#
# The 5-minute reclaim window in `claim_morpheuswire_pipeline_job`
# (supabase/migrations/20260415180000_morpheuswire_persistence.sql) has no cap
# on how many times a single row can be re-issued. A pipeline subprocess that
# consistently SIGKILLs or OOM-kills mid-execution never reaches the app-side
# `_classify_failure_cause` / circuit-breaker path, so the breaker's
# `same_count` never advances. The row sits in `status='running'`, ages out of
# the 5-min window, gets re-claimed, and dies the same way — forever.
#
# This module adds app-side attempt accounting to the claim wrapper:
#   1. Read `payload.attempt_count` (default 0) on every claim.
#   2. Cap at MORPHEUSWIRE_WORKER_MAX_ATTEMPTS (default 5). On overflow, flip
#      the row to terminal status with `payload.dead_lettered=true` and emit
#      `worker_job_dead_lettered`.
#   3. Enforce exponential backoff via
#      `MORPHEUSWIRE_WORKER_RECLAIM_BASE_DELAY_SEC * 2^(attempt_count-1)`,
#      capped at 300s. Fresh claims (attempt_count==0) are exempt.
#   4. On an allowed claim, increment and stamp `last_claim_at` /
#      `last_worker_host` for forensics.
#
# Race window: the RPC flips queued→running atomically via FOR UPDATE SKIP
# LOCKED, then we increment attempt_count in a separate PATCH. Because only
# one worker can hold the post-claim handle, the count cannot be double-
# incremented. A DB-side solution (dedicated `attempt_count` int column +
# `reclaim_after timestamptz`) would collapse this into one transaction; the
# operational retry policy is documented in
# docs/03-runbooks/Deploy.md.
#
# Fail-open: any JSONB read / Supabase PATCH failure during the policy check
# treats the row as a fresh claim and lets it proceed. The point of the cap
# is to stop obvious loops, not to gate correct behaviour on Supabase uptime.

WORKER_MAX_ATTEMPTS = max(
    1, int(os.getenv("MORPHEUSWIRE_WORKER_MAX_ATTEMPTS") or "5")
)
# The cap the DATABASE enforces, which is a different number from the one above
# whenever MORPHEUSWIRE_WORKER_MAX_ATTEMPTS is set. claim_morpheuswire_pipeline_job
# hardcodes `job.attempt_count IS NULL OR job.attempt_count < 5` (see
# supabase/migrations/20260725020000_claim_rpc_exempt_stale_running_from_attempt_cap.sql),
# so 5 is what actually decides whether a row can be handed out. Anything asking
# "could this worker ever be given this row?" must use THIS constant;
# WORKER_MAX_ATTEMPTS governs only what this process does with a row it holds.
# Raising the env override without changing the SQL silently widens that gap.
CLAIM_RPC_MAX_ATTEMPTS = 5
WORKER_RECLAIM_BASE_DELAY_SEC = max(
    0.0, float(os.getenv("MORPHEUSWIRE_WORKER_RECLAIM_BASE_DELAY_SEC") or "30")
)
# Hard cap on the exponential backoff so we never exceed the 5-minute reclaim
# window that the RPC already enforces. Intentionally not env-tunable — the
# value is coupled to the RPC's `updated_at < now() - interval '5 minutes'`
# predicate and changing it without updating the migration would silently
# erode the attempt-count guarantee.
WORKER_RECLAIM_MAX_DELAY_SEC = 300.0


def _read_attempt_count(
    payload: Any,
    column_value: Any = None,
) -> int:
    """Return the row's attempt count as a non-negative int, preferring
    the dedicated ``morpheuswire_pipeline_jobs.attempt_count`` column when
    present.

    Why two sources: an earlier iteration stored attempt_count in the
    JSONB payload. The migration 20260424014518_pipeline_job_reclaim_hardening
    added a dedicated int column AND taught the claim RPC to increment
    it atomically per claim, but the worker gate was never updated to
    read the column — so real row counters (e.g. 11 after 11 reclaims)
    sat invisible to the cap check while the JSONB field stayed at its
    initial null. Result: jobs that should have dead-lettered at the
    5-attempt cap kept getting claimed forever, which matches the
    production symptom on e2e_test_narrative (attempt_count column = 11,
    payload.attempt_count = null, status = running, never quarantined).

    Resolution order:
      1. ``column_value`` — dedicated int column on the row (authoritative
         since the RPC increments it on every claim).
      2. ``payload.attempt_count`` — legacy JSONB field, kept for
         backwards-compat with rows written before the column existed.
      3. 0 — fail-open: treat as a fresh claim.

    Fail-open: any missing / non-int / non-dict input yields 0. JSONB
    reads must never block the claim path; the goal of this helper is to
    surface obvious retry loops, not to be a hard gate on Supabase shape.
    """
    if column_value is not None:
        try:
            value = int(column_value)
            if value >= 0:
                return value
        except (TypeError, ValueError):
            pass
    if not isinstance(payload, dict):
        return 0
    raw = payload.get("attempt_count")
    if raw is None:
        return 0
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return 0
    return max(0, value)


def _parse_iso_utc(value: Any) -> datetime | None:
    """Parse an ISO 8601 UTC timestamp to an aware ``datetime``.

    Accepts both ``...Z`` and ``...+00:00`` suffixes. Returns ``None`` on any
    failure so callers can treat missing / malformed stamps as "no prior
    claim" (fail-open).
    """
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    # datetime.fromisoformat does not accept the trailing 'Z' in the <3.11
    # stdlib. The runtime pins 3.11+, but the normalisation is cheap and
    # future-proofs against downgrade.
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _job_started_at(job: dict[str, Any]) -> datetime:
    for key in ("started_at", "claimed_at", "updated_at", "created_at"):
        parsed = _parse_iso_utc(job.get(key))
        if parsed is not None:
            return parsed
    return datetime.now(timezone.utc)


def _clear_successful_job_invalidations(project_dir: Path, target_phase: int, started_at: datetime) -> None:
    if target_phase <= 3:
        clear_pipeline_invalidations(project_dir, 1, 2, 3, not_after=started_at)
    elif target_phase == 4:
        clear_pipeline_invalidations(project_dir, 1, 2, 3, 4, not_after=started_at)
    else:
        clear_pipeline_invalidations(project_dir, target_phase, not_after=started_at)


def _compute_reclaim_delay(
    attempt_count: int,
    *,
    base_delay: float = WORKER_RECLAIM_BASE_DELAY_SEC,
    max_delay: float = WORKER_RECLAIM_MAX_DELAY_SEC,
) -> float:
    """Exponential backoff schedule for reclaims of a given attempt count.

    Attempt 0 → 0s (fresh claims are never gated).
    Attempt 1 → base_delay (30s default).
    Attempt N → min(base_delay * 2^(N-1), max_delay).

    At max_delay the curve flat-lines so we never exceed the 5-min reclaim
    window. Pure function; unit-testable without Supabase.
    """
    if attempt_count <= 0:
        return 0.0
    # 2**(N-1) grows fast; clamp pre-multiplication too to avoid overflow on
    # pathological inputs (e.g. attempt_count == 10**6 if the cap check was
    # ever bypassed). Python ints don't overflow but float * big_int can.
    exponent = min(attempt_count - 1, 30)
    delay = base_delay * (2 ** exponent)
    return min(delay, max_delay)


def _is_backoff_elapsed(
    attempt_count: int,
    last_claim_at_iso: Any,
    *,
    now: datetime | None = None,
    base_delay: float = WORKER_RECLAIM_BASE_DELAY_SEC,
    max_delay: float = WORKER_RECLAIM_MAX_DELAY_SEC,
) -> bool:
    """True iff enough time has passed since the prior claim.

    Fresh claims (attempt_count == 0) and rows missing ``last_claim_at``
    return True — fail-open. A malformed timestamp is treated as missing.
    """
    if attempt_count <= 0:
        return True
    prior = _parse_iso_utc(last_claim_at_iso)
    if prior is None:
        return True
    current = now or datetime.now(timezone.utc)
    required = _compute_reclaim_delay(
        attempt_count, base_delay=base_delay, max_delay=max_delay
    )
    return (current - prior).total_seconds() >= required


async def _enforce_reclaim_policy_on_claim(
    persistence,
    job: dict,
) -> dict | None:
    """Gate a just-claimed job on the attempt-count cap + backoff schedule.

    Runs immediately after ``persistence.claim_pipeline_job`` returns a row.
    Exactly one of four outcomes:

      1. Fresh claim (attempt_count == 0) or backoff elapsed → increment
         the counter, stamp ``payload.last_claim_at`` + ``last_worker_host``,
         write the row back via ``update_pipeline_job`` (preserving
         status='running'), and return the mutated ``job`` dict.
      2. Count exceeds ``WORKER_MAX_ATTEMPTS`` → flip the row to terminal
         ``status='error'`` with ``payload.dead_lettered=true`` and
         ``payload.failure_cause='attempts_exhausted'``, emit
         ``worker_job_dead_lettered`` via the structured event sink, return
         ``None`` so the supervisor picks the next job.
      3. Backoff not yet elapsed → release the row back to
         ``status='queued'`` preserving payload, return ``None``.
      4. Persistence error during the policy check → log and fail-open by
         returning the original job (we'd rather run once-too-often than
         block forever on a PATCH hiccup).

    The status flip to 'running' happened inside the claim RPC and is NOT
    reverted by this function. When we release in case (3), the next claim
    will pick it up again — the backoff window is enforced per-check, so a
    persistently-stuck row will churn through a few release cycles before
    its backoff clears. The hot-loop risk is mitigated by the worker's
    ``POLL_INTERVAL_SECONDS`` sleep and by case (2)'s hard cap.
    """
    if persistence is None or not isinstance(job, dict):
        return job

    project_id = str(job.get("project_id") or "").strip()
    job_key = str(job.get("job_key") or job.get("id") or "").strip()
    if not project_id or not job_key:
        # Malformed row — the downstream body would reject it anyway.
        return job

    raw_payload = job.get("payload") or {}
    payload = dict(raw_payload) if isinstance(raw_payload, dict) else {}
    # Prefer the dedicated morpheuswire_pipeline_jobs.attempt_count column
    # (incremented atomically by the claim RPC) over the legacy JSONB
    # payload field. See _read_attempt_count docstring for the
    # rationale and the production symptom this fixes.
    attempt_count = _read_attempt_count(payload, column_value=job.get("attempt_count"))
    last_claim_at = payload.get("last_claim_at")
    target_phase = int(job.get("target_phase") or 0)

    # --- case 2: cap exhausted → dead-letter and move on ------------------
    if attempt_count >= WORKER_MAX_ATTEMPTS:
        failure_cause_last = str(
            payload.get("failure_cause") or ""
        ).strip() or None
        dead_payload = dict(payload)
        dead_payload["attempt_count"] = attempt_count
        dead_payload["dead_lettered"] = True
        dead_payload["dead_lettered_at"] = _utc_iso()
        dead_payload["dead_lettered_by"] = WORKER_NAME
        # Stamp a classified failure_cause so the Wave 4 UI surface renders
        # the row as terminal rather than "still building". Preserve any
        # prior subprocess-level failure_cause under `prior_failure_cause`
        # so ops can see the original symptom that led to the cap.
        if failure_cause_last and failure_cause_last != "attempts_exhausted":
            dead_payload["prior_failure_cause"] = failure_cause_last
        dead_payload["failure_cause"] = "attempts_exhausted"
        try:
            await _transition_claimed_job(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                status="error",
                progress=100,
                message=(
                    f"Dead-letter: {attempt_count} attempts exceeded cap "
                    f"{WORKER_MAX_ATTEMPTS}. "
                    "Fix the underlying error and re-queue."
                ),
                active_phase=target_phase,
                target_phase=target_phase,
                payload=dead_payload,
            )
        except Exception as exc:
            log_exception(
                LOGGER,
                "worker_job_dead_letter_write_failed",
                exc,
                project_id=project_id,
                job_key=job_key,
                attempt_count=attempt_count,
                max_attempts=WORKER_MAX_ATTEMPTS,
            )
            # Even if the PATCH fails we refuse to run the subprocess —
            # returning None here is the fail-safe: the next claim will
            # re-encounter the same cap check.
        await _dispatch_worker_alert(
            "ERROR",
            "worker_job_dead_lettered",
            project_id=project_id,
            job_key=job_key,
            attempt_count=attempt_count,
            prior_failure_cause=failure_cause_last,
        )
        log_event(
            LOGGER,
            logging.ERROR,
            "worker_job_dead_lettered",
            project_id=project_id,
            job_key=job_key,
            attempt_count=attempt_count,
            max_attempts=WORKER_MAX_ATTEMPTS,
            prior_failure_cause=failure_cause_last,
            last_claim_at=str(last_claim_at or ""),
        )
        # Emit a pipeline_events row (best-effort) so the UI + ops SQL see
        # the dead-letter event alongside the existing `worker_job_failed`
        # stream. Mirrors the shape used at the supervisor's exception path
        # so dashboards can union-query them.
        try:
            await persistence.append_pipeline_event(
                project_id=project_id,
                event="worker_job_dead_lettered",
                level="error",
                job_key=job_key,
                error_type="attempts_exhausted",
                message=(
                    f"Dead-letter after {attempt_count} attempts "
                    f"(cap {WORKER_MAX_ATTEMPTS})."
                ),
                details={
                    "attempt_count": attempt_count,
                    "max_attempts": WORKER_MAX_ATTEMPTS,
                    "prior_failure_cause": failure_cause_last,
                    "last_claim_at": str(last_claim_at or ""),
                    "last_worker_host": str(
                        payload.get("last_worker_host") or ""
                    ),
                    "target_phase": target_phase,
                    "worker_name": WORKER_NAME,
                },
            )
        except Exception as exc:  # pragma: no cover - best-effort
            log_exception(
                LOGGER,
                "worker_job_dead_lettered_event_emit_failed",
                exc,
                project_id=project_id,
                job_key=job_key,
            )
        return None

    # --- case 3: backoff not yet elapsed → release, try again later -------
    if not _is_backoff_elapsed(attempt_count, last_claim_at):
        required_delay = _compute_reclaim_delay(attempt_count)
        try:
            await _transition_claimed_job(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                status="queued",
                progress=int(job.get("progress") or 0),
                message=str(job.get("message") or ""),
                active_phase=target_phase,
                target_phase=target_phase,
                payload=payload,
            )
        except Exception as exc:
            log_exception(
                LOGGER,
                "worker_job_backoff_release_failed",
                exc,
                project_id=project_id,
                job_key=job_key,
                attempt_count=attempt_count,
            )
            # Fail-open: if we can't release, let the job run. Better to
            # over-attempt once than wedge the slot.
            return job
        log_event(
            LOGGER,
            logging.INFO,
            "worker_job_backoff_deferred",
            project_id=project_id,
            job_key=job_key,
            attempt_count=attempt_count,
            required_delay_seconds=required_delay,
            last_claim_at=str(last_claim_at or ""),
        )
        return None

    # --- case 1: allowed → increment + stamp and proceed ------------------
    next_attempt = attempt_count + 1
    claim_at = _utc_iso()
    new_payload = _payload_for_recovered_claim(
        payload,
        recovered_at=claim_at,
        worker_name=WORKER_NAME,
    )
    new_payload["attempt_count"] = next_attempt
    new_payload["last_claim_at"] = claim_at
    try:
        host = socket.gethostname()
    except Exception:  # noqa: bare-except-ok
        # gethostname() has failed on IPv6-only containers with malformed
        # /etc/hostname. A forensics breadcrumb is not worth wedging the
        # claim over — fall back to WORKER_NAME which already includes it.
        host = ""
    new_payload["last_worker_host"] = host or WORKER_NAME
    new_payload["last_worker_name"] = WORKER_NAME
    # This is evidence from the process executing the claim, not an inference
    # from the dispatch pin or whichever deployment projects the trace later.
    new_payload["worker_build_revision"] = WORKER_BUILD_REVISION
    new_payload["worker_origin"] = WORKER_ORIGIN
    try:
        still_owned = await _heartbeat_claimed_job(
            persistence,
            job,
            project_id=project_id,
            job_key=job_key,
            progress=int(job.get("progress") or 0),
            message=str(job.get("message") or ""),
            active_phase=target_phase,
            target_phase=target_phase,
            payload=new_payload,
            payload_drop_keys=frozenset(
                {
                    "failure_cause",
                    "failure_detail",
                    "dead_lettered",
                    "dead_lettered_at",
                    "dead_lettered_by",
                }
            ),
        )
        if not still_owned:
            raise ProjectFenceOwnershipLost(
                f"project fence lost while stamping attempt for {project_id}/{job_key}"
            )
    except ProjectFenceOwnershipLost:
        raise
    except Exception as exc:
        log_exception(
            LOGGER,
            "worker_job_attempt_count_write_failed",
            exc,
            project_id=project_id,
            job_key=job_key,
            attempt_count=next_attempt,
        )
        # Fail-open — the RPC already flipped status to running, so refusing
        # the job here would leak it until the 5-min reclaim. Proceed with
        # the in-memory mutation so downstream classifier/breaker logic
        # still sees the incremented count.
        mutated = dict(job)
        mutated["payload"] = new_payload
        return mutated
    # `update_pipeline_job` returns the upserted row; prefer it so downstream
    # consumers (circuit breaker, event emits) see the canonical shape.
    mutated = dict(job)
    mutated["payload"] = new_payload
    return mutated


_STALE_REVISION_RELEASE_COOLDOWN_SECONDS = 60

# Mirrors the ``interval '30 minutes'`` window in the relaxed-running branch
# of ``claim_morpheuswire_pipeline_job`` (migration
# ``20260508140000_claim_rpc_relax_revision_for_stale_running``). A row whose
# ``started_at`` predates ``now()`` by more than this window must have been
# claimed via the relaxed branch — the only path that ignores
# ``dispatch_revision`` — which means the originating deploy is dead and the
# revision pin is no longer authoritative. Use a slight grace below the SQL
# threshold (28 min) so we never false-classify a fresh claim whose started_at
# happens to land seconds inside the boundary because of clock skew.
_RESCUE_CLAIM_MIN_START_AGE_SECONDS = 28 * 60


def _is_rescue_claim(job: dict[str, Any]) -> bool:
    """Detect a stale-running or stale-queued rescue claim from the claim RPC.

    The SQL ``claim_morpheuswire_pipeline_job`` RPC has strict queued claims plus
    two rescue branches:

    * stale queued rows whose dispatch_revision belongs to a dead deploy;
    * stale running rows whose original owner stopped heartbeating.

    The Python release-on-revision-mismatch path
    (:func:`_release_stale_revision_claim`) would otherwise immediately bounce
    these rescue rows back to ``queued`` with the dead deploy's
    ``dispatch_revision`` still pinned, creating a release loop. Adopt rescue
    rows instead and clear their stale dispatch metadata.
    """
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    if payload.get("queued_revision_rescue_claimed_at"):
        return True
    started_at = _parse_utc_datetime(job.get("started_at"))
    if started_at is None:
        return False
    age = (datetime.now(timezone.utc) - started_at).total_seconds()
    return age >= _RESCUE_CLAIM_MIN_START_AGE_SECONDS


async def _adopt_rescue_claim(persistence, job: dict) -> dict:
    """Strip the dead-deploy revision pin so we can run a relaxed-branch row.

    The relaxed-running RPC branch handed us a row whose ``dispatch_revision``
    points at a deploy that no longer exists. Clear that pin (and any
    ``required_worker_revision`` pair) so subsequent claim cycles — and any
    downstream release path that might trigger — never re-bounce this row.
    Stamp a ``rescue_claim_*`` audit triple onto the payload and return the
    mutated job for the caller to run.
    """
    project_id = str(job.get("project_id") or "").strip()
    job_key = str(job.get("job_key") or job.get("id") or "").strip()
    if not project_id or not job_key:
        return job

    target_phase = int(job.get("target_phase") or 0)
    active_phase = int(job.get("active_phase") or target_phase or 0)
    payload = dict(job.get("payload") or {}) if isinstance(job.get("payload"), dict) else {}
    prior_dispatch_revision = _job_dispatch_revision(job)
    rescue_payload = _clear_dispatch_revision_metadata(dict(payload))
    rescue_payload["_clear_dispatch_revision_metadata"] = True
    rescue_payload["rescue_claim_at"] = _utc_iso()
    rescue_payload["rescue_claim_by"] = WORKER_NAME
    rescue_payload["rescue_claim_prior_dispatch_revision"] = prior_dispatch_revision or None
    rescue_payload["rescue_claim_worker_revision"] = _normalise_revision(WORKER_BUILD_REVISION)
    try:
        still_owned = await _heartbeat_claimed_job(
            persistence,
            job,
            project_id=project_id,
            job_key=job_key,
            progress=int(job.get("progress") or 0),
            message=str(job.get("message") or ""),
            active_phase=active_phase,
            target_phase=target_phase,
            payload=rescue_payload,
        )
        if not still_owned:
            raise ProjectFenceOwnershipLost(
                f"project fence lost while adopting rescue claim for {project_id}/{job_key}"
            )
    except ProjectFenceOwnershipLost:
        raise
    except Exception as exc:  # pragma: no cover - best-effort adopt
        log_exception(
            LOGGER,
            "worker_rescue_claim_adopt_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            job_key=job_key,
            prior_dispatch_revision=prior_dispatch_revision,
        )
        # Fail-open: the row is already running with us as the claimer.
        # Continue with the in-memory mutation so the run still proceeds and
        # downstream emits the rescue audit fields.
        mutated = dict(job)
        mutated["payload"] = rescue_payload
        return mutated
    log_event(
        LOGGER,
        logging.WARNING,
        "worker_rescue_claim_adopted",
        project_id=project_id,
        job_key=job_key,
        worker_name=WORKER_NAME,
        prior_dispatch_revision=prior_dispatch_revision,
        message=(
            "Adopted a stale-running rescue claim and cleared the dead "
            "deploy's dispatch_revision pin."
        ),
    )
    mutated = dict(job)
    mutated["payload"] = rescue_payload
    return mutated


async def _release_stale_revision_claim(persistence, job: dict) -> None:
    """Release a claimed row that was dispatched by a different build.

    The claim RPC has already flipped the row to running by the time the
    Python worker sees it. Requeue with a cooldown window so a stale
    worker on the old revision does not immediately re-claim the same row
    and flood the event log with release events.

    Operator visibility: job.message + pipeline_events carry an explicit
    wait reason so the studio does not show a misleading
    "Starting shortly — a worker slot is available" while claims thrash.
    """
    project_id = str(job.get("project_id") or "").strip()
    job_key = str(job.get("job_key") or job.get("id") or "").strip()
    if not project_id or not job_key:
        return

    target_phase = int(job.get("target_phase") or 0)
    active_phase = int(job.get("active_phase") or target_phase or 0)
    payload = dict(job.get("payload") or {}) if isinstance(job.get("payload"), dict) else {}
    dispatch_revision = _job_dispatch_revision(job)
    worker_revision = _normalise_revision(WORKER_BUILD_REVISION)
    release_payload = dict(payload)
    # Drop the pin entirely. Keeping required_worker_revision == a web
    # RAILWAY_DEPLOYMENT_ID that no worker will ever stamp causes infinite
    # claim→release thrash while the UI says "slot available". Clear + short
    # cooldown lets the *current* worker fleet run the job.
    release_payload = _clear_dispatch_revision_metadata(release_payload)
    release_payload["stale_revision_claim_released_at"] = _utc_iso()
    release_payload["stale_revision_claim_released_by"] = WORKER_NAME
    release_payload["stale_worker_revision"] = worker_revision
    release_payload["cleared_dispatch_revision"] = dispatch_revision or None
    release_payload["wait_reason"] = "stale_revision_cleared"
    cooldown_sec = min(15, int(_STALE_REVISION_RELEASE_COOLDOWN_SECONDS))
    eligible_at = (
        datetime.now(timezone.utc)
        + timedelta(seconds=cooldown_sec)
    ).isoformat()
    operator_message = (
        "Cleared stale build-revision pin "
        f"(was {dispatch_revision or 'unknown'}; this worker {worker_revision or 'unknown'}) "
        f"— requeued ~{cooldown_sec}s for any current worker. Not a free-slot delay."
    )
    if await _hold_if_user_stopped(
        persistence,
        job,
        project_id=project_id,
        job_key=job_key,
        target_phase=target_phase,
        active_phase=active_phase,
        progress=int(job.get("progress") or 0),
        payload=release_payload,
        message="Stopped by user",
        owner_user_id=str(job.get("owner_user_id") or "").strip() or None,
        owner_email=str(job.get("owner_email") or "").strip() or None,
    ):
        return
    try:
        await _transition_claimed_job(
            persistence,
            job,
            project_id=project_id,
            job_key=job_key,
            status="queued",
            progress=int(job.get("progress") or 0),
            message=operator_message,
            active_phase=active_phase,
            target_phase=target_phase,
            cancel_requested=False,
            payload=release_payload,
            owner_user_id=str(job.get("owner_user_id") or "").strip() or None,
            owner_email=str(job.get("owner_email") or "").strip() or None,
            next_eligible_at=eligible_at,
        )
    except Exception as exc:
        log_exception(
            LOGGER,
            "worker_stale_revision_release_failed",
            exc,
            project_id=project_id,
            job_key=job_key,
            worker_revision=worker_revision,
            dispatch_revision=dispatch_revision,
        )
        return
    log_event(
        LOGGER,
        logging.WARNING,
        "worker_stale_revision_claim_released",
        project_id=project_id,
        job_key=job_key,
        worker_name=WORKER_NAME,
        worker_origin=WORKER_ORIGIN,
        worker_revision=worker_revision,
        dispatch_revision=dispatch_revision,
        message=operator_message,
    )
    # Canonical operator event name for feeds/search.
    log_event(
        LOGGER,
        logging.WARNING,
        "worker_claim_released_stale_revision",
        project_id=project_id,
        job_key=job_key,
        worker_name=WORKER_NAME,
        worker_origin=WORKER_ORIGIN,
        worker_revision=worker_revision,
        dispatch_revision=dispatch_revision,
        cooldown_seconds=cooldown_sec,
        message=operator_message,
    )
    with suppress(Exception):
        await persistence.append_pipeline_event(
            project_id=project_id,
            event="worker_claim_released_stale_revision",
            level="warning",
            job_key=job_key,
            message=operator_message,
            details={
                "wait_reason": "stale_revision",
                "dispatch_revision": dispatch_revision or None,
                "worker_revision": worker_revision or None,
                "worker_name": WORKER_NAME,
                "worker_origin": WORKER_ORIGIN,
                "cooldown_seconds": cooldown_sec,
                "next_eligible_at": eligible_at,
            },
        )


async def run_claimed_job(job: dict) -> None:
    persistence = get_persistence_client()
    if persistence is None:
        raise RuntimeError("Supabase persistence is required for the queue worker.")

    project_id = str(job.get("project_id") or "").strip()
    job_key = str(job.get("job_key") or job.get("id") or "").strip()
    target_phase = int(job.get("target_phase") or 0)
    if not project_id or not job_key:
        return

    if job_key == "production_stop":
        await _run_director_stop_cleanup(persistence, job, project_id=project_id)
        return

    if job_key == "operator_av_audit":
        from workers.av_audit import run_claimed_av_audit
        await run_claimed_av_audit(persistence, job, worker_name=WORKER_NAME, worker_origin=WORKER_ORIGIN)
        return

    # Pillar 1.3 — adopt the web-issued correlation_id (injected into
    # payload.correlation_id by server.py at dispatch time) so every log
    # line, every pipeline_events row, and the downstream pipeline/orchestrator.py
    # subprocess observe the same trace ID. If the payload is missing one
    # (old queued jobs, direct claim for testing) we mint a fresh UUID4 so
    # the trace is always non-empty. The token is released at the end of
    # _run_claimed_job_body via try/finally so ContextVar state never leaks
    # into the next claimed job on this worker slot.
    payload = job.get("payload") or {}
    inbound_cid = ""
    if isinstance(payload, dict):
        inbound_cid = str(payload.get("correlation_id") or "").strip()
    # Pillar 3.1 — the payload value originates in a Supabase DB write
    # performed by the gateway at job-dispatch time (server.py /
    # web_gateway.py), NOT from a client header. It is therefore a
    # trusted server-owned identifier and we re-bind it verbatim so the
    # cross-service trace chain (gateway → jobs row → worker → subprocess)
    # stays intact. The gateway-side trust gate already rejected any
    # client claim before the cid was persisted.
    correlation_tokens = bind_correlation_id(inbound_cid, "worker", trusted=True)
    try:
        log_event(
            LOGGER,
            logging.INFO,
            "worker_correlation_bound",
            project_id=project_id,
            job_key=job_key,
            correlation_id=current_correlation_id(),
            inbound=bool(inbound_cid),
        )
        await _run_claimed_job_with_usage(job, persistence, project_id, job_key, target_phase)
    finally:
        reset_correlation_id(correlation_tokens)


async def _run_director_stop_cleanup(persistence, job: dict, *, project_id: str) -> None:
    """Unpaid maintenance: no scratch, SDK/executor config, or new usage job."""
    from workers.director_result import stop_unsubmitted_director, reconcile_director_usage, finish_director_usage, terminal_claim
    payload = job.get("payload") or {}
    request = payload.get("ms_director_stop") or {}
    if request.get("format") != "ms.director_stop/v1":
        raise ValueError("Production cleanup requires a durable owner Stop request")
    user_id = str(job.get("owner_user_id") or "")
    binding = {"run_id": request["run_id"]}
    stopped = await stop_unsubmitted_director(persistence, binding=binding, user_id=user_id, job=job)
    usage_ids = await reconcile_director_usage(persistence, binding=binding, user_id=user_id,
        project_id=project_id, job_key=request["original_job_key"], current_usage_id=request.get("original_usage_job_id"))
    # Cleanup creates no new usage attribution. Finish the original terminal
    # rows while this maintenance fence is held, so a crash cannot publish a
    # successful cleanup before those rows close. Replaying cleanup remains
    # safe even when its original usage already ended.
    await finish_director_usage(persistence, binding=binding, user_id=user_id, job=job, usage_ids=usage_ids, status="canceled")
    await _transition_claimed_job(persistence, job, project_id=project_id, job_key="production_stop", status="complete",
        progress=100, message="Stopped reservations reconciled; existing provider requests retain their original holds"
            if stopped.get("unresolved_attempts") else "Stopped reservations reconciled",
        active_phase=0, target_phase=0, cancel_requested=False,
        payload={**payload, "ms_director_terminal_claim": terminal_claim(job)}, result=stopped)


async def _run_claimed_job_with_usage(
    job: dict,
    persistence,
    project_id: str,
    job_key: str,
    target_phase: int,
) -> None:
    # Activate the usage context for this async task before any tracker
    # calls fire. _track_xai_usage in pipeline/llm/xai_client.py reads project /
    # user / team from this ContextVar; without it, morpheuswire_token_usage
    # rows land with NULL attribution (what Dana's audit flagged as the
    # biggest data-quality bug). The with-block scopes the context to
    # this job so the next claim starts fresh. team_id is left unset —
    # UsageTracker.record_token_usage resolves it from project_id via
    # _team_for_project at write time.
    capture_decision = await _job_improvement_capture_decision(
        persistence,
        owner_user_id=str(job.get("owner_user_id") or "").strip(),
    )
    full_observability = bool(capture_decision.get("enabled"))
    with activate_usage_context(
        project_id=project_id,
        user_id=(str(job.get("owner_user_id") or "").strip() or None),
        run_id=job_key,
        phase=f"phase_{target_phase}",
    ), activate_full_pipeline_observability(
        full_observability,
        project_id=project_id,
        job_key=job_key,
        run_id=job_key,
        user_id=(str(job.get("owner_user_id") or "").strip() or None),
        consent_event_id=str(capture_decision.get("consent_event_id") or "") or None,
        policy_version=str(capture_decision.get("policy_version") or "") or None,
    ):
        await _run_claimed_job_body(
            job,
            persistence,
            project_id,
            job_key,
            target_phase,
            full_observability_enabled=full_observability,
            improvement_capture_decision=capture_decision,
        )


async def _append_worker_lifecycle_event(
    persistence,
    *,
    project_id: str,
    job_key: str,
    target_phase: int,
    event: str,
    stage: str,
    message: str,
    job: dict[str, Any] | None = None,
    details: dict[str, Any] | None = None,
    level: str = "info",
) -> None:
    """Persist normal worker lifecycle milestones.

    core.logging intentionally writes only warning+ events to the persistent
    sink. These explicit rows keep successful runs visible in Admin Console
    timeline/report surfaces without flooding the sink with every INFO log.
    """
    if persistence is None:
        return
    payload = {
        "target_phase": target_phase,
        "worker_name": WORKER_NAME,
        "worker_origin": WORKER_ORIGIN,
        "worker_build_revision": WORKER_BUILD_REVISION,
        **(details or {}),
    }
    with suppress(Exception):
        await persistence.append_pipeline_event(
            project_id=project_id,
            event=event,
            level=level,
            job_key=job_key,
            run_id=job_key,
            phase=f"phase_{target_phase}",
            stage=stage,
            message=message,
            details=payload,
            owner_user_id=str((job or {}).get("owner_user_id") or "").strip() or None,
            owner_email=str((job or {}).get("owner_email") or "").strip() or None,
        )
        flush_events = getattr(persistence, "_flush_event_buffer", None)
        if callable(flush_events):
            flush_result = flush_events()
            if asyncio.iscoroutine(flush_result):
                await flush_result


async def _maybe_send_phase_completion_email(
    persistence,
    *,
    project_id: str,
    job_key: str,
    target_phase: int,
    job: dict[str, Any] | None = None,
) -> None:
    """Email the project owner that a phase landed so they come back.

    Errors never affect the job outcome (same contract as the lifecycle
    event above), but the opt-out check fails CLOSED: the preference on
    user_profiles.phase_complete_email_opt_in must be readable before
    anything is sent, so a transient profiles outage can never override a
    stored opt-out. A missing row is not a failed read — the user simply
    never persisted a profile, and the column default (opt-in) applies.
    """
    if not email_notifications.email_notifications_configured():
        return
    job_row = job or {}
    owner_email = str(job_row.get("owner_email") or "").strip()
    owner_user_id = str(job_row.get("owner_user_id") or "").strip()
    if not owner_user_id or persistence is None:
        # Without the owner id the opt-out cannot be checked at all.
        return
    try:
        profile_rows = await persistence.select_rows(
            "user_profiles",
            columns="phase_complete_email_opt_in",
            filters={"user_id": f"eq.{owner_user_id}", "limit": "1"},
        )
    except Exception:
        LOGGER.debug(
            "Phase email preference unreadable for %s/%s; skipping send",
            project_id,
            job_key,
            exc_info=True,
        )
        return
    profile_opt_in = (
        profile_rows[0].get("phase_complete_email_opt_in") if profile_rows else None
    )

    # The bell on the project wins; unset inherits the account default. Read
    # separately from the profile because a failure to read the PROJECT
    # preference must not be treated as an opt-out — the account-level answer is
    # still authoritative in that case, and the profile read above already
    # failed closed on its own error.
    project_opt_in: bool | None = None
    with suppress(Exception):
        project_rows = await persistence.select_rows(
            "morpheuswire_projects",
            columns="gate_notify_opt_in",
            filters={"id": f"eq.{project_id}", "limit": "1"},
        )
        if project_rows:
            project_opt_in = project_rows[0].get("gate_notify_opt_in")

    if not gate_reminders.notifications_enabled(project_opt_in, profile_opt_in):
        return
    project_name = ""
    with suppress(Exception):
        rows = await persistence.select_rows(
            "user_projects",
            columns="name,owner_email",
            filters={"id": f"eq.{project_id}", "limit": "1"},
        )
        if rows:
            project_name = str(rows[0].get("name") or "").strip()
            if not owner_email:
                owner_email = str(rows[0].get("owner_email") or "").strip()
    if not owner_email:
        return
    await email_notifications.send_phase_complete_email(
        to=owner_email,
        project_id=project_id,
        project_name=project_name,
        target_phase=target_phase,
        completion_message=default_job_complete_message(job_key, target_phase),
    )


# ---- gate reminders ("tell me when it needs me") ----------------------------
# Migration 20260811140000 added the stamps and core/gate_reminders.py the
# rules; until 2026-09-04 nothing wrote the stamps or ran the sweep, so the
# only mail a waiting project ever sent was the one at completion.

WORKER_GATE_REMINDER_SWEEP_SECONDS = float(
    os.getenv("MORPHEUSWIRE_GATE_REMINDER_SWEEP_SECONDS", "1800") or "1800"
)
_LAST_GATE_REMINDER_SWEEP = 0.0


async def _mark_gate_waiting_best_effort(persistence, project_id: str) -> None:
    mark = getattr(persistence, "mark_gate_waiting", None)
    if not callable(mark) or not project_id:
        return
    try:
        await mark(project_id)
    except Exception:
        LOGGER.debug("gate_waiting_mark_failed project=%s", project_id, exc_info=True)


async def _clear_gate_waiting_best_effort(persistence, project_id: str) -> None:
    clear = getattr(persistence, "clear_gate_waiting", None)
    if not callable(clear) or not project_id:
        return
    try:
        await clear(project_id)
    except Exception:
        LOGGER.debug("gate_waiting_clear_failed project=%s", project_id, exc_info=True)


async def _maybe_sweep_gate_reminders(persistence) -> None:
    global _LAST_GATE_REMINDER_SWEEP
    now = time.monotonic()
    if now - _LAST_GATE_REMINDER_SWEEP < WORKER_GATE_REMINDER_SWEEP_SECONDS:
        return
    _LAST_GATE_REMINDER_SWEEP = now
    try:
        sent = await _sweep_gate_reminders(persistence)
    except Exception:
        LOGGER.debug("gate_reminder_sweep_failed", exc_info=True)
        return
    if sent:
        LOGGER.info("gate_reminder_sweep_sent count=%d", sent)


async def _sweep_gate_reminders(persistence, *, now=None) -> int:
    """Email every project that has waited at a gate long enough for a nudge.

    Preferences fail closed exactly like the completion email: an unreadable
    profile row means no send. Returns the number of reminders handed to the
    provider.
    """
    if not email_notifications.email_notifications_configured():
        return 0
    lister = getattr(persistence, "list_gate_waiting_projects", None)
    if not callable(lister):
        return 0
    rows = await lister()
    sent = 0
    for row in rows or []:
        project_id = str(row.get("id") or "").strip()
        if not project_id:
            continue
        if not gate_reminders.due_for_reminder(
            row.get("gate_waiting_since"), row.get("gate_last_reminded_at"), now=now
        ):
            continue
        owner_user_id = str(row.get("owner_user_id") or "").strip()
        if not owner_user_id:
            continue
        try:
            profile_rows = await persistence.select_rows(
                "user_profiles",
                columns="phase_complete_email_opt_in",
                filters={"user_id": f"eq.{owner_user_id}", "limit": "1"},
            )
        except Exception:
            LOGGER.debug("gate_reminder_preference_unreadable project=%s", project_id, exc_info=True)
            continue
        profile_opt_in = profile_rows[0].get("phase_complete_email_opt_in") if profile_rows else None
        if not gate_reminders.notifications_enabled(row.get("gate_notify_opt_in"), profile_opt_in):
            continue
        owner_email = str(row.get("owner_email") or "").strip()
        if not owner_email:
            owner_email = (await email_notifications.resolve_user_email(owner_user_id)) or ""
        if not owner_email:
            continue
        delivered = await email_notifications.send_gate_reminder_email(
            to=owner_email,
            project_id=project_id,
            project_name=str(row.get("name") or ""),
            waiting_since=row.get("gate_waiting_since"),
            now=now,
        )
        if delivered:
            sent += 1
            mark = getattr(persistence, "mark_gate_reminded", None)
            if callable(mark):
                try:
                    await mark(project_id)
                except Exception:
                    LOGGER.debug("gate_reminded_mark_failed project=%s", project_id, exc_info=True)
    return sent


async def _job_improvement_capture_decision(
    persistence,
    *,
    owner_user_id: str,
) -> dict[str, Any]:
    """Resolve raw improvement capture from user consent only.

    Payload flags, project switches, and process environment variables are not
    authorization. The database RPC is the source of truth for both the latest
    event and the active beta_user grant.
    """
    decision: dict[str, Any] = {
        "enabled": False,
        "user_id": owner_user_id or None,
        "consent_event_id": None,
        "policy_version": IMPROVEMENT_POLICY_VERSION,
    }
    if not persistence or not owner_user_id:
        return decision
    try:
        rows = await persistence.select_rows(
            "morpheuswire_improvement_consent_events",
            filters={
                "user_id": f"eq.{owner_user_id}",
                "order": "occurred_at.desc,created_at.desc",
                "limit": "1",
            },
            columns="id,enabled,policy_version,occurred_at,created_at",
        )
        if not rows:
            return decision
        event = rows[0]
        if event.get("enabled") is not True:
            return decision
        if str(event.get("policy_version") or "") != IMPROVEMENT_POLICY_VERSION:
            return decision
        event_id = str(event.get("id") or "").strip()
        if not event_id:
            return decision
        allowed = await persistence.rpc(
            "morpheuswire_improvement_capture_allowed",
            {
                "p_user_id": owner_user_id,
                "p_consent_event_id": event_id,
                "p_policy_version": IMPROVEMENT_POLICY_VERSION,
            },
        )
        if allowed is True:
            decision.update({"enabled": True, "consent_event_id": event_id})
    except Exception as exc:  # noqa: BLE001 - capture fails closed
        log_event(
            LOGGER,
            logging.WARNING,
            "improvement_capture_decision_failed",
            user_id=owner_user_id,
            error_type=type(exc).__name__,
        )
    return decision


def _workflow_run_uuid(job: dict[str, Any], project_id: str, job_key: str) -> str:
    candidate = str(job.get("id") or "").strip()
    try:
        return str(uuid.UUID(candidate))
    except (ValueError, TypeError, AttributeError):
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"morpheuswire:{project_id}:{job_key}"))


_UI_APPROVAL_COLUMN_MAP = {
    "skeleton_approved_at": "skeletonApprovedAt",
    "pre_assets_approved_at": "preAssetsApprovedAt",
    "references_approved_at": "referencesApprovedAt",
    "script_approved_at": "scriptApprovedAt",
    "timeline_approved_at": "timelineApprovedAt",
    "video_approved_at": "videoApprovedAt",
}


async def _hydrate_workspace_state_from_user_projects(
    persistence: Any,
    project_id: str,
    project_dir: Path,
) -> None:
    """Write durable checkpoint approvals from user_projects into the local
    ui_workspace_state.json before the pipeline subprocess runs.

    Queue-mode workers do not share a live sidecar filesystem, so the
    ui_workspace_state.json written by the web runtime is not guaranteed to be
    in the hydrated project tree. Without this overlay the pipeline's
    sync_ui_approvals() sees no approvals and fails on the first gate check.
    """
    try:
        rows = await persistence.select_rows(
            "user_projects",
            filters={"id": f"eq.{project_id}", "limit": "1"},
            columns=",".join(_UI_APPROVAL_COLUMN_MAP.keys()),
        )
    except Exception as exc:
        log_exception(
            LOGGER,
            "worker_workspace_state_db_read_failed",
            exc,
            project_id=project_id,
        )
        return
    if not rows:
        return
    row = rows[0]
    approvals: dict[str, str] = {}
    for db_col, ui_key in _UI_APPROVAL_COLUMN_MAP.items():
        value = row.get(db_col)
        if value:
            approvals[ui_key] = str(value)
    state_path = project_dir / "logs" / "ui_workspace_state.json"
    existing: dict[str, Any] = {}
    if state_path.is_file():
        try:
            existing = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing = {}
    if not isinstance(existing, dict):
        existing = {}
    # Supabase is the durable approval authority.  Replace the hydrated cache
    # exactly, including with an empty mapping after a full revocation.  A
    # truthy overlay leaves revoked higher rungs behind and makes completion
    # reconciliation stamp the project back onto a stale later gate.
    existing["approvals"] = approvals
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps(existing, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


async def _verify_project_creation_hydration(
    persistence: Any,
    project_id: str,
    expected_owner_user_id: str,
    project_dir: Path,
) -> list[str]:
    """Verify new project bootstrap files against their durable create receipt.

    Legacy project IDs predate the create receipt and retain their existing
    hydration path. New IDs may start work only when the owner row says create
    is ready, its confirmed asset identities still match Supabase, and the
    hydrated scratch bytes match those checksums.
    """
    if not project_id.startswith("project_"):
        return []
    rows = await persistence.select_rows(
        "user_projects",
        filters={"id": f"eq.{project_id}", "limit": "1"},
        columns="id,owner_user_id,manifest_summary",
    )
    if not rows:
        return ["project_creation_receipt"]
    if str(rows[0].get("owner_user_id") or "") != expected_owner_user_id:
        return ["project_creation_receipt"]
    contract = ((rows[0].get("manifest_summary") or {}).get("creationContract") or {})
    confirmed = contract.get("confirmedAssets")
    if (contract.get("version") != "morpheus.project_creation/v1"
            or contract.get("state") != "ready"
            or not isinstance(confirmed, list)
            or not {str(item.get("logicalPath") or "") for item in confirmed
                    if isinstance(item, dict)}.issuperset(
                        {"project_manifest.json", "source_files/onboarding_config.json"})):
        return ["project_creation_receipt"]

    invalid: list[str] = []
    for identity in confirmed:
        if not isinstance(identity, dict):
            invalid.append("project_creation_receipt")
            continue
        rel = str(identity.get("logicalPath") or "").strip()
        if not rel:
            invalid.append("project_creation_receipt")
            continue
        row = await persistence.get_asset_by_rel_path(project_id, rel)
        if (not isinstance(row, dict)
                or row.get("storage_bucket") != identity.get("bucket")
                or row.get("storage_object_path") != identity.get("objectPath")):
            invalid.append(rel)
            continue
        # The receipt establishes the owner and input storage paths. Source
        # and manifest uploads upsert by project/logical path, retaining the
        # asset id when authorized edits change bytes. Verify scratch against
        # the current durable index rather than the immutable create checksum.
        current_sha = str(row.get("checksum_sha256") or "")
        current_size = row.get("byte_size")
        try:
            content = (project_dir / rel).read_bytes()
        except OSError:
            invalid.append(rel)
            continue
        if (hashlib.sha256(content).hexdigest() != current_sha
                or len(content) != current_size):
            invalid.append(rel)
    return sorted(set(invalid))


async def _verify_storyatom_launch_assets_hydration(
    persistence: Any,
    project_id: str,
    intent: dict[str, Any],
    project_dir: Path,
) -> list[str]:
    """Verify immutable launch asset identities against rows and hydrated bytes."""
    identities = intent.get("confirmed_assets")
    if not isinstance(identities, list) or not identities:
        return ["storyatom_launch_assets"]
    invalid: list[str] = []
    for identity in identities:
        if not isinstance(identity, dict):
            invalid.append("storyatom_launch_assets")
            continue
        rel = str(identity.get("logicalPath") or "").strip()
        row = await persistence.get_asset_by_rel_path(project_id, rel) if rel else None
        if (not isinstance(row, dict)
                or str(row.get("id") or "") != str(identity.get("assetId") or "")
                or row.get("storage_bucket") != identity.get("bucket")
                or row.get("storage_object_path") != identity.get("objectPath")
                or row.get("checksum_sha256") != identity.get("sha256")
                or row.get("byte_size") != identity.get("byteSize")):
            invalid.append(rel or "storyatom_launch_assets")
            continue
        try:
            content = (project_dir / rel).read_bytes()
        except OSError:
            invalid.append(rel)
            continue
        if (hashlib.sha256(content).hexdigest() != identity.get("sha256")
                or len(content) != identity.get("byteSize")):
            invalid.append(rel)
    return sorted(set(invalid))


async def _claim_durable_storyatom_launch_intent(
    persistence: Any,
    job: dict[str, Any],
    *,
    project_id: str,
    job_key: str,
    owner_user_id: str,
) -> dict[str, Any]:
    """Claim the already-persisted initial launch; never build one from scratch."""
    queue_payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    intent_id = str(queue_payload.get("storyatom_launch_intent_id") or "").strip()
    claim_intent = getattr(persistence, "claim_storyatom_launch_intent", None)
    if not intent_id or not callable(claim_intent):
        raise RuntimeError(
            "storyatom_launch_intent_missing: worker cannot reconstruct launch authority"
        )
    fence_token = str(job.get("project_fence_token") or "").strip()
    try:
        fence_version = int(job.get("project_fence_version") or 0)
    except (TypeError, ValueError):
        fence_version = 0
    worker_name = str(job.get("worker_name") or job.get("claimed_by") or "").strip()
    if not fence_token or fence_version <= 0 or not worker_name:
        raise RuntimeError("storyatom_launch_fence_missing: worker claim is not fenced")
    try:
        intent = await claim_intent(
            intent_id=intent_id,
            project_id=project_id,
            job_id=str(job.get("id") or ""),
            worker_name=worker_name,
            fence_token=fence_token,
            fence_version=fence_version,
        )
    except Exception as exc:
        if "storyatom_launch_stale_inputs" in str(exc):
            raise RuntimeError(
                "storyatom_launch_stale_inputs: durable launch inputs changed after intent creation"
            ) from exc
        raise
    if not isinstance(intent, dict):
        raise RuntimeError(
            "storyatom_launch_claim_rejected: durable intent or worker fence is not claimable"
        )
    launch_inputs = intent.get("launch_inputs")
    revision = intent.get("input_revision")
    if (
        intent.get("contract_version") != "morpheus.storyatom_launch/v1"
        or intent.get("project_id") != project_id
        or intent.get("job_key") != job_key
        or str(intent.get("owner_user_id") or "") != str(owner_user_id or "")
        or not isinstance(revision, str)
        or len(revision) != 64
        or any(char not in "0123456789abcdef" for char in revision)
        or not isinstance(launch_inputs, dict)
        or launch_inputs.get("operation") != "atom_outline"
        or launch_inputs.get("jobKey") != "atom_outline"
        or launch_inputs.get("targetPhase") != 1
        or launch_inputs.get("skeletonOnly") is not True
    ):
        raise RuntimeError("storyatom_launch_contract_invalid: durable intent is not executable")
    return intent


_STORYATOM_LAUNCH_FAILURE_CODES = frozenset({
    "storyatom_launch_intent_missing",
    "storyatom_launch_fence_missing",
    "storyatom_launch_stale_inputs",
    "storyatom_launch_claim_rejected",
    "storyatom_launch_contract_invalid",
    "storyatom_launch_assets_mismatch",
    "storyatom_launch_authorization_unavailable",
    "storyatom_launch_fence_lost",
})


def _worker_supervisor_failure_cause(exc: BaseException) -> str:
    """Preserve known pre-subprocess contract failures in durable diagnostics."""
    detail = str(exc)
    code = detail.split(":", 1)[0].strip()
    if code in _STORYATOM_LAUNCH_FAILURE_CODES:
        return code
    if "worker_hydrate_incomplete" in detail:
        return "worker_hydrate_incomplete"
    if "worker_prerequisite_incomplete" in detail:
        return "worker_prerequisite_incomplete"
    return "worker_exception"


def _authorized_initial_storyatom_launch(job: dict[str, Any]) -> bool:
    """Only this worker's successful durable authorization establishes the fact."""
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    intent_id = str(payload.get("storyatom_launch_intent_id") or "").strip()
    return bool(
        str(job.get("project_id") or "").startswith("project_")
        and job.get("job_key") == "atom_outline"
        and intent_id
        and job.get("_storyatom_launch_invocation_authorized") == intent_id
    )


def _initial_launch_reconciliation_payload(
    job: dict[str, Any], payload: dict[str, Any], *, reason: str,
) -> dict[str, Any]:
    """Retain the failure evidence while enabling user retry from checkpoint."""
    result = dict(payload)
    result.setdefault("failure_cause", reason)
    result.update({
        "storyatom_launch_intent_id": str((job.get("payload") or {}).get("storyatom_launch_intent_id") or ""),
        "retryable": True,
        "requires_user_input": True,
        "recovery_mode": "manual",
        "repair_classification": "resume_from_checkpoint",
        "resolutionAction": "resume_from_checkpoint",
    })
    result.pop("launchRecoveryBlocked", None)
    result.pop("launch_recovery_blocked", None)
    return result


_INITIAL_LAUNCH_RECONCILIATION_MESSAGE = (
    "Story Atom launch stopped after invocation authorization. "
    "Its outcome needs reconciliation before another launch."
)


_ACTIVE_UPSTREAM_JOB_STATUSES = frozenset(
    {
        "queued",
        "pending",
        "claimed",
        "running",
        "in_progress",
        "starting",
    }
)
_TERMINAL_FAILURE_JOB_STATUSES = frozenset({"error", "failed"})


async def _storyatom_job_prerequisite_issues(
    persistence: Any,
    project_id: str,
    job_key: str,
    project_dir: Path,
) -> list[str]:
    """Fail paid/downstream jobs closed while an upstream author is active.

    Approval timestamps can be written before the worker started by that
    approval has reached its terminal sync.  Queue concurrency then lets two
    jobs mutate and compact the same project tree at once.  Check both halves
    of readiness: the durable producer row must not be active, and the
    current Story Atom checkpoint must carry the fact that producer owes.

    A terminal producer can have usable story facts while a later artifact
    failed. Admit consumers whose required fact is current without changing
    the producer's status, diagnostic or recovery eligibility. Active producers
    still block, and an error row with a false fact still fails closed.
    Projects retained without historical queue rows are accepted when their
    graph fact is current.
    """
    from pipeline.storyatom.graph_handle import open_story_atom_graph
    from pipeline.storyatom.story_patch import pending_project_asks

    if job_key in {"frame_generation", "video_generation"}:
        pending = pending_project_asks(project_dir)
        if pending:
            return ["Story Atom must apply pending story edits before rendering: "
                    + ", ".join(ask.ask_id for ask in pending)
                    + ". Resume script authoring to rebuild the current packages."]

    story_atom = open_story_atom_graph(project_dir)
    if not story_atom.ready:
        return []

    producer_keys: tuple[str, ...]
    required_fact: str
    if job_key == "script_generation":
        producer_keys = ("reference_build",)
        required_fact = "references_complete"
    elif job_key == "frame_generation":
        producer_keys = ("script_generation",)
        required_fact = "beats_compiled"
    elif job_key == "video_generation":
        producer_keys = ("script_generation", "frame_generation")
        from pipeline.storyatom.adapter import storyatom_authors_pages

        required_fact = (
            "stage4_packaged"
            if storyatom_authors_pages(project_dir)
            else "frames_rendered"
        )
    else:
        return []

    facts = story_atom.gate_facts()
    fact_ready = bool(facts.get(required_fact))
    issues: list[str] = []
    get_pipeline_job = getattr(persistence, "get_pipeline_job", None)
    if get_pipeline_job is not None:
        for producer_key in producer_keys:
            row = await get_pipeline_job(project_id, producer_key)
            if row is None:
                continue
            status = str(row.get("status") or "").strip().lower()
            if status in _ACTIVE_UPSTREAM_JOB_STATUSES:
                issues.append(f"{producer_key} status is {status or 'unknown'}")
            elif status in _TERMINAL_FAILURE_JOB_STATUSES:
                # A consumer's input fact is not proof that every producer
                # artifact finished. Keep failed tails (for example script PDF
                # assembly after beats_compiled) retryable and preserve their
                # diagnostics. Only the producer may complete its own job.
                if not fact_ready:
                    issues.append(f"{producer_key} status is {status or 'unknown'}")

    resume_authored_tail = False
    if not fact_ready and job_key == "script_generation" and not issues:
        # References gate initial scene/beat authoring. A durable completed
        # scene/beat fan-out is reused by run_stage3; its later-wave recovery
        # must not depend on the package that this very recovery finishes.
        # Producer failures/active claims above remain blocking, and this
        # evidence never marks reference rendering complete.
        from pipeline.storyatom.adapter import script_tail_resume_ready

        resume_authored_tail = script_tail_resume_ready(project_dir)
    if not fact_ready and not resume_authored_tail:
        issues.append(f"current Story Atom fact {required_fact} is false")
    return issues


async def _run_claimed_job_body(
    job: dict,
    persistence,
    project_id: str,
    job_key: str,
    target_phase: int,
    *,
    full_observability_enabled: bool = False,
    improvement_capture_decision: dict[str, Any] | None = None,
) -> None:

    from workers.checkpoint_publication_bridge import registered_checkpoint_job
    registered_checkpoint = registered_checkpoint_job(job)

    from pipeline.storyatom.chrono_publication import require_verified_publication
    await require_verified_publication(persistence, project_id)

    # Attribution inputs for every LLM / Replicate call this job will make.
    # owner_user_id lives on the job row (migration
    # 20260422040000_pipeline_owner_attribution); team_id has to be
    # resolved from morpheuswire_projects. Missing fields stay None and the
    # downstream writes will still succeed (with null attribution) rather
    # than blocking job execution.
    #
    # Also resolve layout: Studio/gateway authorize media spend under
    # PROJECTS_ROOT/{owner}/{project_id}. If the claimed row still has a
    # null owner (older enqueue paths), fall back to user_projects so the
    # worker hydrates the same tree the UI just authorized against.
    owner_user_id = str(job.get("owner_user_id") or "").strip() or None
    if not owner_user_id and persistence is not None:
        try:
            fallback = await persistence._project_owner_fallback(project_id)
        except Exception as exc:  # pragma: no cover - best-effort
            log_exception(
                LOGGER,
                "worker_owner_fallback_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
                job_key=job_key,
            )
            fallback = None
        if isinstance(fallback, dict):
            owner_user_id = str(fallback.get("owner_user_id") or "").strip() or None
            if owner_user_id:
                job["owner_user_id"] = owner_user_id
            owner_email_fb = str(fallback.get("owner_email") or "").strip() or None
            if owner_email_fb and not str(job.get("owner_email") or "").strip():
                job["owner_email"] = owner_email_fb
    job_started_at = _job_started_at(job)

    # Circuit breaker: refuse to spawn the subprocess if this (project, job_key)
    # has already failed CIRCUIT_BREAKER_MAX_SAME_FAILURES times in a row with
    # the same stderr fingerprint. Three Guys burned 28 hours and 175 failures
    # in Dana's Apr 23 audit re-running the same MISSING_APPEARS_IN loop —
    # quarantining forces the retry to stop and surfaces the issue to the UI
    # instead of silently chewing through the queue.
    existing_breaker = _read_circuit_breaker(job)
    same_count = int(existing_breaker.get("same_count") or 0)
    total_count = int(existing_breaker.get("total_count") or same_count)
    distinct_sigs = int(existing_breaker.get("distinct_signatures") or 0)
    if same_count >= CIRCUIT_BREAKER_MAX_SAME_FAILURES:
        quarantine_reason = f"{same_count} consecutive same-signature failures"
    elif total_count >= CIRCUIT_BREAKER_MAX_TOTAL_FAILURES:
        quarantine_reason = f"{total_count} total failures"
    elif distinct_sigs >= CIRCUIT_BREAKER_MAX_DISTINCT_SIGNATURES:
        quarantine_reason = f"{distinct_sigs} distinct failure signatures"
    else:
        quarantine_reason = ""
    if quarantine_reason:
        signature = str(existing_breaker.get("signature") or "")[:16]
        quarantine_payload = dict(job.get("payload") or {})
        quarantine_payload["circuit_breaker"] = {
            **existing_breaker,
            "quarantined_at": _utc_iso(),
            "quarantined_by": WORKER_NAME,
            "quarantine_reason": quarantine_reason,
        }
        await _transition_claimed_job(
            persistence,
            job,
            project_id=project_id,
            job_key=job_key,
            status="error",
            progress=100,
            message=(
                f"Circuit breaker tripped — {quarantine_reason} "
                f"(last signature {signature}). "
                "Fix the underlying error and re-queue."
            ),
            active_phase=target_phase,
            target_phase=target_phase,
            payload=quarantine_payload,
        )
        await _dispatch_worker_alert(
            "ERROR",
            "worker_job_quarantined",
            project_id=project_id,
            job_key=job_key,
            reason=quarantine_reason,
            signature=signature,
        )
        log_event(
            LOGGER,
            logging.ERROR,
            "worker_job_quarantined",
            project_id=project_id,
            job_key=job_key,
            consecutive_failures=same_count,
            total_failures=total_count,
            distinct_signatures=distinct_sigs,
            signature=signature,
        )
        try:
            await persistence.append_pipeline_event(
                project_id=project_id,
                event="circuit_breaker_quarantined",
                level="error",
                job_key=job_key,
                phase=f"phase_{target_phase}",
                error_type="circuit_breaker_quarantined",
                message=(
                    f"Circuit breaker quarantined job after {quarantine_reason} "
                    f"(last signature {signature})."
                ),
                details={
                    "quarantine_reason": quarantine_reason,
                    "same_count": same_count,
                    "total_count": total_count,
                    "distinct_signatures": distinct_sigs,
                    "signature": signature,
                    "worker_name": WORKER_NAME,
                    "target_phase": target_phase,
                },
            )
        except Exception as event_exc:  # pragma: no cover - observability best-effort
            log_exception(
                LOGGER,
                "circuit_breaker_quarantine_event_emit_failed",
                event_exc,
                project_id=project_id,
                job_key=job_key,
            )
        # Refund the hold. This `return` sits ABOVE both settlement paths (the
        # success settle_job and the failure release_hold further down), so a
        # quarantined job used to leave its hold at 'held' forever. A job
        # refused at claim time never spawned the subprocess and bought nothing
        # from any provider, so the whole hold is owed back.
        #
        # Live on 2026-07-28: interknotted frame_generation accumulated 16 held
        # rows / 226 credits this way -- every retry placed a fresh 9-credit
        # hold and was quarantined 0.6s later without running.
        _quarantine_hold_id = str(
            (job.get("payload") or {}).get("economy_hold_id") or ""
        ).strip() if isinstance(job.get("payload"), dict) else ""
        if _quarantine_hold_id:
            try:
                from core.economy_settlement import release_hold as _economy_release_hold

                await _economy_release_hold(
                    _quarantine_hold_id,
                    f"{project_id}:{job_key}",
                    expected_authoring_revision=(
                        _job_expected_authoring_revision(job) or None
                    ),
                )
            except Exception as _econ_exc:
                # WARNING, not debug: this is the refund path. A silent failure
                # here means the user paid for a job that never ran.
                LOGGER.warning(
                    "economy_release_hold_failed hold=%s project=%s job=%s err=%s",
                    _quarantine_hold_id, project_id, job_key, _econ_exc, exc_info=True,
                )
        return

    # Admin Console: open an overarching usage_job for this pipeline run so
    # every child LLM / Replicate call that fires during the subprocess
    # subtree rolls up under one parent row. The context is activated for
    # the entire function body so downstream async code inside this process
    # (sidecar HTTP requests that reach server.py keep their own context
    # from the request body) can resolve project_id automatically.
    tracker = get_usage_tracker()
    resolved_team_id: str | None = None
    if tracker is not None:
        try:
            resolved_team_id = await tracker._team_for_project(project_id)  # noqa: SLF001
        except Exception:  # noqa: bare-except-ok
            resolved_team_id = None
    usage_handle = None
    _claimed_queue_data = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    _usage_economy_hold_id = str(
        _claimed_queue_data.get("economy_hold_id") or ""
    ).strip()
    ms_resume_usage = str(_claimed_queue_data.get("ms_director_usage_job_id") or "").strip() if isinstance(_claimed_queue_data.get("ms_director"), dict) else ""
    if tracker is not None and ms_resume_usage:
        from core.usage_tracking import UsageJobHandle
        rows = await persistence.select_rows("morpheuswire_usage_jobs", filters={
            "id": "eq." + ms_resume_usage, "project_id": "eq." + project_id,
            "user_id": "eq." + str(owner_user_id), "pipeline_job_id": "eq." + str(job.get("id") or ""),
            "status": "eq.running", "limit": "1"})
        if not rows:
            raise RuntimeError("Director recovery requires its original live usage job")
        usage_handle = UsageJobHandle(id=ms_resume_usage, project_id=project_id, user_id=owner_user_id,
            team_id=resolved_team_id, job_type="pipeline_run", metadata=rows[0].get("metadata") or {})
    if tracker is not None and usage_handle is None:
        try:
            usage_handle = await tracker.start_job(
                project_id=project_id,
                user_id=owner_user_id,
                team_id=resolved_team_id,
                job_type="pipeline_run",
                phase=f"phase_{target_phase}",
                pipeline_job_id=str(job.get("id") or "") or None,
                run_id=job_key,
                metadata={
                    "worker_name": WORKER_NAME,
                    "target_phase": target_phase,
                    "source": "supabase_pipeline_worker",
                    # Exact retry-attempt attribution for the Usage UI and
                    # wallet settlement. project_id:run_id is intentionally
                    # reused across retries and cannot identify an attempt.
                    "economy_hold_id": _usage_economy_hold_id or None,
                },
            )
        except Exception as exc:  # pragma: no cover - best-effort
            log_exception(LOGGER, "usage_tracker_start_failed", exc, project_id=project_id, job_key=job_key)

    log_event(LOGGER, logging.INFO, "worker_job_start", project_id=project_id, job_key=job_key, target_phase=target_phase)
    await _append_worker_lifecycle_event(
        persistence,
        project_id=project_id,
        job_key=job_key,
        target_phase=target_phase,
        event="worker_job_started",
        stage="job_start",
        message="Worker started pipeline job.",
        job=job,
        details={
            "attempt_count": int(job.get("attempt_count") or 0),
            "claimed_by": str(job.get("claimed_by") or job.get("worker_name") or ""),
        },
    )
    # Match gateway layout when the job carries an owner: hydrate into
    # PROJECTS_ROOT/{owner_user_id}/{project_id} so web + worker share one tree
    # and Supabase assets land where Studio resolves the project.
    owner_for_layout = str(job.get("owner_user_id") or "").strip()
    if registered_checkpoint:
        from workers.checkpoint_publication_bridge import registered_claim_root
        hydrate_root = registered_claim_root(PROJECTS_DIR, job, owner_for_layout)
    else:
        hydrate_root = (PROJECTS_DIR / owner_for_layout) if owner_for_layout else PROJECTS_DIR
    hydrate_heartbeat_stop = asyncio.Event()

    async def _hydrate_lease_heartbeat() -> None:
        # Claim leaves status=running with progress 0 and no job-row heartbeat
        # until preflight. A long hydrate then looks permanently stuck and used
        # to be shielded from reclaim by process-level worker heartbeats.
        progress = max(1, int(job.get("progress") or 0))
        while not hydrate_heartbeat_stop.is_set():
            try:
                still_owned = await _heartbeat_claimed_job(
                    persistence,
                    job,
                    project_id=project_id,
                    job_key=job_key,
                    progress=progress,
                    message="Hydrating project tree…",
                    active_phase=target_phase,
                    target_phase=target_phase,
                )
                if not still_owned:
                    return
            except Exception as heartbeat_exc:  # noqa: BLE001 - best-effort lease
                log_exception(
                    LOGGER,
                    "worker_hydrate_heartbeat_failed",
                    heartbeat_exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    job_key=job_key,
                )
            try:
                await asyncio.wait_for(hydrate_heartbeat_stop.wait(), timeout=15.0)
            except asyncio.TimeoutError:
                continue

    hydrate_heartbeat_task = asyncio.create_task(
        _hydrate_lease_heartbeat(),
        name=f"hydrate-heartbeat:{project_id}:{job_key}",
    )
    try:
        project_dir = await persistence.hydrate_project_tree(
            project_id, hydrate_root, force_refresh=True
        )
    finally:
        hydrate_heartbeat_stop.set()
        hydrate_heartbeat_task.cancel()
        with suppress(asyncio.CancelledError):
            await hydrate_heartbeat_task
    try:
        creation_hydration_issues = await _verify_project_creation_hydration(
            persistence, project_id, str(owner_user_id or ""), project_dir
        )
    except Exception as exc:  # noqa: BLE001 - new project starts fail closed on receipt read errors
        log_exception(
            LOGGER,
            "worker_project_creation_receipt_verification_failed",
            exc,
            project_id=project_id,
            job_key=job_key,
        )
        creation_hydration_issues = ["project_creation_receipt"]
    if creation_hydration_issues:
        with suppress(Exception):
            await persistence.append_pipeline_event(
                project_id=project_id,
                event="worker_hydrate_incomplete",
                level="error",
                job_key=job_key,
                message="Worker refused to start because durable project inputs did not hydrate correctly.",
                details={"missing_paths": creation_hydration_issues,
                         "target_phase": target_phase, "worker_name": WORKER_NAME},
            )
        raise RuntimeError(
            "worker_hydrate_incomplete: durable project inputs failed creation-receipt verification"
        )
    storyatom_launch_intent: dict[str, Any] | None = None
    if project_id.startswith("project_") and job_key == "atom_outline":
        storyatom_launch_intent = await _claim_durable_storyatom_launch_intent(
            persistence,
            job,
            project_id=project_id,
            job_key=job_key,
            owner_user_id=str(owner_user_id or ""),
        )
        launch_inputs = storyatom_launch_intent.get("launch_inputs")
        # The durable row, not the queue payload or local project files, pins
        # the operation arguments that will cross the subprocess boundary.
        target_phase = int(launch_inputs["targetPhase"])
        launch_asset_issues = await _verify_storyatom_launch_assets_hydration(
            persistence, project_id, storyatom_launch_intent, project_dir
        )
        if launch_asset_issues:
            raise RuntimeError(
                "storyatom_launch_assets_mismatch: durable intent assets failed hydration verification"
            )
    storyatom_usage_before: set[str] = set()
    if job_key in {
        "atom_outline",
        "skeleton_generation",
        "script_generation",
        "frame_generation",
        "video_generation",
    }:
        try:
            from pipeline.storyatom.observability import usage_call_identities

            storyatom_usage_before = usage_call_identities(project_dir)
        except Exception:  # noqa: BLE001 - terminal contract below fails closed
            LOGGER.warning(
                "worker_storyatom_usage_baseline_failed project_id=%s job_key=%s",
                project_id,
                job_key,
                exc_info=True,
            )
    try:
        await _hydrate_workspace_state_from_user_projects(
            persistence, project_id, project_dir
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        # The job can still run — sync_ui_approvals may fail a gate later —
        # but the hydration failure must stay diagnosable.
        log_exception(
            LOGGER,
            "worker_workspace_state_hydration_failed",
            exc,
            project_id=project_id,
            job_key=job_key,
        )
    ms_claim = isinstance((job.get("payload") or {}).get("ms_director"), dict)
    prerequisite_issues = [] if ms_claim else await _storyatom_job_prerequisite_issues(
        persistence,
        project_id,
        job_key,
        project_dir,
    )
    if prerequisite_issues:
        with suppress(Exception):
            await persistence.append_pipeline_event(
                project_id=project_id,
                event="worker_prerequisite_incomplete",
                level="error",
                job_key=job_key,
                message=(
                    "Worker refused to start against an incomplete or active "
                    "upstream Story Atom stage."
                ),
                details={
                    "issues": prerequisite_issues,
                    "target_phase": target_phase,
                    "worker_name": WORKER_NAME,
                },
            )
        if usage_handle is not None and tracker is not None:
            with suppress(Exception):
                await tracker.complete_job(
                    usage_handle,
                    status="failed",
                    metadata={
                        "reason": "worker_prerequisite_incomplete",
                        "issues": prerequisite_issues,
                    },
                )
        raise RuntimeError(
            "worker_prerequisite_incomplete: " + "; ".join(prerequisite_issues)
        )
    # Clear stale pipeline invalidations for phases this job will rebuild.
    # Without this, `pipeline_runtime_progress` snaps `active_phase` back to
    # the earliest dirty phase (e.g. phase 4) even while the subprocess is
    # running a higher target phase (e.g. phase 6). That stale signature
    # freezes the stuck-progress watchdog and confuses the UI.
    if not ms_claim and job_key not in _MEDIA_STYLE_MUTATION_JOBS:
        with suppress(Exception):
            if target_phase <= 3:
                clear_pipeline_invalidations(project_dir, 1, 2, 3)
            elif target_phase == 4:
                clear_pipeline_invalidations(project_dir, 1, 2, 3, 4)
            else:
                clear_pipeline_invalidations(
                    project_dir, *range(1, int(target_phase) + 1)
                )
    required_paths = (
        project_dir / "project_manifest.json",
        project_dir / "source_files" / "onboarding_config.json",
    )
    missing_paths = [path.relative_to(project_dir).as_posix() for path in required_paths if not path.exists()]
    if missing_paths:
        # Phase-3 loop fix D (2026-04-24): surface a structured
        # `worker_hydrate_incomplete` pipeline event AND pre-stamp the
        # payload.failure_cause so the downstream dead-letter path
        # classifies this deterministically instead of letting the
        # subprocess fail at a downstream step with a confusing
        # "pydantic_validation" or "unknown" cause.
        absent_remote_objects: list[str] = []
        failed_downloads: list[str] = []
        getter = getattr(persistence, "get_asset_by_rel_path", None)
        for rel in missing_paths:
            row = None
            if callable(getter):
                try:
                    row = await getter(project_id, rel)
                except Exception:  # noqa: BLE001 - classification only
                    row = None
            storage_path = (
                str(row.get("storage_object_path") or "").strip()
                if isinstance(row, dict)
                else ""
            )
            if storage_path:
                failed_downloads.append(rel)
            else:
                absent_remote_objects.append(rel)
        try:
            await persistence.append_pipeline_event(
                project_id=project_id,
                event="worker_hydrate_incomplete",
                level="error",
                job_key=job_key,
                message=(
                    "Hydrate incomplete before subprocess launch: "
                    + ", ".join(missing_paths)
                ),
                details={
                    "missing_paths": missing_paths,
                    "absent_remote_objects": absent_remote_objects,
                    "failed_downloads": failed_downloads,
                    "target_phase": target_phase,
                    "worker_name": WORKER_NAME,
                    "project_dir": str(project_dir),
                },
            )
        except Exception as exc:  # pragma: no cover - observability only
            log_exception(
                LOGGER,
                "worker_hydrate_incomplete_event_failed",
                exc,
                project_id=project_id,
                job_key=job_key,
            )
        raise RuntimeError(
            "worker_hydrate_incomplete: hydrated project tree is missing "
            + ", ".join(missing_paths)
            + ". Ensure the web runtime syncs the project tree before queueing the job."
        )
    log_event(LOGGER, logging.INFO, "worker_project_hydrated", project_id=project_id, job_key=job_key, project_dir=str(project_dir))
    payload = dict(job.get("payload") if isinstance(job.get("payload"), dict) else {})
    try:
        current_for_payload = await _current_job_row(persistence, project_id, job_key)
        current_payload = (
            current_for_payload.get("payload")
            if isinstance(current_for_payload, dict)
            and isinstance(current_for_payload.get("payload"), dict)
            else None
        )
        if isinstance(current_payload, dict):
            payload.update(current_payload)
    except Exception as exc:  # noqa: BLE001 - payload refresh is a dispatch hint, not a hard gate
        log_exception(
            LOGGER,
            "worker_payload_refresh_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            job_key=job_key,
        )
    # Capture the credit hold NOW, while `payload` still refers to the queue
    # row. Further down this function `payload` is reassigned to
    # progress_state.snapshot_payload(...) -- a progress snapshot that carries
    # no economy_hold_id -- so the terminal-status handlers were reading the
    # wrong dict, found nothing, and skipped settlement entirely. Live effect:
    # holds placed, jobs succeeded, and every hold stayed 'held' forever with
    # the user's credits neither charged nor returned.
    economy_hold_id = str(payload.get("economy_hold_id") or "").strip()
    from core.replicate_retry_window import (
        extract_replicate_retry_stamps,
        maybe_increment_replicate_retry_on_claim,
    )

    maybe_increment_replicate_retry_on_claim(payload)
    retry_window_carry = extract_replicate_retry_stamps(payload)
    expected_authoring_revision = _job_expected_authoring_revision(job)
    story_atom_active = False
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        story_atom_active = bool(open_story_atom_graph(project_dir).ready)
    except Exception:  # noqa: BLE001 - legacy projects remain unfenced
        story_atom_active = False
    will_author_story_atom = False
    if story_atom_active:
        from pipeline.ensemble.worker_bridge import (
            DIRECT_PHASE_BY_OPERATION,
            normalize_pipeline_operation,
        )

        operation_name = normalize_pipeline_operation(job_key)
        media_only_claim = bool(
            payload.get("mediaOnly")
            or payload.get("media_only")
            or payload.get("skipAuthoringOnce")
            or payload.get("skip_authoring_once")
        )
        retry_targets = payload.get("retryTargets")
        if not isinstance(retry_targets, list):
            retry_targets = payload.get("retry_targets")
        targeted_retry = bool(
            isinstance(retry_targets, list)
            and any(str(item or "").strip() for item in retry_targets)
        )
        will_author_story_atom = (
            bool(operation_name)
            and DIRECT_PHASE_BY_OPERATION.get(operation_name) is not None
            and not media_only_claim
            and not targeted_retry
        )
    if story_atom_active and not will_author_story_atom:
        current_authoring_revision_value = ""
        revision_error = ""
        try:
            from pipeline.storyatom.adapter import current_authoring_revision

            current_authoring_revision_value = str(
                current_authoring_revision(
                    project_dir,
                    expected_authoring_revision=expected_authoring_revision,
                ) or ""
            ).strip()
        except Exception as exc:  # noqa: BLE001 - revision authority is fail-closed
            revision_error = str(exc).strip() or type(exc).__name__
        if (
            not expected_authoring_revision
            or not current_authoring_revision_value
            or current_authoring_revision_value != expected_authoring_revision
        ):
            revision_state = (
                "missing"
                if not expected_authoring_revision
                else "unavailable"
                if not current_authoring_revision_value
                else "stale"
            )
            revision_payload = dict(payload)
            revision_payload.update(
                {
                    "failure_cause": "authoring_revision_mismatch",
                    "expected_authoring_revision": expected_authoring_revision or None,
                    "expectedAuthoringRevision": expected_authoring_revision or None,
                    "current_authoring_revision": current_authoring_revision_value or None,
                    "currentAuthoringRevision": current_authoring_revision_value or None,
                    "revisionState": revision_state,
                    "replanRequired": True,
                    "resolutionAction": "retry_current_revision",
                    "revision_error": revision_error or None,
                }
            )
            await _transition_claimed_job(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                status="error",
                progress=100,
                message=(
                    "Authored Story Atom revision changed before execution; "
                    "replan and retry against the current revision."
                ),
                active_phase=target_phase,
                target_phase=target_phase,
                payload=revision_payload,
                owner_user_id=str(job.get("owner_user_id") or "").strip() or None,
                owner_email=str(job.get("owner_email") or "").strip() or None,
            )
            if usage_handle is not None and tracker is not None:
                with suppress(Exception):
                    await tracker.complete_job(
                        usage_handle,
                        status="failed",
                        metadata={
                            "reason": "authoring_revision_mismatch",
                            "expected_authoring_revision": expected_authoring_revision or None,
                            "current_authoring_revision": current_authoring_revision_value or None,
                            "revision_state": revision_state,
                        },
                    )
            if economy_hold_id:
                try:
                    from core.economy_settlement import release_hold as _economy_release_hold

                    await _economy_release_hold(
                        economy_hold_id,
                        f"{project_id}:{job_key}",
                        expected_authoring_revision=expected_authoring_revision or None,
                    )
                except Exception as exc:  # noqa: BLE001 - terminal row is authoritative
                    LOGGER.warning(
                        "economy_revision_mismatch_release_failed hold=%s project=%s job=%s err=%s",
                        economy_hold_id,
                        project_id,
                        job_key,
                        exc,
                        exc_info=True,
                    )
            return

    if job_key in _MEDIA_STYLE_MUTATION_JOBS:
        # The style target is a project mutation, not subprocess input. Honor a
        # Stop that landed after claim before touching either local authority.
        mutation_row = await _current_job_row(persistence, project_id, job_key)
        if mutation_row and job_has_user_stop(mutation_row):
            if _job_ownership_lost(mutation_row, job):
                raise ProjectFenceOwnershipLost(
                    f"project fence lost before media-style cancel for "
                    f"{project_id}/{job_key}"
                )
            cancel_payload = dict(payload)
            cancel_payload.update(
                {
                    "cancelRequested": True,
                    "cancel_requested": True,
                    "media_style_mutation_state": "cancelled",
                    "mediaStyleMutationState": "cancelled",
                    "media_style_mutation_committed": False,
                    "mediaStyleMutationCommitted": False,
                    "provider_work_started": False,
                    "providerWorkStarted": False,
                }
            )
            await _transition_claimed_job(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                status="error",
                progress=100,
                message="Media style change stopped before mutation",
                active_phase=target_phase,
                target_phase=target_phase,
                cancel_requested=True,
                payload=cancel_payload,
            )
            if usage_handle is not None and tracker is not None:
                with suppress(Exception):
                    await tracker.complete_job(
                        usage_handle,
                        status="canceled",
                        metadata={
                            "reason": "cancel_requested_before_media_style_mutation"
                        },
                    )
            await _settle_cancelled_job_hold(
                economy_hold_id,
                project_id,
                job_key,
                usage_handle,
                expected_authoring_revision,
            )
            return

        try:
            payload = await _commit_claimed_media_style_mutation(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                target_phase=target_phase,
                project_dir=project_dir,
                payload=payload,
            )
        except ProjectFenceOwnershipLost:
            # A stale owner cannot publish a typed row after its token/version
            # has expired. It still aborts before provider work; the reclaiming
            # worker reconstructs from the durable target and pending evidence.
            raise
        except ClaimedMediaStyleMutationError as exc:
            try:
                payload = await _rollback_claimed_media_style_mutation(
                    persistence,
                    job,
                    project_id=project_id,
                    job_key=job_key,
                    target_phase=target_phase,
                    project_dir=project_dir,
                    payload=payload,
                    failed_step=exc.step,
                )
            except ProjectFenceOwnershipLost:
                # The reclaiming token owns recovery now. Never let this stale
                # attempt publish a terminal row or release the shared hold.
                raise
            except ClaimedMediaStyleMutationError as rollback_exc:
                recovery_payload = dict(payload)
                recovery_payload.update(
                    {
                        "failure_cause": "media_style_mutation_recovery_required",
                        "reason_code": "media_style_mutation_recovery_required",
                        "media_style_mutation_state": "recovery_required",
                        "mediaStyleMutationState": "recovery_required",
                        "media_style_mutation_failed_step": exc.step,
                        "mediaStyleMutationFailedStep": exc.step,
                        "media_style_mutation_recovery_failed_step": rollback_exc.step,
                        "mediaStyleMutationRecoveryFailedStep": rollback_exc.step,
                        "provider_work_started": False,
                        "providerWorkStarted": False,
                        "wait_reason": "media_style_mutation_recovery",
                    }
                )
                await _transition_claimed_job(
                    persistence,
                    job,
                    project_id=project_id,
                    job_key=job_key,
                    status="queued",
                    progress=0,
                    message="Recovering interrupted media-style mutation",
                    active_phase=target_phase,
                    target_phase=target_phase,
                    payload=recovery_payload,
                    next_eligible_at=(
                        datetime.now(timezone.utc) + timedelta(seconds=5)
                    ).isoformat(),
                )
                if usage_handle is not None and tracker is not None:
                    with suppress(Exception):
                        await tracker.complete_job(
                            usage_handle,
                            status="failed",
                            metadata={
                                "reason": "media_style_mutation_recovery_required",
                                "failed_step": exc.step,
                                "recovery_failed_step": rollback_exc.step,
                                "provider_work_started": False,
                            },
                        )
                return
            await _fail_claimed_media_style_mutation(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                target_phase=target_phase,
                payload=payload,
                error=exc,
                tracker=tracker,
                usage_handle=usage_handle,
                economy_hold_id=economy_hold_id,
                expected_authoring_revision=expected_authoring_revision,
            )
            return

        # Keep committed evidence in-memory as well as in the conditional DB
        # stamp. Later progress/failure writers use ``job.payload`` as their
        # preservation source, including rolling-deploy requeue paths.
        job = dict(job)
        job["payload"] = dict(payload)

        if job_key == "media_style_change":
            # Free/restore changes have no bridge plan and must not manufacture
            # a no-op subprocess merely to reach the normal completion path.
            final_payload = dict(payload)
            final_payload.update(
                {
                    "provider_work_started": False,
                    "providerWorkStarted": False,
                    "circuit_breaker": {
                        "same_count": 0,
                        "signature": "",
                        "last_succeeded_at": _utc_iso(),
                    },
                }
            )
            await _publish_completed_job_while_owned(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                target_phase=target_phase,
                project_dir=project_dir,
                payload=final_payload,
            )
            if usage_handle is not None and tracker is not None:
                with suppress(Exception):
                    await tracker.complete_job(
                        usage_handle,
                        status="succeeded",
                        metadata={
                            "reason": "media_style_mutation_complete",
                            "target_media_style": _target_media_style(payload),
                            "provider_work_started": False,
                        },
                    )
            if economy_hold_id:
                # Defensive compatibility for a row dispatched by a mixed
                # deploy. Current planners never reserve a hold for this job.
                try:
                    from core.economy_settlement import release_hold as _economy_release_hold

                    await _economy_release_hold(
                        economy_hold_id,
                        f"{project_id}:{job_key}",
                        expected_authoring_revision=(
                            expected_authoring_revision or None
                        ),
                    )
                except Exception as exc:  # noqa: BLE001 - refund path warning
                    LOGGER.warning(
                        "economy_media_style_change_release_failed "
                        "hold=%s project=%s err=%s",
                        economy_hold_id,
                        project_id,
                        exc,
                        exc_info=True,
                    )
            await _append_worker_lifecycle_event(
                persistence,
                project_id=project_id,
                job_key=job_key,
                target_phase=target_phase,
                event="worker_job_completed",
                stage="media_style_mutation",
                message="Worker committed media style without provider work.",
                job=job,
                details={
                    "target_media_style": _target_media_style(payload),
                    "mutation_mode": payload.get("media_style_mutation_mode"),
                    "production_revision": payload.get(
                        "media_style_mutation_production_revision"
                    ),
                    "provider_work_started": False,
                },
            )
            return
    env = dict(os.environ)
    # A deployment environment cannot opt every project into a paid director.
    # Only the durable queued run binding, validated below, may cross the fork.
    env.pop("MORPHEUSWIRE_MS_DIRECTOR_CONTEXT", None)
    # All readers are on canonical names after C.1 step 3; the env_compat
    # layer was retired in step 5.
    env["MORPHEUSWIRE_APP_ROOT"] = str(APP_DIR)
    env["MORPHEUSWIRE_PROJECTS_ROOT"] = str(hydrate_root if registered_checkpoint else PROJECTS_DIR)
    # Product visual standards for location grids + frame cam previs (Phase 4/5).
    # setdefault so operator/Railway overrides still win when explicitly set.
    env.setdefault("MORPHEUSWIRE_LOCATION_GRID_MODE", "shot_spectrum_3x3")
    # Northstar: spatial is optional / default OFF. Location grids use base +
    # dual exterior/interior sheets without Media3D previs unless the operator
    # opts in (PREFERRED_SPATIAL=1 + LOCATION_PREVIS=solid_lit).
    env.setdefault("MORPHEUSWIRE_LOCATION_PREVIS", "off")
    env.setdefault("MORPHEUSWIRE_LOCATION_PROMPT_DENSITY", "skeleton_first")
    env.setdefault("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "full")
    env.setdefault("MORPHEUSWIRE_PREFERRED_SPATIAL", "0")
    env.setdefault("MORPHEUSWIRE_NATIVE3D_REQUIRED", "0")
    env.setdefault("MORPHEUSWIRE_STAGE_CONTRACTS_REQUIRED", "1")
    env.setdefault("MORPHEUSWIRE_WORKFLOW_LEDGER", "shadow")
    env.setdefault("MORPHEUSWIRE_GRAPH_SCHEMA", "5")
    # Frame spatial refs only required when preferred spatial is on.
    env.setdefault("MORPHEUSWIRE_FRAME_SPATIAL_REFERENCE", "0")
    env.setdefault("MORPHEUSWIRE_REQUIRE_FRAME_SPATIAL_REFERENCE", "0")
    env.setdefault("MORPHEUSWIRE_PRIOR_FRAME_REF", "0")
    env.setdefault("MORPHEUSWIRE_SPATIAL_BACKEND", "native3d")
    # Windows-only: pin the subprocess's stdin/stdout/stderr to utf-8 so
    # `print()` of pipeline log headers ("PHASE 2 -- Parser → Frame
    # Enricher → Grok → Validator") doesn't crash with `UnicodeEncodeError`
    # on cp1252. Linux/Railway default to utf-8 so this is a no-op there.
    # Defense in depth — start-local.sh also exports these, but baking
    # them into the subprocess env means a fresh `python pipeline/orchestrator.py`
    # spawn from any worker (queued or local-dev) is utf-8-safe by default.
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    # Forward attribution into the subprocess so xAI / Replicate calls
    # fired from pipeline/orchestrator.py (and its spawned skills) end up with
    # project / user / team stamped on every morpheuswire_token_usage row.
    # ContextVars don't cross process boundaries, so we rely on env vars
    # here; _track_xai_usage falls back to these when the ContextVar is
    # empty (which is the case in ThreadPoolExecutor workers that the
    # Phase-3 / Phase-4 fan-outs use).
    # Attribution env crossing the subprocess boundary. All spawned
    # pipeline subprocesses read the canonical names directly after
    # C.1 step 3; no dual-write needed.
    env["MORPHEUSWIRE_CURRENT_PROJECT_ID"] = project_id
    env["MORPHEUSWIRE_CURRENT_RUN_ID"] = job_key
    env["MORPHEUSWIRE_CURRENT_PHASE"] = f"phase_{target_phase}"
    fence_token, fence_version = _job_fence_binding(job)
    if registered_checkpoint:
        admitted_input = (str(storyatom_launch_intent.get("input_revision") or "")
                          if storyatom_launch_intent is not None
                          else expected_authoring_revision)
        if not admitted_input or not fence_token or fence_version is None or not owner_user_id:
            raise RuntimeError("registered_internal_claim_incomplete: provider callback is closed")
        env.update({
            "MORPHEUSWIRE_REGISTERED_JOB_ID": str(job["id"]),
            "MORPHEUSWIRE_REGISTERED_PROJECT_ID": project_id,
            "MORPHEUSWIRE_REGISTERED_OWNER_ID": str(owner_user_id),
            "MORPHEUSWIRE_REGISTERED_FENCE_TOKEN": fence_token,
            "MORPHEUSWIRE_REGISTERED_FENCE_VERSION": str(fence_version),
            "MORPHEUSWIRE_REGISTERED_INPUT_REVISION": admitted_input,
        })
    else:
        for name in ("MORPHEUSWIRE_REGISTERED_JOB_ID", "MORPHEUSWIRE_REGISTERED_PROJECT_ID",
                     "MORPHEUSWIRE_REGISTERED_OWNER_ID", "MORPHEUSWIRE_REGISTERED_FENCE_TOKEN",
                     "MORPHEUSWIRE_REGISTERED_FENCE_VERSION", "MORPHEUSWIRE_REGISTERED_INPUT_REVISION"):
            env.pop(name, None)
    if fence_token:
        env["MORPHEUSWIRE_PROJECT_FENCE_TOKEN"] = fence_token
    if fence_version is not None:
        env["MORPHEUSWIRE_PROJECT_FENCE_VERSION"] = str(fence_version)
    if expected_authoring_revision:
        env["MORPHEUSWIRE_EXPECTED_AUTHORING_REVISION"] = expected_authoring_revision
    if payload.get("recoverInterruptedMediaReservations") or payload.get(
        "recover_interrupted_media_reservations"
    ):
        env["MORPHEUSWIRE_RECOVER_INTERRUPTED_MEDIA_RESERVATIONS"] = "1"
    if target_phase == 2:
        env["MORPHEUSWIRE_RUN_ID"] = _workflow_run_uuid(job, project_id, job_key)
    if usage_handle is not None:
        # Internal-API clients forward this to the sidecar as the
        # X-MorpheusWire-Usage-Job-Id header so media cost rows carry
        # usage_job_id and the admin-console per-job cost overlay can
        # attach media spend to this pipeline_run. The id itself must
        # travel: usage_jobs.run_id holds the job_key, not a join key.
        env["MORPHEUSWIRE_CURRENT_USAGE_JOB_ID"] = usage_handle.id
    if isinstance(payload.get("ms_director"), dict) and not economy_hold_id:
        env["MORPHEUSWIRE_DIRECTOR_POSTPAID"] = "1"
    if isinstance(payload.get("ms_director"), dict):
        from pipeline.production.runs import load_claimed_run
        from core.economy_settlement import economy_enabled, get_economy_persistence
        if not economy_enabled() or get_economy_persistence() is None:
            raise RuntimeError("Director execution requires active wallet reconciliation")
        if tracker is not None:
            await tracker.drain_pending()
        binding = {
            **payload["ms_director"], "authoring_revision": expected_authoring_revision,
            "job_id": str(job.get("id") or ""), "fence_token": fence_token,
            "fence_version": fence_version,
            "usage_job_id": str(usage_handle.id) if usage_handle is not None else "",
            "only": payload.get("retryTargets", payload.get("retry_targets")),
            "force": bool(payload.get("forcePhase6Regeneration") or payload.get("force_phase6_regeneration")),
        }
        # Missing usage attribution, a stale owner/context, or an expired
        # fence fails before process/provider dispatch. Root runtime reloads it
        # again before use; no resumable state is carried only in this value.
        validated = await load_claimed_run(persistence, project_id=project_id, user_id=owner_user_id, binding=binding)
        binding.update(context_reference=validated["context_reference"], context_version=validated["context_version"],
            only=validated.get("only"))
        if binding.get("only"):
            payload["retryTargets"] = list(binding["only"])
            payload.pop("retry_targets", None)
        else:
            payload.pop("retryTargets", None)
            payload.pop("retry_targets", None)
        payload["ms_director"] = {**payload["ms_director"], "context_reference": binding["context_reference"],
            "context_version": binding["context_version"]}
        env["MORPHEUSWIRE_MS_DIRECTOR_CONTEXT"] = json.dumps(binding, sort_keys=True)
        payload["ms_director_usage_job_id"] = binding["usage_job_id"]
        job["payload"] = {**(job.get("payload") or {}), "ms_director_usage_job_id": binding["usage_job_id"]}
    # Only the worker's database-validated consent decision crosses the process
    # boundary. Clear the legacy flag so a Railway/operator environment cannot
    # accidentally authorize raw content capture.
    env["MORPHEUSWIRE_FULL_PIPELINE_OBSERVABILITY"] = "0"
    decision = improvement_capture_decision or {}
    env["MORPHEUSWIRE_IMPROVEMENT_CAPTURE"] = "1" if full_observability_enabled else "0"
    if full_observability_enabled:
        env["MORPHEUSWIRE_IMPROVEMENT_CONSENT_EVENT_ID"] = str(
            decision.get("consent_event_id") or ""
        )
        env["MORPHEUSWIRE_IMPROVEMENT_POLICY_VERSION"] = str(
            decision.get("policy_version") or IMPROVEMENT_POLICY_VERSION
        )
    else:
        env.pop("MORPHEUSWIRE_IMPROVEMENT_CONSENT_EVENT_ID", None)
        env.pop("MORPHEUSWIRE_IMPROVEMENT_POLICY_VERSION", None)
    if target_phase == 6 and (
        payload.get("forcePhase6Regeneration")
        or payload.get("force_phase6_regeneration")
    ):
        env["MORPHEUSWIRE_FORCE_PHASE6_REGEN"] = "1"
    # Pillar 1.3 — propagate the correlation_id into the pipeline subprocess
    # environment so pipeline/orchestrator.py's stdout carries the same [cid=...]
    # prefix (via `install_correlation_log_filter` reading this env var on
    # startup). ContextVars do not cross process boundaries; this env var
    # is how the trace survives the fork.
    worker_cid = current_correlation_id()
    if worker_cid:
        env["MORPHEUSWIRE_CORRELATION_ID"] = worker_cid
    # Pillar 3.1 — also forward the W3C traceparent so the subprocess can
    # rejoin the OTel trace tree (pipeline/orchestrator.py honours OTEL_TRACE_PARENT
    # when configure_otel runs there). Best-effort import: when OTel is
    # not installed get_traceparent() returns "" and we skip the env var.
    try:
        from observability.otel_setup import get_traceparent as _get_traceparent
        worker_traceparent = _get_traceparent() or ""
    except Exception:  # noqa: bare-except-ok
        worker_traceparent = ""
    if worker_traceparent:
        env["OTEL_TRACE_PARENT"] = worker_traceparent
    if owner_user_id:
        env["MORPHEUSWIRE_CURRENT_USER_ID"] = owner_user_id
        # OWNER_USER_ID is a hint — only fill when absent/blank. An empty
        # string already in the env (historic gateway path-derivation miss)
        # must NOT block the job's real owner from being stamped.
        from core.project_paths import stamp_owner_user_id

        stamp_owner_user_id(env, owner_user_id)
    if resolved_team_id:
        env["MORPHEUSWIRE_CURRENT_TEAM_ID"] = resolved_team_id
    # The project-scaffolding template lives inside the image at
    # /app/projects/_template, but PROJECTS_ROOT points at the mounted
    # /data/projects volume which does NOT contain it. Code paths that look
    # for `<PROJECTS_ROOT>/_template` (pipeline/orchestrator's project report, the
    # create_project script, etc.) crash with "template missing" unless we
    # point them at the image copy explicitly.
    template_root = project_template_root(APP_DIR)
    if template_root.exists():
        if "MORPHEUSWIRE_TEMPLATE_ROOT" not in env:
            env["MORPHEUSWIRE_TEMPLATE_ROOT"] = str(template_root)
    # The pipeline subprocess (pipeline/orchestrator.py) and the skills it spawns
    # (pipeline/agent/skills/graph_generate_assets, sw_generate_frame, sw_generate_video, ...)
    # POST to SW_SERVER_URL/internal/generate-*. In the worker container that
    # URL must point at the server.py sidecar that bin/start-service.sh launched
    # on SW_PORT, otherwise every Replicate call fails with connection refused
    # and the job ends with "asset_generation_failed" for every entity.
    sidecar_port = str(os.environ.get("SW_PORT") or "8000").strip() or "8000"
    env.setdefault("SW_PORT", sidecar_port)
    env.setdefault("SW_SERVER_URL", f"http://127.0.0.1:{sidecar_port}")
    # Let the pipeline know the owner so media_mirror keys match the bucket RLS.
    try:
        from core.project_paths import owner_user_id_from_project_layout, stamp_owner_user_id

        layout_owner = (str(owner_user_id or "") if registered_checkpoint else
                        owner_user_id_from_project_layout(project_dir, PROJECTS_DIR))
        stamp_owner_user_id(env, layout_owner)
    except Exception as _exc:
        LOGGER.debug("Owner detection failed for %s: %s", project_dir.name, _exc, exc_info=True)
    if registered_checkpoint:
        env["PROJECT_DIR"] = str(project_dir)
    else:
        env.setdefault("PROJECT_DIR", str(project_dir))

    sidecar_url = env["SW_SERVER_URL"]
    # Surface preflight wait to the studio while the slot is "taken" but
    # work has not started — otherwise UI shows progress=7 with a stale
    # "Queued: …" message and looks like a free-slot hang.
    persistence_client = get_persistence_client()
    preflight_payload = dict(job.get("payload") or {})
    preflight_payload["wait_reason"] = "production_claim_validation" if ms_claim else "sidecar_preflight"
    still_owned = await _heartbeat_claimed_job(
        persistence,
        job,
        project_id=project_id,
        job_key=job_key,
        progress=int(job.get("progress") or 0),
        message="Production claim validated; preparing execution." if ms_claim else "Waiting for local sidecar preflight (not a free-slot delay)…",
        active_phase=target_phase,
        target_phase=target_phase,
        payload=preflight_payload,
    )
    if not still_owned:
        raise ProjectFenceOwnershipLost(
            f"project fence lost before sidecar preflight for {project_id}/{job_key}"
        )
    preflight = SidecarPreflightResult(ready=True, wait_ms=0, attempts=0) if ms_claim else await _wait_for_internal_sidecar(
        sidecar_url,
        project_id=project_id,
        job_key=job_key,
    )
    if persistence_client is not None:
        with suppress(Exception):
            await persistence_client.append_pipeline_event(
                project_id=project_id,
                event="worker_sidecar_preflight_wait",
                level=(
                    "info"
                    if preflight.ready and preflight.wait_ms < 5000
                    else "warning"
                ),
                job_key=job_key,
                message=(
                    f"Sidecar preflight {'ok' if preflight.ready else 'failed'} "
                    f"in {preflight.wait_ms:.0f}ms "
                    f"(attempts={preflight.attempts}, http={preflight.http_status})."
                ),
                details={
                    "wait_reason": "sidecar_preflight",
                    "preflight_wait_ms": preflight.wait_ms,
                    "attempts": preflight.attempts,
                    "http_status": preflight.http_status,
                    "ready": preflight.ready,
                    "degraded": preflight.degraded,
                    "last_error": preflight.last_error,
                    "sidecar_url": sidecar_url,
                },
            )
            # Keep structured stdout aligned with the pipeline_events row.
    if not preflight.ready:
        # Sidecar didn't respond within the preflight window. Treat as
        # an INTERRUPT (transient unavailability), not a hard error:
        # mark the row back to status=queued so the next worker tick
        # claims it after the sidecar recovers, instead of consuming
        # an attempt_count slot that drives the row toward dead-letter.
        # The earlier behaviour was status=error on the very first
        # preflight failure — every Railway sidecar restart, every
        # /health blip from a saturated event loop, took ANY in-flight
        # job straight to error. Live evidence: ten_frame_audit's
        # skeleton_generation hit this on round 1 even though the main
        # sidecar was alive on port 8000 the entire time (httpx 2.0s
        # timeout false-failed against a busy event loop).
        log_event(
            LOGGER,
            logging.WARNING,
            "worker_sidecar_preflight_interrupt",
            project_id=project_id,
            job_key=job_key,
            sidecar_url=sidecar_url,
            preflight_wait_ms=preflight.wait_ms,
            attempts=preflight.attempts,
        )
        interrupt_payload: dict[str, Any] = dict(job.get("payload") or {})
        interrupt_payload["interrupted_at"] = _utc_iso()
        interrupt_payload["interrupted_by"] = WORKER_NAME
        interrupt_payload["interrupt_reason"] = "sidecar_preflight_unreachable"
        interrupt_payload["interrupt_sidecar_url"] = sidecar_url
        interrupt_payload["preflight_wait_ms"] = preflight.wait_ms
        interrupt_payload["wait_reason"] = "sidecar_preflight"
        await _transition_claimed_job(
            persistence,
            job,
            project_id=project_id,
            job_key=job_key,
            status="queued",
            progress=0,
            message=(
                f"Sidecar preflight unreachable after {preflight.wait_ms:.0f}ms "
                f"({preflight.attempts} attempts) — requeued ~30s. "
                "Not a free-slot delay."
            ),
            active_phase=target_phase,
            target_phase=target_phase,
            cancel_requested=False,
            payload=interrupt_payload,
            next_eligible_at=(
                datetime.now(timezone.utc) + timedelta(seconds=30)
            ).isoformat(),
        )
        if usage_handle is not None and tracker is not None:
            with suppress(Exception):
                await tracker.complete_job(
                    usage_handle,
                    status="interrupted",
                    metadata={"reason": "sidecar_preflight_unreachable"},
                )
        return

    queued_retry_targets = (
        payload.get("retryTargets")
        if isinstance(payload.get("retryTargets"), list)
        else payload.get("retry_targets")
        if isinstance(payload.get("retry_targets"), list)
        else None
    )
    effective_retry_targets = queued_retry_targets
    if job_key == "reference_build" and queued_retry_targets:
        reconciled_targets = _current_reference_retry_targets(project_dir)
        if reconciled_targets:
            effective_retry_targets = _reference_retry_impact_closure(
                project_dir, reconciled_targets
            )
            if list(dict.fromkeys(map(str, queued_retry_targets))) != reconciled_targets:
                log_event(
                    LOGGER,
                    logging.INFO,
                    "worker_reference_retry_retargeted",
                    project_id=project_id,
                    queued_count=len(queued_retry_targets),
                    reconciled_count=len(reconciled_targets),
                    retry_targets=reconciled_targets,
                )
            if effective_retry_targets != reconciled_targets:
                log_event(
                    LOGGER,
                    logging.INFO,
                    "worker_reference_retry_impact_expanded",
                    project_id=project_id,
                    unresolved_count=len(reconciled_targets),
                    impact_count=len(effective_retry_targets),
                )

    launch_inputs = (
        storyatom_launch_intent.get("launch_inputs")
        if isinstance(storyatom_launch_intent, dict)
        and isinstance(storyatom_launch_intent.get("launch_inputs"), dict)
        else None
    )
    command = [sys.executable, "-m", "pipeline.directing.runtime", "--project-dir", str(project_dir)] if ms_claim else _build_pipeline_command(
        project_id,
        target_phase,
        project_dir=project_dir,
        skeleton_only=(
            bool(launch_inputs["skeletonOnly"])
            if launch_inputs is not None
            else bool(payload.get("skeletonOnly") or payload.get("skeleton_only"))
        ),
        operation=(str(launch_inputs["operation"]) if launch_inputs is not None else job_key),
        only=effective_retry_targets,
        expected_authoring_revision=expected_authoring_revision,
        media_only=bool(
            payload.get("mediaOnly")
            or payload.get("media_only")
            or payload.get("skipAuthoringOnce")
            or payload.get("skip_authoring_once")
        ),
    )
    # Pre-spawn cancel check. The mid-execution loop below polls
    # `cancel_requested` every iteration, but a cancel that lands between
    # `claim_pipeline_job` (outside this function) and the
    # `create_subprocess_exec` below would otherwise spawn a subprocess
    # that runs for several seconds before the loop's first poll catches
    # it. The user-visible symptom is "I revoked the approval but the
    # worker still ran" — visible on the activity feed because the
    # `worker_pipeline_spawn` event lands AFTER the cancel write. One
    # extra DB round-trip per spawn closes that window. The same
    # cancel-acknowledgement bookkeeping that the mid-execution branch
    # uses (status=error + cancel_requested=True + partial sync) is
    # repeated here so the surface is uniform regardless of which side
    # of the spawn the cancel lands on.
    pre_spawn_state = await _current_job_row(persistence, project_id, job_key)
    if pre_spawn_state and job_has_user_stop(pre_spawn_state):
        if _job_ownership_lost(pre_spawn_state, job):
            raise ProjectFenceOwnershipLost(
                f"project fence lost before cancel sync for {project_id}/{job_key}"
            )
        if isinstance(payload.get("ms_director"), dict):
            from workers.director_result import stop_unsubmitted_director, reconcile_director_usage, finish_director_usage, terminal_claim
            await stop_unsubmitted_director(persistence, binding=payload["ms_director"], user_id=owner_user_id, job=job)
            usage_ids = await reconcile_director_usage(persistence, binding=payload["ms_director"], user_id=owner_user_id,
                project_id=project_id, job_key=job_key, current_usage_id=str(usage_handle.id) if usage_handle else None)
            await _transition_claimed_job(persistence, job, project_id=project_id, job_key=job_key,
                status="error", progress=0, message="Stopped before director subprocess spawn",
                active_phase=target_phase, target_phase=target_phase, cancel_requested=True,
                payload={**payload, "cancel_requested": True, "ms_director_terminal_claim": terminal_claim(job)})
            await finish_director_usage(persistence, binding=payload["ms_director"], user_id=owner_user_id,
                job=job, usage_ids=usage_ids, status="canceled")
            return
        async def _pre_spawn_cancel_heartbeat(snapshot: dict[str, int]) -> None:
            still_owned = await _heartbeat_claimed_job(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                progress=0,
                message=(
                    "Uploading partial output before cancel "
                    f"({snapshot.get('synced', 0)}/{snapshot.get('total', 0)} files)"
                ),
                active_phase=target_phase,
                target_phase=target_phase,
            )
            if not still_owned:
                raise ProjectFenceOwnershipLost(
                    f"project fence lost during cancel sync for {project_id}/{job_key}"
                )
        try:
            if not registered_checkpoint:
                await persistence.sync_project_tree(
                    project_dir,
                    heartbeat=_pre_spawn_cancel_heartbeat,
                )
        except ProjectFenceOwnershipLost:
            raise
        except Exception as sync_exc:
            log_exception(
                LOGGER,
                "worker_partial_sync_failed",
                sync_exc,
                project_id=project_id,
                job_key=job_key,
                phase="pre_spawn_cancel",
            )
        cancel_payload = JobProgressState(target_phase=target_phase).snapshot_payload(
            target_phase=target_phase, cancel_requested=True
        )
        await _transition_claimed_job(
            persistence,
            job,
            project_id=project_id,
            job_key=job_key,
            status="error",
            progress=0,
            message="Cancelled before subprocess spawn",
            active_phase=target_phase,
            target_phase=target_phase,
            cancel_requested=True,
            payload=cancel_payload,
        )
        if usage_handle is not None and tracker is not None:
            try:
                await tracker.complete_job(
                    usage_handle,
                    status="canceled",
                    metadata={"reason": "cancel_requested_pre_spawn"},
                )
            except Exception as _exc:
                LOGGER.debug("Usage tracker complete_job (cancel pre-spawn) failed: %s", _exc, exc_info=True)
        await _settle_cancelled_job_hold(
            economy_hold_id,
            project_id,
            job_key,
            usage_handle,
            expected_authoring_revision,
        )
        log_event(
            LOGGER,
            logging.WARNING,
            "worker_job_cancelled_pre_spawn",
            project_id=project_id,
            job_key=job_key,
        )
        return
    if isinstance(storyatom_launch_intent, dict):
        authorize_invocation = getattr(
            persistence, "authorize_storyatom_launch_invocation", None
        )
        if not callable(authorize_invocation):
            raise RuntimeError("storyatom_launch_authorization_unavailable: cannot fence invocation")
        try:
            authorized = await authorize_invocation(
                intent_id=str(storyatom_launch_intent.get("id") or ""),
                project_id=project_id,
                job_id=str(job.get("id") or ""),
                worker_name=str(job.get("worker_name") or job.get("claimed_by") or ""),
                fence_token=str(job.get("project_fence_token") or ""),
                fence_version=int(job.get("project_fence_version") or 0),
            )
        except Exception as exc:
            if "storyatom_launch_stale_inputs" in str(exc):
                raise RuntimeError(
                    "storyatom_launch_stale_inputs: durable launch inputs changed before invocation"
                ) from exc
            raise
        if not isinstance(authorized, dict) or authorized.get("state") != "invocation_authorized":
            raise RuntimeError(
                "storyatom_launch_fence_lost: invocation was refused by the durable fence"
            )
        job["_storyatom_launch_invocation_authorized"] = str(storyatom_launch_intent.get("id") or "")
        job["_storyatom_launch_project_dir"] = str(project_dir)
    log_event(
        LOGGER,
        logging.INFO,
        "worker_pipeline_spawn",
        project_id=project_id,
        job_key=job_key,
        command=command,
        sidecar_url=sidecar_url,
        replicate_configured=bool(str(env.get("REPLICATE_API_TOKEN") or "").strip()),
        xai_configured=bool(str(env.get("XAI_API_KEY") or "").strip()),
    )
    proc = await asyncio.create_subprocess_exec(
        *command,
        cwd=str(APP_DIR),
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        **isolated_process_kwargs(),
    )

    progress_state = JobProgressState(target_phase=target_phase)
    if ms_claim:
        progress_state.carry_payload.update({
            "ms_director": payload["ms_director"],
            "expected_authoring_revision": expected_authoring_revision,
            "economy_hold_id": economy_hold_id,
            "native_dispatch_command_id": payload.get("native_dispatch_command_id"),
            "approval_authority": payload.get("approval_authority"),
        })
        progress_state.carry_payload["ms_director_usage_job_id"] = str(usage_handle.id)
    if retry_window_carry:
        progress_state.carry_payload.update(retry_window_carry)
    # Script/beat authoring (phase 5) may sit on one message for 10–30+ minutes.
    stuck_threshold = (
        STUCK_PROGRESS_REQUEUE_SECONDS_PHASE5
        if int(target_phase or 0) >= 5
        else STUCK_PROGRESS_REQUEUE_SECONDS
    )
    if job_key == "atom_outline":
        from workers.watchdog_policy import outline_watchdog_seconds
        stuck_threshold = outline_watchdog_seconds()
    stuck_watchdog = StuckProgressWatchdog(
        target_phase=target_phase,
        threshold_seconds=stuck_threshold,
        enabled_phases=STUCK_PROGRESS_PHASES,
    )
    # Rolling stderr/stdout tails for the circuit breaker + classifier.
    # The last ~40 lines per stream are plenty to fingerprint a failure
    # shape (stack trace + final error line); bigger windows just pick
    # up noise from earlier stages. stdout is captured because
    # pipeline.runtime.log.fail() prints "FAIL: ..." to stdout before
    # sys.exit(1) — without it, deterministic pipeline aborts surface
    # as failure_cause="unknown" with empty signature.
    stderr_tail: list[str] = []
    stdout_tail: list[str] = []
    # True when the subprocess exited 0 but a success contract (phase-1
    # skeleton or media gate fact) failed. The tails then describe a run that
    # SUCCEEDED at the provider layer; classifying them by provider markers
    # produced "xai_api" for a pure gate-fact failure (live 2026-08-19).
    success_contract_failed = False
    gate_retry_targets: list[str] = []
    outline_output_receipt: dict[str, Any] | None = None
    script_output_receipt: dict[str, Any] | None = None

    stdout_task = asyncio.create_task(
        _stream_subprocess_output(
            proc.stdout,
            level=logging.INFO,
            event="worker_pipeline_stdout",
            project_id=project_id,
            job_key=job_key,
            progress_state=progress_state,
            tail_buffer=stdout_tail,
            # A pretty-printed media report with several native provider
            # errors routinely exceeds the generic 40-line diagnostic tail.
            # Keep enough bounded stdout to retain the complete report.
            tail_limit=256,
            private_director=isinstance(payload.get("ms_director"), dict),
        )
    )
    stderr_task = asyncio.create_task(
        _stream_subprocess_output(
            proc.stderr,
            level=logging.WARNING,
            event="worker_pipeline_stderr",
            project_id=project_id,
            job_key=job_key,
            progress_state=progress_state,
            tail_buffer=stderr_tail,
            private_director=isinstance(payload.get("ms_director"), dict),
        )
    )
    wait_task = asyncio.create_task(proc.wait())

    async def _abort_for_ownership_loss(row: dict | None, *, source: str) -> None:
        """Stop the local subprocess without writing the job row back."""
        await terminate_process_tree(proc, grace_seconds=5)
        row_status = str((row or {}).get("status") or "").strip()
        row_worker = str(
            (row or {}).get("worker_name") or (row or {}).get("claimed_by") or ""
        ).strip()
        log_event(
            LOGGER,
            logging.WARNING,
            "worker_job_interrupted",
            project_id=project_id,
            job_key=job_key,
            target_phase=target_phase,
            reason="ownership_lost",
            source=source,
            row_status=row_status,
            row_worker_name=row_worker,
        )
        if usage_handle is not None and tracker is not None and not ms_claim:
            try:
                await tracker.complete_job(
                    usage_handle,
                    status="canceled",
                    metadata={"reason": "ownership_lost"},
                )
            except Exception as _exc:
                LOGGER.debug(
                    "Usage tracker complete_job (ownership lost) failed: %s", _exc, exc_info=True
                )
        with suppress(Exception):
            await persistence.append_pipeline_event(
                project_id=project_id,
                event="worker_job_ownership_lost",
                level="warning",
                job_key=job_key,
                message="Stopped local pipeline run after losing job ownership mid-run.",
                details={
                    "source": source,
                    "row_status": row_status,
                    "row_worker_name": row_worker,
                    "target_phase": target_phase,
                    "worker_name": WORKER_NAME,
                },
            )

    last_sync_at = time.monotonic()
    next_sync_not_before = 0.0
    sync_failures = 0
    artifact_progress: dict[str, Any] = {}
    next_artifact_probe_at = 0.0
    pause_applied = False

    async def _apply_user_stop(*, source: str, row: dict | None = None) -> None:
        """Kill the pipeline tree and park the row until an explicit resume."""
        nonlocal pause_applied
        if pause_applied:
            return
        pause_applied = True
        await terminate_process_tree(proc, grace_seconds=5)
        if isinstance(payload.get("ms_director"), dict):
            from workers.director_result import stop_unsubmitted_director, reconcile_director_usage, finish_director_usage, terminal_claim
            await stop_unsubmitted_director(persistence, binding=payload["ms_director"], user_id=owner_user_id, job=job)
            usage_ids = await reconcile_director_usage(persistence, binding=payload["ms_director"], user_id=owner_user_id,
                project_id=project_id, job_key=job_key, current_usage_id=str(usage_handle.id) if usage_handle else None)
            await _transition_claimed_job(persistence, job, project_id=project_id, job_key=job_key,
                status="error", progress=100, message="Stopped by user", active_phase=target_phase,
                target_phase=target_phase, cancel_requested=True,
                payload={**progress_state.snapshot_payload(target_phase=target_phase, cancel_requested=True),
                    "ms_director_terminal_claim": terminal_claim(job)})
            await finish_director_usage(persistence, binding=payload["ms_director"], user_id=owner_user_id,
                job=job, usage_ids=usage_ids, status="canceled")
            return
        # Best-effort partial sync on user cancel so the user can see
        # what was done before they hit stop.
        async def _cancel_sync_heartbeat(snapshot: dict[str, int]) -> None:
            still_owned = await _heartbeat_claimed_job(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                progress=100,
                message=(
                    "Uploading partial output after stop "
                    f"({snapshot.get('synced', 0)}/{snapshot.get('total', 0)} files)"
                ),
                active_phase=target_phase,
                target_phase=target_phase,
            )
            if not still_owned:
                raise ProjectFenceOwnershipLost(
                    f"project fence lost during stop sync for {project_id}/{job_key}"
                )
        try:
            if not registered_checkpoint:
                await persistence.sync_project_tree(
                    project_dir,
                    heartbeat=_cancel_sync_heartbeat,
                )
        except ProjectFenceOwnershipLost:
            raise
        except Exception as sync_exc:
            log_exception(
                LOGGER,
                "worker_partial_sync_failed",
                sync_exc,
                project_id=project_id,
                job_key=job_key,
                phase="cancel",
                source=source,
            )
        cancel_payload = progress_state.snapshot_payload(
            target_phase=target_phase, cancel_requested=True
        )
        await _transition_claimed_job(
            persistence,
            job,
            project_id=project_id,
            job_key=job_key,
            status="error",
            progress=100,
            message="Stopped by user",
            active_phase=target_phase,
            target_phase=target_phase,
            cancel_requested=True,
            payload=cancel_payload,
        )
        if usage_handle is not None and tracker is not None:
            try:
                await tracker.complete_job(
                    usage_handle,
                    status="canceled",
                    metadata={"reason": "cancel_requested", "source": source},
                )
            except Exception as _exc:
                LOGGER.debug("Usage tracker complete_job (cancel) failed: %s", _exc, exc_info=True)
        await _settle_cancelled_job_hold(
            economy_hold_id,
            project_id,
            job_key,
            usage_handle,
            expected_authoring_revision,
        )
        log_event(
            LOGGER,
            logging.WARNING,
            "worker_job_cancelled",
            project_id=project_id,
            job_key=job_key,
            source=source,
            row_status=str((row or {}).get("status") or ""),
        )

    async def _cancel_watch() -> None:
        # Independent of the main loop so a multi-minute checkpoint sync
        # cannot keep the subprocess alive after the user hits Stop.
        while proc.returncode is None and not pause_applied:
            try:
                watched = await _current_job_row(persistence, project_id, job_key)
            except Exception:
                watched = None
            if watched and job_has_user_stop(watched):
                await _apply_user_stop(source="cancel_watch", row=watched)
                return
            await asyncio.sleep(1.0)

    cancel_watch_task = asyncio.create_task(_cancel_watch())
    try:
        while not wait_task.done():
            if pause_applied:
                return
            current = await _current_job_row(persistence, project_id, job_key)
            if current and job_has_user_stop(current):
                await _apply_user_stop(source="poll", row=current)
                return
            elif current is None:
                # The DB row was deleted (project deleted or hard-purged).
                # Terminate the subprocess immediately so we don't burn
                # compute against a vanished project.
                await terminate_process_tree(proc, grace_seconds=5)
                log_event(
                    LOGGER,
                    logging.WARNING,
                    "worker_job_row_vanished",
                    project_id=project_id,
                    job_key=job_key,
                    target_phase=target_phase,
                )
                return
            elif _job_ownership_lost(current, job):
                # Another actor owns the row now (re-claim after our
                # heartbeats failed, or a repair pass requeued it). Abort
                # the local subprocess instead of stamping the row back.
                await _abort_for_ownership_loss(current, source="mid_job_poll")
                return

            if isinstance(payload.get("ms_director"), dict):
                active_phase = target_phase
                progress = min(99, int(100 * artifact_progress.get("done", 0) / max(1, artifact_progress.get("expected", 1))))
                message = "Production preparation" if target_phase == 4 else "Accepting frames" if target_phase == 5 else "Accepting clips"
            else:
                active_phase, progress, message = _project_manifest_progress(project_dir, target_phase)
            payload = progress_state.snapshot_payload(target_phase=target_phase)
            probe_now = time.monotonic()
            if probe_now >= next_artifact_probe_at:
                try:
                    if isinstance(payload.get("ms_director"), dict):
                        from workers.director_result import durable_progress
                        artifact_progress = await durable_progress(persistence, project_id=project_id,
                            user_id=owner_user_id, run_id=payload["ms_director"]["run_id"],
                            operation=payload["ms_director"]["operation"])
                    else:
                        artifact_progress = _artifact_progress(project_dir, target_phase)
                except Exception as artifact_exc:  # pragma: no cover - defensive observability path
                    log_exception(
                        LOGGER,
                        "worker_artifact_progress_probe_failed",
                        artifact_exc,
                        level=logging.WARNING,
                        project_id=project_id,
                        job_key=job_key,
                        target_phase=target_phase,
                    )
                    artifact_progress = {}
                next_artifact_probe_at = probe_now + ARTIFACT_PROGRESS_PROBE_INTERVAL_SECONDS
            if artifact_progress:
                payload["artifactProgress"] = artifact_progress
                payload["completedCount"] = max(
                    int(payload.get("completedCount") or 0),
                    int(artifact_progress.get("done") or 0),
                )
            # Promote the most useful runtime context into the visible message
            # so the UI's primary line stays informative without forcing the
            # frontend to dig through the payload. Falls back to the
            # manifest-derived message when nothing fresh has happened yet.
            display_message = message
            if progress_state.current_activity:
                act = progress_state.current_activity
                action = (act.get("action") or "working").replace("_", " ")
                target_label = act.get("id") or act.get("kind") or "asset"
                display_message = f"{message} · {action} {target_label}".strip(" ·")
            elif progress_state.sub_stage and progress_state.sub_stage.get("label"):
                display_message = f"{message} · {progress_state.sub_stage['label']}".strip(" ·")
            if not progress_state.current_activity and not progress_state.sub_stage and artifact_progress and artifact_progress.get("expected"):
                display_message = (
                    f"{message} - artifacts "
                    f"{artifact_progress.get('done', 0)}/{artifact_progress.get('expected', 0)}"
                )
            is_stuck, stuck_idle_seconds, stuck_signature = stuck_watchdog.observe(
                active_phase=active_phase,
                progress=progress,
                message=display_message,
                payload=payload,
            )
            if stuck_signature:
                # Persist the decision inputs, not just the eventual failure.
                # This makes a live row explain why it is still allowed to run
                # (or why it was recovered) without exposing prompts or output.
                payload["semanticWatchdog"] = {
                    "signature": hashlib.sha256(stuck_signature.encode("utf-8")).hexdigest()[:16],
                    "idleSeconds": int(stuck_idle_seconds),
                    "thresholdSeconds": int(stuck_watchdog.threshold_seconds),
                    "targetPhase": int(target_phase),
                }
            if is_stuck:
                log_event(
                    LOGGER,
                    logging.WARNING,
                    "worker_job_stuck_progress_detected",
                    project_id=project_id,
                    job_key=job_key,
                    target_phase=target_phase,
                    active_phase=active_phase,
                    progress=progress,
                    idle_seconds=int(stuck_idle_seconds),
                    threshold_seconds=int(stuck_watchdog.threshold_seconds),
                    message=display_message[:500],
                )
                await terminate_process_tree(proc, grace_seconds=10)
                with suppress(Exception):
                    await asyncio.gather(stdout_task, stderr_task)
                if pause_applied:
                    return
                if isinstance(payload.get("ms_director"), dict) and job_has_user_stop(
                        await _current_job_row(persistence, project_id, job_key)):
                    await _apply_user_stop(source="stuck_watchdog")
                    return
                if await _hold_if_user_stopped(
                    persistence,
                    current,
                    project_id=project_id,
                    job_key=job_key,
                    target_phase=target_phase,
                    active_phase=active_phase,
                    progress=progress,
                    payload=payload,
                    message="Stopped by user",
                    owner_user_id=owner_user_id,
                    owner_email=str(job.get("owner_email") or "").strip() or None,
                ):
                    if usage_handle is not None and tracker is not None:
                        with suppress(Exception):
                            await tracker.complete_job(
                                usage_handle,
                                status="canceled",
                                metadata={"reason": "cancel_requested", "source": "stuck_watchdog"},
                            )
                    await _settle_cancelled_job_hold(
                        economy_hold_id,
                        project_id,
                        job_key,
                        usage_handle,
                        expected_authoring_revision,
                    )
                    return

                prior_payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
                prior_stuck_recoveries = _safe_marker_int(
                    str(prior_payload.get("stuckRecoveryCount") or prior_payload.get("stuck_recovery_count") or "0"),
                    0,
                )
                stuck_recovery_count = prior_stuck_recoveries + 1
                stuck_recovery_exhausted = stuck_recovery_count > STUCK_PROGRESS_RECOVERY_LIMIT
                stuck_status = "error" if stuck_recovery_exhausted else "queued"
                stuck_message = (
                    "Pipeline stopped after "
                    f"{stuck_recovery_count} stalled progress recoveries; "
                    "check provider and worker health before retrying."
                    if stuck_recovery_exhausted
                    else (
                        "Recovered stalled job; queued to hydrate checkpoints and resume "
                        f"(recovery {stuck_recovery_count}/{STUCK_PROGRESS_RECOVERY_LIMIT})."
                    )
                )
                stuck_payload = _clear_dispatch_revision_metadata(dict(payload))
                stuck_payload.update(
                    {
                        "stuck_requeued_at": _utc_iso(),
                        "stuck_requeued_by": WORKER_NAME,
                        "stuck_requeue_reason": "semantic_progress_heartbeat_stale",
                        "stuck_idle_seconds": int(stuck_idle_seconds),
                        "stuck_threshold_seconds": int(stuck_watchdog.threshold_seconds),
                        "stuck_signature": stuck_signature,
                        "stuckRecoveryCount": stuck_recovery_count,
                        "stuckRecoveryLimit": STUCK_PROGRESS_RECOVERY_LIMIT,
                        "stuck_recovery_count": stuck_recovery_count,
                        "stuck_recovery_limit": STUCK_PROGRESS_RECOVERY_LIMIT,
                        "stuck_recovery_exhausted": stuck_recovery_exhausted,
                        "rehydrate_hint": (
                            "Next claim will hydrate checkpointed project state "
                            "and resume missing work."
                        ),
                    }
                )
                initial_launch_blocked = _authorized_initial_storyatom_launch(job)
                stuck_terminal = stuck_recovery_exhausted or initial_launch_blocked
                if initial_launch_blocked:
                    stuck_status = "error"
                    stuck_message = _INITIAL_LAUNCH_RECONCILIATION_MESSAGE
                    stuck_payload = _initial_launch_reconciliation_payload(
                        job, stuck_payload, reason="semantic_progress_heartbeat_stale",
                    )
                    stuck_payload.pop("rehydrate_hint", None)
                # Publish the last safe checkpoint while this attempt still
                # owns the project fence. Releasing/requeueing first lets a new
                # job hydrate while this stale worker is still uploading.
                try:
                    async def _stuck_sync_heartbeat(snapshot: dict[str, int]) -> None:
                        still_owned = await _heartbeat_claimed_job(
                            persistence,
                            job,
                            project_id=project_id,
                            job_key=job_key,
                            progress=progress,
                            message=(
                                "Saving checkpoint after stalled-job recovery "
                                f"({snapshot.get('synced', 0)}/{snapshot.get('total', 0)} files)"
                            ),
                            active_phase=active_phase,
                            target_phase=target_phase,
                            payload=stuck_payload,
                        )
                        if not still_owned:
                            raise ProjectFenceOwnershipLost(
                                f"project fence lost during stuck recovery for {project_id}/{job_key}"
                            )

                    if not registered_checkpoint:
                        await persistence.sync_project_tree(
                            project_dir,
                            include_story_atom_store=True,
                            heartbeat=_stuck_sync_heartbeat,
                            heartbeat_interval_seconds=30.0,
                        )
                except ProjectFenceOwnershipLost:
                    raise
                except Exception as sync_exc:
                    log_exception(
                        LOGGER,
                        "worker_stuck_progress_sync_failed",
                        sync_exc,
                        level=logging.WARNING,
                        project_id=project_id,
                        job_key=job_key,
                        target_phase=target_phase,
                    )
                if stuck_terminal:
                    # Refresh user_projects before the terminal error releases
                    # the project fence. A different queued job for this
                    # project may claim immediately afterwards and must not be
                    # overwritten by this stale worker's local checkpoint.
                    try:
                        await _sync_completed_project_listing(
                            persistence,
                            project_id,
                            project_dir,
                        )
                    except Exception as listing_exc:
                        log_exception(
                            LOGGER,
                            "worker_stuck_progress_listing_refresh_failed",
                            listing_exc,
                            level=logging.WARNING,
                            project_id=project_id,
                            job_key=job_key,
                            target_phase=target_phase,
                        )
                try:
                    await _transition_claimed_job(
                        persistence,
                        job,
                        project_id=project_id,
                        job_key=job_key,
                        status=stuck_status,
                        progress=progress,
                        message=stuck_message,
                        active_phase=active_phase,
                        target_phase=target_phase,
                        payload=stuck_payload,
                        owner_user_id=owner_user_id,
                        owner_email=str(job.get("owner_email") or "").strip() or None,
                        next_eligible_at=(
                            datetime.now(timezone.utc)
                            + timedelta(seconds=STUCK_PROGRESS_REQUEUE_DELAY_SECONDS)
                        ).isoformat()
                        if not stuck_terminal
                        else None,
                    )
                except ProjectFenceOwnershipLost:
                    raise
                except Exception as queue_exc:
                    log_exception(
                        LOGGER,
                        "worker_stuck_progress_queue_flip_failed",
                        queue_exc,
                        level=logging.ERROR,
                        project_id=project_id,
                        job_key=job_key,
                        target_phase=target_phase,
                    )
                with suppress(Exception):
                    await persistence.append_pipeline_event(
                        project_id=project_id,
                        event="worker_initial_launch_stuck_stopped" if initial_launch_blocked else "worker_job_stuck_requeued",
                        level="warning",
                        job_key=job_key,
                        message=stuck_message,
                        details={
                            "active_phase": active_phase,
                            "target_phase": target_phase,
                            "progress": progress,
                            "idle_seconds": int(stuck_idle_seconds),
                            "threshold_seconds": int(stuck_watchdog.threshold_seconds),
                            "worker_name": WORKER_NAME,
                            "recovery_count": stuck_recovery_count,
                            "recovery_limit": STUCK_PROGRESS_RECOVERY_LIMIT,
                            "recovery_exhausted": stuck_recovery_exhausted,
                            "launch_recovery_blocked": initial_launch_blocked,
                            "artifact_progress": artifact_progress,
                        },
                    )
                if usage_handle is not None and tracker is not None and not ms_claim:
                    with suppress(Exception):
                        await tracker.complete_job(
                            usage_handle,
                            status="failed" if stuck_terminal else "interrupted",
                            metadata={
                                "reason": (
                                    "launch_outcome_reconciliation"
                                    if initial_launch_blocked
                                    else "stuck_progress_limit_exceeded"
                                    if stuck_recovery_exhausted
                                    else "stuck_progress_requeued"
                                ),
                                "recovery_count": stuck_recovery_count,
                                "recovery_limit": STUCK_PROGRESS_RECOVERY_LIMIT,
                                "artifact_progress": artifact_progress,
                            },
                        )
                return
            # Ownership-conditional heartbeat (filtered PATCH on
            # worker_name + status='running'). A blind upsert here used to
            # stamp the row back after another worker re-claimed it — the
            # double-runner scenario. 0 rows matched == ownership lost ==
            # treat like cancellation.
            heartbeat_owned = True
            try:
                heartbeat_owned = await _heartbeat_claimed_job(
                    persistence,
                    job,
                    project_id=project_id,
                    job_key=job_key,
                    progress=progress,
                    message=display_message,
                    active_phase=active_phase,
                    target_phase=target_phase,
                    payload=payload,
                )
            except Exception as hb_exc:
                heartbeat_owned = False
                log_exception(
                    LOGGER,
                    "worker_heartbeat_failed",
                    hb_exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    job_key=job_key,
                    target_phase=target_phase,
                )
            if not heartbeat_owned:
                lost_row = await _current_job_row(persistence, project_id, job_key)
                if lost_row and job_has_user_stop(lost_row):
                    await _apply_user_stop(source="running_heartbeat", row=lost_row)
                    return
                await _abort_for_ownership_loss(lost_row, source="running_heartbeat")
                return

            now = time.monotonic()
            checkpoint_sync_requested = bool(progress_state.sync_requested and now >= next_sync_not_before)
            periodic_sync_due = now >= next_sync_not_before and now - last_sync_at >= MID_PHASE_SYNC_INTERVAL_SECONDS
            if (not registered_checkpoint and not isinstance(payload.get("ms_director"), dict)
                    and (checkpoint_sync_requested or periodic_sync_due)):
                checkpoint_paths: list[str] = []
                checkpoint_events: list[dict[str, str]] = []
                try:
                    progress_state.sync_requested = False

                    async def _mid_phase_sync_heartbeat(snapshot: dict[str, int]) -> None:
                        # Conditional like the main heartbeat: if ownership was
                        # lost mid-sync the stamp must not land. The next poll
                        # tick (2s away) detects the loss and aborts the run.
                        # Keep the artifact census attached here too. Media
                        # subprocesses do not always emit CHECKPOINT markers,
                        # so ``JobProgressState`` can legitimately contain
                        # zero in-memory items while the regular heartbeat has
                        # already published 23 durable clips. A tree-sync
                        # heartbeat used to overwrite that count with zero for
                        # up to a minute, making Studio appear to move
                        # backwards while a healthy run was saving.
                        sync_payload = _merge_artifact_progress_evidence(
                            progress_state.snapshot_payload(
                                target_phase=target_phase
                            ),
                            artifact_progress,
                        )
                        still_owned = await _heartbeat_claimed_job(
                            persistence,
                            job,
                            project_id=project_id,
                            job_key=job_key,
                            progress=progress,
                            message=(
                                "Saving in-progress project state to Supabase "
                                f"({snapshot.get('synced', 0)}/{snapshot.get('total', 0)} files)"
                            ),
                            active_phase=active_phase,
                            target_phase=target_phase,
                            payload=sync_payload,
                        )
                        if not still_owned:
                            raise ProjectFenceOwnershipLost(
                                f"project fence lost during mid-phase sync for {project_id}/{job_key}"
                            )

                    if checkpoint_sync_requested:
                        checkpoint_paths = progress_state.take_pending_sync_paths()
                        if job_key in _STORY_ATOM_PROGRESS_JOB_KEYS:
                            checkpoint_events = progress_state.take_pending_checkpoint_events()
                        sync_result = await _sync_checkpoint_batch_and_publish_story_events(
                            persistence,
                            project_dir,
                            checkpoint_paths=checkpoint_paths,
                            checkpoint_events=checkpoint_events,
                            project_id=project_id,
                            owner_user_id=str(owner_user_id or ""),
                            job_id=str(job.get("id") or ""),
                            job_key=job_key,
                            target_phase=target_phase,
                        )
                        unsynced_events = [
                            event for event in checkpoint_events
                            if event.get("status") != "succeeded"
                            or event.get("path") not in {
                                str(path) for path in checkpoint_paths
                                if (project_dir / str(path)).is_file()
                            }
                        ]
                        if unsynced_events:
                            progress_state.restore_pending_checkpoint_events(unsynced_events)
                    else:
                        sync_result = await persistence.sync_project_tree(
                            project_dir,
                            heartbeat=_mid_phase_sync_heartbeat,
                            heartbeat_interval_seconds=30.0,
                        )
                    log_event(
                        LOGGER,
                        logging.INFO,
                        "worker_checkpoint_sync" if checkpoint_sync_requested else "worker_mid_phase_sync",
                        project_id=project_id,
                        job_key=job_key,
                        active_phase=active_phase,
                        synced=int(sync_result.get("synced") or 0),
                    )
                    last_sync_at = now
                    sync_failures = 0
                    next_sync_not_before = 0.0
                except ProjectFenceOwnershipLost:
                    raise
                except Exception as sync_exc:
                    if checkpoint_sync_requested:
                        progress_state.restore_pending_sync_paths(checkpoint_paths)
                        progress_state.restore_pending_checkpoint_events(checkpoint_events)
                    sync_failures += 1
                    backoff = min(30 * (2 ** (sync_failures - 1)), 300)
                    next_sync_not_before = now + backoff
                    log_exception(
                        LOGGER,
                        "worker_mid_phase_sync_failed",
                        sync_exc,
                        project_id=project_id,
                        job_key=job_key,
                        active_phase=active_phase,
                        sync_failures=sync_failures,
                        next_sync_seconds=backoff,
                    )
                    # last_sync_at is updated on failure too so the interval
                    # logic doesn't immediately re-trigger on the next tick.
                    last_sync_at = now
            if pause_applied:
                return
            await asyncio.sleep(2)
        try:
            await asyncio.wait_for(asyncio.shield(wait_task), timeout=15.0)
        except asyncio.TimeoutError:
            await terminate_process_tree(proc, grace_seconds=2)
            with suppress(Exception):
                await wait_task
        try:
            await asyncio.wait_for(asyncio.gather(stdout_task, stderr_task), timeout=5.0)
        except asyncio.TimeoutError:
            stdout_task.cancel()
            stderr_task.cancel()
            with suppress(Exception):
                await asyncio.gather(stdout_task, stderr_task)
        if pause_applied:
            return
        post_exit_row = await _current_job_row(persistence, project_id, job_key)
        if isinstance(payload.get("ms_director"), dict) and job_has_user_stop(post_exit_row):
            await _apply_user_stop(source="post_exit", row=post_exit_row)
            return
        if await _hold_if_user_stopped(
            persistence,
            post_exit_row,
            project_id=project_id,
            job_key=job_key,
            target_phase=target_phase,
            active_phase=target_phase,
            progress=int((post_exit_row or {}).get("progress") or 100),
            payload=progress_state.snapshot_payload(
                target_phase=target_phase, cancel_requested=True
            ),
            message="Stopped by user",
            worker_name=WORKER_NAME,
            owner_user_id=owner_user_id,
            owner_email=str(job.get("owner_email") or "").strip() or None,
        ):
            if usage_handle is not None and tracker is not None:
                with suppress(Exception):
                    await tracker.complete_job(
                        usage_handle,
                        status="canceled",
                        metadata={"reason": "cancel_requested", "source": "post_exit"},
                    )
            await _settle_cancelled_job_hold(
                economy_hold_id,
                project_id,
                job_key,
                usage_handle,
                expected_authoring_revision,
            )
            return

        effective_returncode = int(proc.returncode or 0)
        if isinstance(payload.get("ms_director"), dict) and effective_returncode not in (-15, -2):
            ms_binding = payload["ms_director"]
            ms_result = _parse_director_outcome(stdout_tail, binding=ms_binding, exit_code=effective_returncode)
            # Even a refused result belongs in the existing fenced error
            # journal. Recovery can fail before a diagnostic artifact exists;
            # retaining its redacted error_type avoids replacing it with only
            # the verifier's generic missing-diagnostic exception.
            try:
                await _journal_director_result(persistence, job, project_id=project_id, job_key=job_key, value=ms_result)
            except ProjectFenceOwnershipLost:
                stopped = await _current_job_row(persistence, project_id, job_key)
                if job_has_user_stop(stopped):
                    await _apply_user_stop(source="result_journal", row=stopped)
                    return
                raise
            counts = await _verify_director_outcome(
                persistence, project_id=project_id, user_id=owner_user_id,
                binding=ms_binding, value=ms_result, job=job)
            ms_status = ms_result["status"]
            # A generated result is one durable lane step, not whole-run
            # completion. Reclaim this same fenced job to generate the next
            # target (or record the Director's final decision).
            ms_waiting = ms_status in {"generated", "awaiting_provider", "awaiting_reservation"}
            # Prompt-release drift after reserve (recovery_class from runtime):
            # requeue unpaid automatic frames instead of a terminal human block.
            restore_drift = (
                ms_status == "needs_input"
                and ms_binding.get("operation") in {"frames", "clips", "prepare"}
                and ms_result.get("recovery_class") == "restore_input_drift"
            )
            if restore_drift:
                ms_waiting = True
            ms_message = {"complete": "Every required production output is durably generated.",
                "generated": "One production output is durable; continuing the same run.",
                "awaiting_provider": "Waiting for the existing provider request; recovery will not submit it again.",
                "awaiting_reservation": "Waiting to retry the production reservation after a temporary database conflict.",
                "needs_input": (
                    "Recovering after director input restore drift; retrying unpaid production."
                    if restore_drift else
                    "Production is blocked. See its saved diagnostic and recovery options."
                )}[ms_status]
            if ms_status == "complete" and ms_binding["operation"] == "prepare":
                ms_message = "Production inputs are ready."
            # Paid director/observer usage belongs to the authorized run even
            # when execution parks for recovery. Item-settled media rows are
            # excluded by the standard wallet reconciliation function.
            director_settlement = {'credit_fee': 0, 'provider_actual_cost_usd': 0.0, 'cost_routes': []}
            if economy_hold_id:
                from core.economy_settlement import settle_job
                hold_settlement = await settle_job(economy_hold_id, f"{project_id}:{job_key}",
                    usage_job_id=str(usage_handle.id) if usage_handle else None,
                    expected_authoring_revision=expected_authoring_revision or None)
                if hold_settlement:
                    director_settlement['credit_fee'] += int(hold_settlement.get('actual_credits') or 0)
                    director_settlement['provider_actual_cost_usd'] += float(hold_settlement.get('actual_base_cost_usd') or 0.0)
                    if hold_settlement.get('cost_route'):
                        director_settlement['cost_routes'].append(hold_settlement['cost_route'])
                    if usage_handle:
                        director_settlement['settlements'].append({
                            'usage_job_id': str(usage_handle.id),
                            'credit_fee': int(hold_settlement.get('actual_credits') or 0),
                            'provider_actual_cost_usd': round(float(hold_settlement.get('actual_base_cost_usd') or 0.0), 10),
                            'cost_route': hold_settlement.get('cost_route'),
                        })
            from workers.director_result import reconcile_director_usage, finish_director_usage, terminal_claim, director_failure_fields
            usage_ids = await reconcile_director_usage(persistence, binding=ms_binding, user_id=owner_user_id,
                project_id=project_id, job_key=job_key, current_usage_id=str(usage_handle.id) if usage_handle else None,
                already_settled_ids={str(usage_handle.id)} if economy_hold_id and usage_handle else None,
                settlement_summary=director_settlement)
            director_settlement['provider_actual_cost_usd'] = round(director_settlement['provider_actual_cost_usd'], 10)
            final_payload = {**payload, "ms_director_result": ms_result, "artifactProgress": counts,
                "director_cost": director_settlement,
                "ms_director_terminal_claim": terminal_claim(job),
                "completedCount": counts["done"], "expectedCount": counts["expected"],
                **director_failure_fields(ms_result, waiting=ms_waiting)}
            if job_key == 'frame_generation':
                from pipeline.directing.frame_identity import adapt_frame_generation_payload
                # Claim resolved executable scope using exact cloud coverage.
                # Keep any separately reported source failures losslessly.
                final_payload = adapt_frame_generation_payload(final_payload)
            if registered_checkpoint and ms_status == "complete":
                from workers.checkpoint_publication_bridge import publish_registered_checkpoint
                publication_proof = await publish_registered_checkpoint(
                    persistence, job=job, project_dir=project_dir, target_phase=target_phase,
                    payload=final_payload, result=ms_result, binding=ms_binding,
                    heartbeat=lambda: _heartbeat_claimed_job(
                        persistence, job, project_id=project_id, job_key=job_key,
                        progress=99, message="Publishing Director checkpoint",
                        active_phase=target_phase, target_phase=target_phase),
                )
                # The CAS releases the project fence. A newer worker may own
                # current state already; this old clone cannot rewrite the
                # project listing after that boundary.
            else:
                await _transition_claimed_job(persistence, job, project_id=project_id, job_key=job_key,
                    status="complete" if ms_status == "complete" else "queued" if ms_waiting else "error",
                    progress=100 if ms_status == "complete" else min(99, int(100 * counts["done"] / max(1, counts["expected"]))),
                    message=ms_message, active_phase=target_phase, target_phase=target_phase, payload=final_payload,
                    result=ms_result, cancel_requested=False,
                    next_eligible_at=((_parse_utc_datetime(ms_result.get('next_check_at'))
                        or datetime.now(timezone.utc) + timedelta(seconds=60)).isoformat() if ms_waiting else None))
            # Closing usage before the durable queue transition strands a
            # reclaimed job when that transition fails. Keep attribution live
            # through settlement and the terminal CAS; provider waits remain
            # live across every claim of this same pipeline job.
            await finish_director_usage(persistence, binding=ms_binding, user_id=owner_user_id, job=job,
                usage_ids=usage_ids, status="succeeded",
                keep_usage_id=str(usage_handle.id) if usage_handle and ms_waiting else None)
            await _append_worker_lifecycle_event(persistence, project_id=project_id, job_key=job_key,
                target_phase=target_phase, event="ms_director_" + ms_status, stage=ms_binding["operation"],
                message=ms_message, job=job, details={"run_id": ms_binding["run_id"], **counts,
                    "review_id": ms_result.get("review_id")})
            return
        if effective_returncode == 0 and job_key in {
            "atom_outline",
            "skeleton_generation",
            "script_generation",
            "frame_generation",
            "video_generation",
        }:
            try:
                from pipeline.storyatom.observability import usage_call_identities

                usage_after = usage_call_identities(project_dir)
                new_storyatom_calls = usage_after - storyatom_usage_before
                if new_storyatom_calls:
                    usage_issues = await _storyatom_usage_success_contract_issues(
                        persistence,
                        usage_handle,
                        len(new_storyatom_calls),
                    )
                    if usage_issues:
                        effective_returncode = 1
                        usage_summary = (
                            "FAIL: Story Atom usage contract failed after subprocess "
                            "success: " + "; ".join(usage_issues[:4])
                        )
                        stdout_tail.append(usage_summary)
                        log_event(
                            LOGGER,
                            logging.ERROR,
                            "worker_storyatom_usage_contract_failed",
                            project_id=project_id,
                            job_key=job_key,
                            expected_calls=len(new_storyatom_calls),
                            issues=usage_issues,
                            usage_job_id=(usage_handle.id if usage_handle is not None else ""),
                        )
            except Exception as exc:  # noqa: BLE001 - accounting must fail closed
                effective_returncode = 1
                stdout_tail.append(
                    "FAIL: Story Atom usage contract could not be evaluated after "
                    f"subprocess success: {type(exc).__name__}: {exc}"
                )
                log_exception(
                    LOGGER,
                    "worker_storyatom_usage_contract_error",
                    exc,
                    project_id=project_id,
                    job_key=job_key,
                )
        if effective_returncode == 0 and target_phase == 1:
            contract_issues = _phase1_skeleton_success_contract_issues(project_dir)
            if contract_issues:
                effective_returncode = 1
                success_contract_failed = True
                contract_summary = (
                    "FAIL: Phase 1 skeleton contract failed after subprocess success: "
                    + "; ".join(contract_issues[:8])
                )
                stdout_tail.append(contract_summary)
                log_event(
                    LOGGER,
                    logging.ERROR,
                    "worker_phase1_skeleton_contract_failed",
                    project_id=project_id,
                    job_key=job_key,
                    issues=contract_issues,
                )

        # The modern Outline gate reads the Story Atom graph directly, while
        # compatibility Studio surfaces still consume these derived files.
        # Publish them under the claimed job before the full tree sync and
        # before the queue row can become complete.
        if effective_returncode == 0 and job_key == "atom_outline" and not registered_checkpoint:
            try:
                still_owned = await _heartbeat_claimed_job(
                    persistence,
                    job,
                    project_id=project_id,
                    job_key=job_key,
                    progress=99,
                    message="Publishing outline review artifacts",
                    active_phase=target_phase,
                    target_phase=target_phase,
                )
                if not still_owned:
                    raise ProjectFenceOwnershipLost(
                        f"project fence lost before outline publication for {project_id}/{job_key}"
                    )
                outline_output_receipt = await _publish_atom_outline_review_artifacts(
                    persistence,
                    project_dir,
                    project_id=project_id,
                    owner_user_id=str(owner_user_id or ""),
                    input_authoring_revision=str(expected_authoring_revision or ""),
                    heartbeat=lambda: _heartbeat_claimed_job(
                        persistence, job, project_id=project_id, job_key=job_key,
                        progress=99, message="Publishing outline review artifacts",
                        active_phase=target_phase, target_phase=target_phase,
                    ),
                )
            except ProjectFenceOwnershipLost:
                raise
            except Exception as exc:
                effective_returncode = 1
                success_contract_failed = True
                outline_summary = (
                    "FAIL: atom_outline terminal review artifact publication failed: "
                    f"{type(exc).__name__}: {exc}"
                )
                stdout_tail.append(outline_summary)
                log_exception(
                    LOGGER,
                    "worker_atom_outline_terminal_bind_failed",
                    exc,
                    project_id=project_id,
                    job_key=job_key,
                )

        if effective_returncode == 0 and job_key == "script_generation" and not registered_checkpoint:
            try:
                still_owned = await _heartbeat_claimed_job(
                    persistence,
                    job,
                    project_id=project_id,
                    job_key=job_key,
                    progress=99,
                    message="Publishing Creative Output review artifact",
                    active_phase=target_phase,
                    target_phase=target_phase,
                )
                if not still_owned:
                    raise ProjectFenceOwnershipLost(
                        f"project fence lost before script publication for {project_id}/{job_key}"
                    )
                script_output_receipt = await _publish_script_creative_output(
                    persistence,
                    project_dir,
                    project_id=project_id,
                    owner_user_id=str(owner_user_id or ""),
                    input_authoring_revision=str(expected_authoring_revision or ""),
                    heartbeat=lambda: _heartbeat_claimed_job(
                        persistence, job, project_id=project_id, job_key=job_key,
                        progress=99, message="Publishing Creative Output review artifact",
                        active_phase=target_phase, target_phase=target_phase,
                    ),
                )
            except ProjectFenceOwnershipLost:
                raise
            except Exception as exc:
                effective_returncode = 1
                success_contract_failed = True
                script_summary = (
                    "FAIL: script_generation terminal review artifact publication failed: "
                    f"{type(exc).__name__}: {exc}"
                )
                stdout_tail.append(script_summary)
                log_exception(
                    LOGGER,
                    "worker_script_generation_terminal_bind_failed",
                    exc,
                    project_id=project_id,
                    job_key=job_key,
                )

        # Media-phase gate contracts. This MUST run before the
        # sync_project_tree(unlink_uploaded=True) below, so a failed contract
        # does not first delete the local media the heal path would need.
        if effective_returncode == 0 and target_phase in {4, 5, 6}:
            gate_issues = _gate_fact_success_contract_issues(
                project_dir, target_phase, operation=job_key
            )
            if gate_issues:
                effective_returncode = 1
                success_contract_failed = True
                if target_phase == 4:
                    gate_retry_targets = list(
                        dict.fromkeys(
                            re.findall(
                                r"\b(pkg_[A-Za-z0-9_]+):",
                                "\n".join(str(issue) for issue in gate_issues),
                            )
                        )
                    )
                gate_summary = (
                    f"FAIL: Phase {target_phase} gate contract failed after subprocess "
                    "success: " + "; ".join(gate_issues[:8])
                )
                stdout_tail.append(gate_summary)
                log_event(
                    LOGGER,
                    logging.ERROR,
                    "worker_gate_contract_failed",
                    project_id=project_id,
                    job_key=job_key,
                    target_phase=target_phase,
                    issues=gate_issues,
                )

        if effective_returncode == 0:
            final_progress_payload = progress_state.snapshot_payload(
                target_phase=target_phase
            )
            # Stdout markers are advisory and can be absent when a package is
            # adopted from durable state (for example, a verifier-warning clip
            # whose bytes already exist).  Final settlement must merge the
            # same artifact evidence used by live heartbeats before applying
            # the empty-progress contract, otherwise a successful 25/25 phase
            # can be reversed to completedCount=0 at process exit.
            try:
                final_artifact_progress = _artifact_progress(
                    project_dir, target_phase
                )
            except Exception as artifact_exc:  # pragma: no cover - defensive
                log_exception(
                    LOGGER,
                    "worker_final_artifact_progress_probe_failed",
                    artifact_exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    job_key=job_key,
                    target_phase=target_phase,
                )
                final_artifact_progress = {}
            final_progress_payload = _merge_artifact_progress_evidence(
                final_progress_payload, final_artifact_progress
            )
            empty_progress_issues = _media_job_empty_progress_contract_issues(
                job_key,
                final_progress_payload,
            )
            if empty_progress_issues:
                effective_returncode = 1
                success_contract_failed = True
                empty_summary = (
                    "FAIL: media job empty-progress contract failed after subprocess "
                    "success: " + "; ".join(empty_progress_issues[:4])
                )
                stdout_tail.append(empty_summary)
                log_event(
                    LOGGER,
                    logging.ERROR,
                    "worker_empty_progress_contract_failed",
                    project_id=project_id,
                    job_key=job_key,
                    target_phase=target_phase,
                    issues=empty_progress_issues,
                )

        if effective_returncode == 0 and registered_checkpoint:
            from core.replicate_retry_window import clear_replicate_retry_window
            from workers.checkpoint_publication_bridge import publish_registered_checkpoint

            progress_state.carry_payload = {}
            final_payload = _merge_artifact_progress_evidence(
                progress_state.snapshot_payload(target_phase=target_phase), final_artifact_progress
            )
            clear_replicate_retry_window(final_payload)
            final_payload["circuit_breaker"] = {
                "same_count": 0, "signature": "", "last_succeeded_at": _utc_iso(),
            }
            proof = await publish_registered_checkpoint(
                persistence, job=job, project_dir=project_dir, target_phase=target_phase,
                payload=final_payload, result={},
                heartbeat=lambda: _heartbeat_claimed_job(
                    persistence, job, project_id=project_id, job_key=job_key,
                    progress=99, message="Publishing registered checkpoint",
                    active_phase=target_phase, target_phase=target_phase),
            )
            await _append_worker_lifecycle_event(
                persistence, project_id=project_id, job_key=job_key,
                target_phase=target_phase, event="worker_job_completed", stage="job_complete",
                message="Worker completed registered checkpoint.", job=job,
                details={"publication_id": proof["publicationId"],
                         "pointers_current": proof.get("pointersCurrent") is True},
            )
            if usage_handle is not None and tracker is not None:
                with suppress(Exception):
                    await tracker.complete_job(usage_handle, status="succeeded", metadata={})
            try:
                if economy_hold_id:
                    from core.economy_settlement import settle_job
                    await settle_job(economy_hold_id, f"{project_id}:{job_key}",
                        usage_job_id=(usage_handle.id if usage_handle is not None else None),
                        expected_authoring_revision=expected_authoring_revision or None)
                elif usage_handle is not None:
                    from core.economy_settlement import settle_postpaid_usage_job
                    await settle_postpaid_usage_job(str(job.get("owner_user_id") or ""),
                        f"{project_id}:{job_key}", usage_job_id=str(usage_handle.id))
            except Exception as settlement_exc:
                LOGGER.warning("registered checkpoint settlement failed: %s", settlement_exc, exc_info=True)
            return

        if effective_returncode == 0:
            if job_key not in _MEDIA_STYLE_MUTATION_JOBS:
                _clear_successful_job_invalidations(
                    project_dir, target_phase, job_started_at
                )
            # unlink_uploaded=True keeps the worker's ephemeral disk bounded
            # — media files (4K frames, MP4 clips) get pushed to Supabase
            # Storage and then deleted locally, leaving only small JSONs
            # behind. Prevents the worker from tripping container quotas
            # during a long phase-5 video sweep.
            # Flush the composed graph to PostgreSQL BEFORE the tree sync so any
            # concurrent hydration (web pod or next worker tick) reads the composed
            # state instead of racing with the pending T=0 snapshot.
            still_owned = await _heartbeat_claimed_job(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                progress=99,
                message="Finalizing project artifacts",
                active_phase=target_phase,
                target_phase=target_phase,
            )
            if not still_owned:
                raise ProjectFenceOwnershipLost(
                    f"project fence lost before final publication for {project_id}/{job_key}"
                )
            await persistence.upsert_graph_snapshot(project_dir, reason="worker_complete")
            # Heartbeat during the fan-out upload so claim_morpheuswire_pipeline_job
            # can't reclaim this job mid-sync. Before this fix, serial uploads
            # of 400+ files exceeded the 5-minute reclaim window, the RPC
            # re-claimed the job, and a fresh pipeline spawned in parallel —
            # the exact symptom behind "graph keeps looping" on prod.
            async def _sync_heartbeat(snapshot: dict[str, int]) -> None:
                still_owned = await _heartbeat_claimed_job(
                    persistence,
                    job,
                    project_id=project_id,
                    job_key=job_key,
                    progress=99,
                    message=(
                        f"Syncing project tree to Supabase ({snapshot.get('synced', 0)}"
                        f"/{snapshot.get('total', 0)} files)"
                    ),
                    active_phase=target_phase,
                    target_phase=target_phase,
                )
                if not still_owned:
                    raise ProjectFenceOwnershipLost(
                        f"project fence lost during completion sync for {project_id}/{job_key}"
                    )
            sync_result = await persistence.sync_project_tree(
                project_dir,
                unlink_uploaded=True,
                # Story Atom's store.db is its authored source of truth.  It is
                # safe to checkpoint only here, after the authoring child has
                # exited and the gate contract has accepted its output.  The
                # periodic sync above intentionally leaves this false so it
                # never snapshots a live SQLite transaction.
                include_story_atom_store=True,
                heartbeat=_sync_heartbeat,
            )
            from core.replicate_retry_window import clear_replicate_retry_window

            progress_state.carry_payload = {}
            final_payload = progress_state.snapshot_payload(target_phase=target_phase)
            # Preserve the durable evidence that admitted the successful
            # subprocess. Tree sync clears transient marker state, but it must
            # not erase truthful terminal accounting such as 25/25 clips.
            final_payload = _merge_artifact_progress_evidence(
                final_payload, final_artifact_progress
            )
            if outline_output_receipt is not None:
                final_payload["outlineOutputReceipt"] = outline_output_receipt
            if script_output_receipt is not None:
                final_payload["scriptOutputReceipt"] = script_output_receipt
            clear_replicate_retry_window(final_payload)
            # Success resets the breaker. If we left a stale count, the NEXT
            # queued run would trip quarantine on a job that's now healthy.
            final_payload["circuit_breaker"] = {
                "same_count": 0,
                "signature": "",
                "last_succeeded_at": _utc_iso(),
            }
            # Publish user_projects while the project fence is still held.
            # The terminal transition releases that fence; publishing after it
            # can overwrite a newer same-project worker's listing with stale
            # local state. The helper preserves the existing terminal retry
            # semantics and keeps listing publication best-effort.
            listing_fields = await _publish_completed_job_while_owned(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                target_phase=target_phase,
                project_dir=project_dir,
                payload=final_payload,
            )
            await _append_worker_lifecycle_event(
                persistence,
                project_id=project_id,
                job_key=job_key,
                target_phase=target_phase,
                event="worker_job_completed",
                stage="job_complete",
                message="Worker completed pipeline job.",
                job=job,
                details={
                    "synced": int(sync_result.get("synced") or 0),
                    "unlinked": int(sync_result.get("unlinked") or 0),
                    "freed_bytes": int(sync_result.get("freed_bytes") or 0),
                    "listing_status": listing_fields.get("status"),
                    "listing_progress": listing_fields.get("progress"),
                    **({"outline_materialization": outline_output_receipt} if outline_output_receipt is not None else {}),
                    **({"script_output_receipt": script_output_receipt} if script_output_receipt is not None else {}),
                },
            )
            # The project now waits on a person: start the reminder clock
            # (core/gate_reminders.py) whether or not the first email sends.
            await _mark_gate_waiting_best_effort(persistence, project_id)
            try:
                await _maybe_send_phase_completion_email(
                    persistence,
                    project_id=project_id,
                    job_key=job_key,
                    target_phase=target_phase,
                    job=job,
                )
            except Exception:
                LOGGER.debug(
                    "Phase completion email skipped for %s/%s",
                    project_id,
                    job_key,
                    exc_info=True,
                )
            # A completed preproduction_build intentionally does NOT chain
            # into reference_build here. The pipeline parks at entity_review
            # (the reference-upload window) so the operator can drop their
            # own cast/prop/location reference images first; approving the
            # entity gate spawns the render for whatever is still missing.

            # Reports land in the project's reports/ dir, which syncs to
            # Storage and is what the Admin Console lists.
            report_dir = project_dir / "reports"
            report_dir.mkdir(parents=True, exist_ok=True)

            # Canonical Test_report (HTML/Chromium: thumbnails, strawman graph,
            # per-frame INPUT refs + prompt, directional-engine ops, and the
            # Stage-2 agent-to-agent REP wave). Written into the project's
            # reports/ dir and registered via
            # insert_pipeline_report(report_kind="test_report") so the Admin
            # Console "Reports" tab surfaces it; reports/ syncs to Storage.
            # Best-effort subprocess + fail-safe: a Chromium crash never takes
            # down the worker loop.
            try:
                test_report_path = report_dir / f"Test_report_{job_key}_{_utc_file_stamp()}.pdf"
                test_report_cmd = [
                    sys.executable,
                    str(APP_DIR / "scripts" / "generate_test_report.py"),
                    "--project", str(project_dir),
                    "--project-id", project_id,
                    "--job-key", job_key,
                    "--output", str(test_report_path),
                ]
                # Off the event loop: a blocking subprocess.run here froze
                # every other slot's 2 s heartbeat and cancel watch for up to
                # five minutes, long enough for the claim RPC to reclaim the
                # sibling rows to another pod while their subprocesses kept
                # spending here (2026-09-04 Production Audit, D-22).
                proc_test_report = await asyncio.to_thread(
                    subprocess.run,
                    test_report_cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                    timeout=300,
                )
                _tr_ok = proc_test_report.returncode == 0 and test_report_path.exists()
                if _tr_ok:
                    log_event(
                        LOGGER,
                        logging.INFO,
                        "worker_test_report_generated",
                        project_id=project_id,
                        job_key=job_key,
                        report_path=str(test_report_path),
                    )
                else:
                    log_event(
                        LOGGER,
                        logging.WARNING,
                        "worker_test_report_failed",
                        project_id=project_id,
                        job_key=job_key,
                        returncode=proc_test_report.returncode,
                        stderr=(proc_test_report.stderr or "")[-500:] or None,
                    )
                # Register the report so the Admin Console lists it.
                try:
                    await persistence.insert_pipeline_report(
                        project_id=project_id,
                        job_key=job_key,
                        phase_completed=target_phase,
                        report_path=str(test_report_path.relative_to(project_dir)),
                        report_kind="test_report",
                        findings_summary={"render": "html_chromium"},
                        local_pdf_path=test_report_path if _tr_ok else None,
                    )
                except Exception as _tr_row_exc:  # noqa: bare-except-ok - registration is best-effort
                    log_event(
                        LOGGER,
                        logging.WARNING,
                        "worker_test_report_row_write_failed",
                        project_id=project_id,
                        job_key=job_key,
                        error=str(_tr_row_exc),
                    )
            except subprocess.TimeoutExpired:
                log_event(
                    LOGGER,
                    logging.WARNING,
                    "worker_test_report_timeout",
                    project_id=project_id,
                    job_key=job_key,
                )
            except Exception as _test_report_exc:  # noqa: bare-except-ok - observability must never break the worker
                log_event(
                    LOGGER,
                    logging.WARNING,
                    "worker_test_report_exception",
                    project_id=project_id,
                    job_key=job_key,
                    error=str(_test_report_exc),
                )

            if usage_handle is not None and tracker is not None:
                try:
                    await tracker.complete_job(
                        usage_handle,
                        status="succeeded",
                        metadata={
                            "local_files_unlinked": int(sync_result.get("unlinked") or 0),
                            "local_bytes_freed": int(sync_result.get("freed_bytes") or 0),
                        },
                    )
                except Exception as _exc:
                    LOGGER.debug("Usage tracker complete_job (success) failed: %s", _exc, exc_info=True)
            _econ_hold_id = economy_hold_id
            try:
                from core.economy_settlement import settle_job as _economy_settle_job
                if _econ_hold_id:
                    await _economy_settle_job(
                        _econ_hold_id,
                        f"{project_id}:{job_key}",
                        usage_job_id=(usage_handle.id if usage_handle is not None else None),
                        expected_authoring_revision=expected_authoring_revision or None,
                    )
                elif usage_handle is not None:
                    from core.economy_settlement import (
                        settle_postpaid_usage_job as _settle_postpaid_usage_job,
                    )
                    await _settle_postpaid_usage_job(
                        str(job.get("owner_user_id") or "").strip(),
                        f"{project_id}:{job_key}",
                        usage_job_id=str(usage_handle.id),
                    )
            except Exception as _econ_exc:
                LOGGER.warning(
                    "economy_settle_job_failed hold=%s project=%s job=%s err=%s",
                    _econ_hold_id, project_id, job_key, _econ_exc, exc_info=True,
                )
            log_event(
                LOGGER,
                logging.INFO,
                "worker_job_complete",
                project_id=project_id,
                job_key=job_key,
                return_code=effective_returncode,
                synced=int(sync_result.get("synced") or 0),
                unlinked=int(sync_result.get("unlinked") or 0),
                freed_bytes=int(sync_result.get("freed_bytes") or 0),
            )
        elif effective_returncode in (-15, -2) and not _authorized_initial_storyatom_launch(job):
            # Graceful-shutdown requeue. The subprocess was killed by SIGTERM
            # (-15, e.g. Railway rolling deploy or local-dev kill) or SIGINT
            # (-2, Ctrl-C). It is NOT a real failure: the work was simply
            # interrupted and the same job will be re-claimed by the next
            # available worker. Mark the row back to ``queued`` with the
            # original attempt_count preserved (the claim RPC bumps on
            # claim, not on requeue) so a single rolling deploy can't
            # dead-letter an in-flight job. Skip circuit-breaker, stderr
            # classification, sync_project_tree, and usage_tracker fail —
            # those are for genuine failures.
            log_event(
                LOGGER,
                logging.WARNING,
                "worker_job_interrupted",
                project_id=project_id,
                job_key=job_key,
                return_code=effective_returncode,
                signal_name="SIGTERM" if effective_returncode == -15 else "SIGINT",
            )
            interrupt_payload = dict(payload or {})
            # Drop build-revision pin: the next claim is almost always a
            # *new* deploy (Railway SIGTERM on roll). Keeping this worker's
            # SHA leaves the row unclaimable until manual ops clear it.
            interrupt_payload = _clear_dispatch_revision_metadata(interrupt_payload)
            interrupt_payload["_clear_dispatch_revision_metadata"] = True
            interrupt_payload["interrupted_at"] = _utc_iso()
            interrupt_payload["interrupted_by"] = WORKER_NAME
            interrupt_payload["interrupt_signal"] = (
                "SIGTERM" if effective_returncode == -15 else "SIGINT"
            )
            interrupt_payload["wait_reason"] = "shutdown_requeue"
            # Preserve the worker_origin tag and correlation_id so the
            # next claim by the same worker class lands on the same row
            # without re-routing or losing the trace chain.
            await _transition_claimed_job(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                status="queued",
                progress=0,
                message=(
                    "Interrupted by shutdown — requeued for the next worker "
                    "(revision pin cleared)."
                ),
                active_phase=active_phase,
                target_phase=target_phase,
                cancel_requested=False,
                payload=interrupt_payload,
                # attempt_count and next_eligible_at omitted: the
                # status='queued' branch in update_pipeline_job zeros
                # attempt_count and clears next_eligible_at, which is
                # exactly what we want — a fresh claim by the next
                # worker without dead-letter pressure.
            )
            if usage_handle is not None and tracker is not None and not ms_claim:
                try:
                    await tracker.complete_job(
                        usage_handle,
                        status="interrupted",
                        metadata={
                            "exit_code": effective_returncode,
                            "interrupt_signal": interrupt_payload["interrupt_signal"],
                        },
                    )
                except Exception as _exc:
                    LOGGER.debug(
                        "Usage tracker complete_job (interrupt) failed: %s", _exc, exc_info=True
                    )
        else:
            failure_tail_text = "\n".join(stderr_tail[-40:] + stdout_tail[-40:])
            if target_phase >= 6 and _has_transient_supabase_5xx_text(failure_tail_text):
                transient_summary = _transient_supabase_summary(failure_tail_text)
                requeued = await _requeue_transient_supabase_job(
                    persistence,
                    job,
                    project_id=project_id,
                    job_key=job_key,
                    target_phase=target_phase,
                    active_phase=target_phase,
                    progress=0,
                    payload=progress_state.snapshot_payload(target_phase=target_phase),
                    reason="phase_6_subprocess_transient_supabase_5xx",
                    error_summary=transient_summary,
                    project_dir=project_dir,
                )
                if requeued:
                    if usage_handle is not None and tracker is not None:
                        try:
                            await tracker.complete_job(
                                usage_handle,
                                status="interrupted",
                                metadata={
                                    "reason": "transient_supabase_5xx",
                                    "target_phase": target_phase,
                                    "error_summary": transient_summary,
                                },
                            )
                        except Exception as _exc:
                            LOGGER.debug(
                                "Usage tracker complete_job (transient requeue) failed: %s",
                                _exc,
                                exc_info=True,
                            )
                    return

            early_failure_cause = _classify_failure_cause(
                stderr_tail, effective_returncode, stdout_tail
            )
            if effective_returncode in (-15, -2) and _authorized_initial_storyatom_launch(job):
                early_failure_cause = "worker_shutdown_interrupted"
            try:
                from pipeline.storyatom.observability import (
                    persist_storyatom_failure_artifacts,
                )

                persist_storyatom_failure_artifacts(
                    project_dir,
                    error=(
                        "\n".join(line for line in stderr_tail[-20:] if line.strip())
                        or f"{early_failure_cause or 'pipeline_fail'}"
                    )[:1000],
                )
            except Exception as persist_exc:  # noqa: BLE001 - fail path must continue
                LOGGER.warning(
                    "worker_storyatom_failure_artifacts_persist_failed project=%s job=%s err=%s",
                    project_id,
                    job_key,
                    persist_exc,
                    exc_info=True,
                )
            prior_payload = (
                job.get("payload") if isinstance(job.get("payload"), dict) else {}
            )
            if early_failure_cause == "provider_transport_timeout":
                # retrieval_started is not replayable via deliver(); salvage the
                # paid deferred GET (or refuse auto-retry) before checkpoint_retry.
                try:
                    from pipeline.storyatom.deferred_response_salvage import (
                        salvage_project_deferred_timeouts,
                    )

                    owner_user_id = str(job.get("owner_user_id") or "").strip()
                    salvage_ok = await salvage_project_deferred_timeouts(
                        persistence=persistence,
                        project_id=project_id,
                        owner_user_id=owner_user_id,
                        job_key=job_key,
                    )
                except Exception as salvage_exc:  # noqa: BLE001 - fail closed
                    LOGGER.warning(
                        "worker_deferred_salvage_failed project=%s job=%s err=%s",
                        project_id,
                        job_key,
                        salvage_exc,
                        exc_info=True,
                    )
                    salvage_ok = False
                if not salvage_ok:
                    log_event(
                        LOGGER,
                        logging.WARNING,
                        "worker_deferred_salvage_blocks_checkpoint_retry",
                        project_id=project_id,
                        job_key=job_key,
                        failure_cause=early_failure_cause,
                    )
                    checkpoint_retry = None
                else:
                    checkpoint_retry = _automatic_checkpoint_retry_policy(
                        early_failure_cause,
                        prior_payload,
                        launch_invocation_authorized=storyatom_launch_intent is not None,
                    )
            else:
                checkpoint_retry = _automatic_checkpoint_retry_policy(
                    early_failure_cause,
                    prior_payload,
                    launch_invocation_authorized=storyatom_launch_intent is not None,
                )
            if checkpoint_retry is not None:
                retry_key, next_retry_count, retry_limit = checkpoint_retry
                if next_retry_count <= retry_limit:
                    retry_payload = progress_state.snapshot_payload(
                        target_phase=target_phase
                    )
                    retry_payload[retry_key] = next_retry_count
                    retry_payload["failure_cause"] = early_failure_cause
                    retry_payload["resolutionAction"] = "automatic_checkpoint_retry"
                    requeued = await _requeue_transient_supabase_job(
                        persistence,
                        job,
                        project_id=project_id,
                        job_key=job_key,
                        target_phase=target_phase,
                        active_phase=target_phase,
                        progress=int((post_exit_row or {}).get("progress") or 0),
                        payload=retry_payload,
                        reason=early_failure_cause,
                        error_summary=(
                            "A transient dependency exceeded its execution window; "
                            "the preserved checkpoint was queued for a bounded retry."
                        ),
                        project_dir=project_dir,
                        requeue_message=(
                            "A pipeline dependency took longer than its execution window. "
                            "Reconnecting to the preserved checkpoint automatically."
                        ),
                    )
                    if requeued:
                        if usage_handle is not None and tracker is not None:
                            with suppress(Exception):
                                await tracker.complete_job(
                                    usage_handle,
                                    status="interrupted",
                                    metadata={
                                        "reason": early_failure_cause,
                                        "retry_count": next_retry_count,
                                        "retry_limit": retry_limit,
                                    },
                                )
                        log_event(
                            LOGGER,
                            logging.WARNING,
                            "worker_checkpoint_retry_requeued",
                            project_id=project_id,
                            job_key=job_key,
                            failure_cause=early_failure_cause,
                            retry_count=next_retry_count,
                            retry_limit=retry_limit,
                        )
                        return
            if early_failure_cause in {"dialogue_incomplete", "dialogue_unverified"}:
                prior_payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
                retry_count = int(prior_payload.get("dialogue_extension_retry_count") or 0)
                if retry_count < 2:
                    media_cli_report = ingest_media_cli_report(stdout_tail, progress_state)
                    retry_payload = progress_state.snapshot_payload(target_phase=target_phase)
                    if isinstance(media_cli_report, dict):
                        for key in (
                            "failedItemIds",
                            "retryTargets",
                            "reauthorTargets",
                            "blockerClasses",
                            "resolutionAction",
                        ):
                            if key in media_cli_report:
                                retry_payload[key] = media_cli_report[key]
                    retry_payload["dialogue_extension_retry_count"] = retry_count + 1
                    retry_payload["failure_cause"] = early_failure_cause
                    retry_payload["resolutionAction"] = (
                        "retry_dialogue_verification"
                        if early_failure_cause == "dialogue_unverified"
                        else "extend_from_preserved_clip_tail"
                    )
                    requeued = await _requeue_transient_supabase_job(
                        persistence,
                        job,
                        project_id=project_id,
                        job_key=job_key,
                        target_phase=target_phase,
                        active_phase=target_phase,
                        progress=int((post_exit_row or {}).get("progress") or 0),
                        payload=retry_payload,
                        reason="whisper_dialogue_extension_pending",
                        error_summary=(
                            "Whisper verification was unavailable; queued a targeted retry "
                            "against the preserved clip."
                            if early_failure_cause == "dialogue_unverified"
                            else "Whisper found unfinished dialogue; queued another continuation "
                            "from the current clip's final three seconds."
                        ),
                        project_dir=project_dir,
                    )
                    if requeued:
                        if usage_handle is not None and tracker is not None:
                            with suppress(Exception):
                                await tracker.complete_job(
                                    usage_handle,
                                    status="interrupted",
                                    metadata={
                                        "reason": "whisper_dialogue_extension_pending",
                                        "retry_count": retry_count + 1,
                                    },
                                )
                        log_event(
                            LOGGER,
                            logging.INFO,
                            "worker_dialogue_extension_requeued",
                            project_id=project_id,
                            job_key=job_key,
                            retry_count=retry_count + 1,
                        )
                        return
            if early_failure_cause == "provider_output_invalid":
                prior_payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
                retry_count = int(prior_payload.get("transient_authoring_retry_count") or 0)
                if retry_count < 2:
                    retry_payload = progress_state.snapshot_payload(target_phase=target_phase)
                    retry_payload["transient_authoring_retry_count"] = retry_count + 1
                    requeued = await _requeue_transient_supabase_job(
                        persistence,
                        job,
                        project_id=project_id,
                        job_key=job_key,
                        target_phase=target_phase,
                        active_phase=target_phase,
                        progress=int((post_exit_row or {}).get("progress") or 0),
                        payload=retry_payload,
                        reason="storyatom_provider_output_invalid",
                        error_summary=(
                            "A Story Atom authoring response was structurally unreadable; "
                            "the preserved checkpoint will be retried."
                        ),
                        project_dir=project_dir,
                    )
                    if requeued:
                        if usage_handle is not None and tracker is not None:
                            with suppress(Exception):
                                await tracker.complete_job(
                                    usage_handle,
                                    status="interrupted",
                                    metadata={
                                        "reason": "provider_output_invalid",
                                        "retry_count": retry_count + 1,
                                    },
                                )
                        return
            if early_failure_cause == "storyatom_wrap_incomplete":
                prior_payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
                retry_count = int(prior_payload.get("wrap_authoring_retry_count") or 0)
                if retry_count < 1:
                    retry_payload = progress_state.snapshot_payload(target_phase=target_phase)
                    retry_payload["wrap_authoring_retry_count"] = retry_count + 1
                    requeued = await _requeue_transient_supabase_job(
                        persistence,
                        job,
                        project_id=project_id,
                        job_key=job_key,
                        target_phase=target_phase,
                        active_phase=target_phase,
                        progress=int((post_exit_row or {}).get("progress") or 0),
                        payload=retry_payload,
                        reason="storyatom_wrap_incomplete",
                        error_summary=(
                            "Story Atom declared places without interior or exterior "
                            "views; location_agent will be asked to author those wraps."
                        ),
                        project_dir=project_dir,
                    )
                    if requeued:
                        if usage_handle is not None and tracker is not None:
                            with suppress(Exception):
                                await tracker.complete_job(
                                    usage_handle,
                                    status="interrupted",
                                    metadata={
                                        "reason": "storyatom_wrap_incomplete",
                                        "retry_count": retry_count + 1,
                                    },
                                )
                        return
            if early_failure_cause == "authoring_revision_replan_required":
                try:
                    replan_result = await _replan_fenced_authoring_transition(
                        persistence,
                        job,
                        project_dir=project_dir,
                        project_id=project_id,
                        job_key=job_key,
                        target_phase=target_phase,
                        progress=int((post_exit_row or {}).get("progress") or 0),
                        expected_authoring_revision=expected_authoring_revision,
                        economy_hold_id=economy_hold_id,
                        stderr_tail=stderr_tail,
                        stdout_tail=stdout_tail,
                    )
                except ProjectFenceOwnershipLost:
                    raise
                except Exception as replan_exc:  # noqa: BLE001 - typed reapproval below
                    replan_result = None
                    log_exception(
                        LOGGER,
                        "worker_authoring_revision_auto_replan_rejected",
                        replan_exc,
                        level=logging.WARNING,
                        project_id=project_id,
                        job_key=job_key,
                        expected_authoring_revision=expected_authoring_revision,
                    )
                if replan_result is not None:
                    if usage_handle is not None and tracker is not None:
                        with suppress(Exception):
                            await tracker.complete_job(
                                usage_handle,
                                status="interrupted",
                                metadata={
                                    "reason": "authoring_revision_replanned",
                                    **replan_result,
                                },
                            )
                    log_event(
                        LOGGER,
                        logging.INFO,
                        "worker_authoring_revision_replanned",
                        project_id=project_id,
                        job_key=job_key,
                        **replan_result,
                    )
                    return
                # The in-place replan declined (see the guard name in
                # worker_authoring_revision_auto_replan_declined). The work is
                # still recoverable: the bridge stopped *before* paid media, and
                # a fresh dispatch re-pins to the authored revision and takes a
                # correctly sized hold. That is exactly what Studio's Retry
                # button does, so do it here instead of hard-failing and waiting
                # for someone to press it. Bounded like the sibling
                # provider_output_invalid requeue above so a genuinely stuck
                # transition still surfaces as a failure.
                prior_payload = (
                    job.get("payload") if isinstance(job.get("payload"), dict) else {}
                )
                replan_retry_count = int(
                    prior_payload.get("authoring_replan_retry_count") or 0
                )
                if replan_retry_count < 2:
                    retry_payload = progress_state.snapshot_payload(
                        target_phase=target_phase
                    )
                    retry_payload["authoring_replan_retry_count"] = (
                        replan_retry_count + 1
                    )
                    requeued = await _requeue_transient_supabase_job(
                        persistence,
                        job,
                        project_id=project_id,
                        job_key=job_key,
                        target_phase=target_phase,
                        active_phase=target_phase,
                        progress=int((post_exit_row or {}).get("progress") or 0),
                        payload=retry_payload,
                        reason="authoring_revision_replan_declined",
                        error_summary=(
                            "Authoring changed the Story Atom revision; requeued "
                            "to replan against the authored revision."
                        ),
                        project_dir=project_dir,
                    )
                    if requeued:
                        if usage_handle is not None and tracker is not None:
                            with suppress(Exception):
                                await tracker.complete_job(
                                    usage_handle,
                                    status="interrupted",
                                    metadata={
                                        "reason": "authoring_revision_replan_declined",
                                        "retry_count": replan_retry_count + 1,
                                    },
                                )
                        log_event(
                            LOGGER,
                            logging.WARNING,
                            "worker_authoring_revision_replan_requeued",
                            project_id=project_id,
                            job_key=job_key,
                            retry_count=replan_retry_count + 1,
                        )
                        return

            # Don't unlink on failure — operator may need the partial output
            # for diagnosis.
            async def _failure_sync_heartbeat(snapshot: dict[str, int]) -> None:
                still_owned = await _heartbeat_claimed_job(
                    persistence,
                    job,
                    project_id=project_id,
                    job_key=job_key,
                    message=(
                        "Uploading partial output after pipeline failure "
                        f"({snapshot.get('synced', 0)}/{snapshot.get('total', 0)} files)"
                    ),
                    active_phase=active_phase,
                    target_phase=target_phase,
                )
                if not still_owned:
                    raise ProjectFenceOwnershipLost(
                        f"project fence lost during failure sync for {project_id}/{job_key}"
                    )
            try:
                if not registered_checkpoint:
                    await persistence.sync_project_tree(
                        project_dir,
                        unlink_uploaded=False,
                        include_story_atom_store=True,
                        heartbeat=_failure_sync_heartbeat,
                    )
            except ProjectFenceOwnershipLost:
                raise
            except Exception as failure_sync_exc:
                # The partial-output upload is diagnostic best-effort. If it
                # raises (e.g. a flaky Storage 400 that persistence could not
                # absorb), letting it propagate would skip the failure
                # classification below entirely: the job would be marked
                # "Worker error: Supabase request failed ..." by the
                # supervisor instead of the pipeline's real failure, the
                # circuit-breaker bookkeeping would be lost, and one flaky
                # upload would masquerade as the job's cause of death (the
                # G4/D4 coupling from 2026-07-01, where a ref-pack PUT 400
                # shadowed "Phase 5 failed for 1 frame(s)").
                log_exception(
                    LOGGER,
                    "worker_partial_sync_failed",
                    failure_sync_exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    job_key=job_key,
                    phase="post_failure_partial_sync",
                )
            # Media CLI reports are the structured per-item result.  Ingest
            # them before taking the snapshot so failed IDs and their distinct
            # recovery routes survive into the durable job payload.
            media_cli_report = ingest_media_cli_report(stdout_tail, progress_state)
            failure_payload = progress_state.snapshot_payload(target_phase=target_phase)
            if isinstance(media_cli_report, dict):
                for key in (
                    "failedItemIds",
                    "retryTargets",
                    "reauthorTargets",
                    "blockerClasses",
                    "resolutionAction",
                ):
                    if key in media_cli_report:
                        failure_payload[key] = media_cli_report[key]
            if gate_retry_targets:
                # The post-run gate is newer evidence than the renderer's
                # report. A healer retry must target what remains stale now,
                # not the packages that were requested by the just-finished
                # attempt (which may all have completed successfully).
                failure_payload["failedItemIds"] = list(gate_retry_targets)
                failure_payload["retryTargets"] = list(gate_retry_targets)
                failure_payload["resolutionAction"] = "retry_stale_gate_dependencies"
            if str(job_key or "").strip().lower() == "frame_generation":
                from pipeline.directing.frame_identity import (
                    adapt_frame_generation_payload,
                )
                failure_payload = adapt_frame_generation_payload(
                    failure_payload,
                    None,
                )
            # Circuit breaker bookkeeping. Compute a signature over the last
            # few stderr lines; if it matches the previous failure we keep
            # incrementing the same_count so the next claim hits the
            # quarantine gate above. A new signature resets same_count to 1
            # but still increments total_count and distinct_signatures so
            # churning failures (e.g. MISSING_APPEARS_IN with different
            # cast×frame combos every time) also trigger quarantine.
            # Fingerprint stderr first; fall back to stdout when stderr
            # was empty (pipeline_fail abort path) so the same-signature
            # breaker can still trip on a deterministic FAIL: loop.
            new_signature = _compute_stderr_signature(stderr_tail)
            if not new_signature and stdout_tail:
                new_signature = _compute_stderr_signature(stdout_tail)
            prior = existing_breaker
            prior_sigs = set(prior.get("signature_history") or [])
            if new_signature and new_signature == prior.get("signature"):
                same_count = int(prior.get("same_count") or 0) + 1
            else:
                same_count = 1
            total_count = int(prior.get("total_count") or 0) + 1
            if new_signature:
                prior_sigs.add(new_signature)
            distinct_signatures = len(prior_sigs)
            breaker_state = {
                "signature": new_signature,
                "same_count": same_count,
                "total_count": total_count,
                "distinct_signatures": distinct_signatures,
                "signature_history": sorted(prior_sigs)[-20:],  # cap size
                "last_failure_at": _utc_iso(),
                "last_worker": WORKER_NAME,
                "last_exit_code": effective_returncode,
            }
            failure_payload["circuit_breaker"] = breaker_state
            # Pillar 2.4D — classify the failure and fingerprint any
            # pydantic.ValidationError so the UI (Mission A) and operators
            # can distinguish "schema drift" from "Replicate flake" without
            # shelling into Railway stdout. `failure_cause` is the closed
            # vocabulary defined on `_classify_failure_cause`; `failure_detail`
            # is populated only for pydantic_validation and may be None when
            # the stderr format doesn't match the v2 header regex.
            status_failure_line = _story_atom_status_failure_line(project_dir)
            source_extent_failure = _story_atom_source_extent_failure(project_dir)
            edge_span_failure = _story_atom_edge_span_failure(project_dir)
            classification_stdout = list(stdout_tail)
            if status_failure_line:
                classification_stdout.append(status_failure_line)
            if source_extent_failure:
                classification_stdout.append(source_extent_failure["code"])
            if edge_span_failure:
                classification_stdout.append(edge_span_failure["code"])
            report_failure_cause = (
                str(media_cli_report.get("failure_cause") or "").strip()
                if isinstance(media_cli_report, dict)
                else ""
            )
            failure_cause = (
                "pipeline_fail"
                if success_contract_failed
                else report_failure_cause
                if report_failure_cause in {
                    "media_partial_failure",
                    "phase_6_composite_blockers",
                }
                else _classify_failure_cause(
                    stderr_tail, effective_returncode, classification_stdout
                )
            )
            failure_detail: dict[str, str | None] | None = None
            if failure_cause == "pydantic_validation":
                failure_detail = _extract_pydantic_failure_detail(stderr_tail)
            failure_payload["failure_cause"] = failure_cause
            if failure_cause == "storyatom_source_extent_invalid" and source_extent_failure:
                failure_payload["storyAtomSourceExtentFailure"] = source_extent_failure
            if failure_cause == "storyatom_edge_span_invalid" and edge_span_failure:
                failure_payload["storyAtomEdgeSpanFailure"] = edge_span_failure
            checkpoint_retry_limit = _AUTOMATIC_CHECKPOINT_RETRY_LIMITS.get(
                failure_cause
            )
            if checkpoint_retry_limit is not None:
                checkpoint_retry_key = f"{failure_cause}_retry_count"
                checkpoint_retry_count = int(
                    payload.get(checkpoint_retry_key) or 0
                )
                failure_payload.update(
                    {
                        "resolutionAction": "operator_retry_preserved_checkpoint",
                        "recoveryPolicy": {
                            "strategy": "checkpoint_retry",
                            "automaticAttemptsUsed": checkpoint_retry_count,
                            "automaticAttemptLimit": checkpoint_retry_limit,
                            "checkpointPreserved": True,
                        },
                    }
                )
            if failure_cause == "provider_transient":
                from core.replicate_retry_window import (
                    leftover_ids_from_payload,
                    stamp_replicate_retry_failure,
                )

                leftover_ids = leftover_ids_from_payload(failure_payload)
                if not leftover_ids:
                    leftover_ids = [
                        str(item.get("id") or "").strip()
                        for item in progress_state.failed_items
                        if str(item.get("id") or "").strip()
                    ]
                stamp_replicate_retry_failure(
                    failure_payload,
                    prior=payload,
                    leftover_ids=leftover_ids,
                )
                progress_state.carry_payload.update(
                    extract_replicate_retry_stamps(failure_payload)
                )
            if failure_cause == "insufficient_credits":
                credit_match = re.search(
                    r"insufficient_credits:\s*item=(?P<item>\S+)\s+"
                    r"balance=(?P<balance>[0-9.]+)\s+"
                    r"required=(?P<required>[0-9.]+)\s+"
                    r"shortfall=(?P<shortfall>[0-9.]+)",
                    "\n".join(stderr_tail[-40:] + stdout_tail[-40:]),
                    flags=re.IGNORECASE,
                )
                credit_detail = {
                    "itemId": (
                        str(credit_match.group("item")).strip()
                        if credit_match is not None
                        else None
                    ),
                    "balanceCredits": (
                        float(credit_match.group("balance"))
                        if credit_match is not None
                        else None
                    ),
                    "requiredCredits": (
                        float(credit_match.group("required"))
                        if credit_match is not None
                        else None
                    ),
                    "shortfallCredits": (
                        float(credit_match.group("shortfall"))
                        if credit_match is not None
                        else None
                    ),
                }
                failure_payload.update(
                    {
                        "circuit_breaker": existing_breaker,
                        "insufficientCredits": credit_detail,
                        "insufficient_credits": credit_detail,
                        "resumeRequiresCredits": True,
                        "resume_requires_credits": True,
                        "resolutionAction": "top_up_and_retry",
                    }
                )
            if failure_cause == "waiting_for_story_atom":
                # Leftover clip waits are not a repeating crash. Counting them
                # toward the breaker quarantined live video jobs after two
                # sibling-safe produces (2026-09-02 dialogue_stress_0902).
                failure_payload["circuit_breaker"] = existing_breaker
            if failure_cause in {
                "authoring_revision_mismatch",
                "authoring_revision_replan_required",
            }:
                current_revision = ""
                transition_match = _AUTHORING_REVISION_TRANSITION_RE.search(
                    "\n".join(stdout_tail[-40:] + stderr_tail[-40:])
                )
                if transition_match is not None:
                    current_revision = str(
                        transition_match.group("new") or ""
                    ).strip()
                with suppress(Exception):
                    from pipeline.storyatom.adapter import current_authoring_revision

                    current_revision = current_revision or str(
                        current_authoring_revision(
                            project_dir,
                            expected_authoring_revision=expected_authoring_revision,
                        ) or ""
                    ).strip()
                failure_payload.update(
                    {
                        "circuit_breaker": existing_breaker,
                        "expected_authoring_revision": expected_authoring_revision or None,
                        "expectedAuthoringRevision": expected_authoring_revision or None,
                        "current_authoring_revision": current_revision or None,
                        "currentAuthoringRevision": current_revision or None,
                        "revisionState": "stale" if current_revision else "unavailable",
                        "replanRequired": True,
                        "resolutionAction": "retry_current_revision",
                    }
                )
                if transition_match is not None:
                    failure_payload["authoringRevisionTransition"] = {
                        "input": str(transition_match.group("old") or "").strip(),
                        "output": current_revision or None,
                    }
            if failure_detail is not None:
                failure_payload["failure_detail"] = failure_detail
            # The last meaningful line of either stream is the operator's
            # first diagnostic ("FAIL: Prerequisite not met...", "Replicate
            # PaymentError: insufficient credit", etc.). Keep it short
            # enough to fit on the worker activity strip but long enough
            # to actually identify the failure. Without this, the user
            # only sees "Pipeline job failed with exit 1" and has to dig
            # into Supabase to find out what broke.
            stderr_summary = _last_stderr_line_summary(stderr_tail, stdout_tail)
            stderr_tail_snippet = "\n".join(stderr_tail[-5:]) if stderr_tail else ""
            stdout_tail_snippet = "\n".join(stdout_tail[-5:]) if stdout_tail else ""
            # `stderr_tail_summary` / `stdout_tail_summary` were written as a
            # literal None here, so the payload carried two keys that could
            # never say anything while the fingerprints below kept only a
            # sha256. Combined with _last_stderr_line_summary picking the last
            # stdout line -- often a bare "}" from a JSON tail -- the operator
            # got "Pipeline job failed (exit 1, unknown): }" and had to read
            # the raw row to learn anything. Observed live on railway-dev
            # 2026-07-24. Replaced with the per-item failure detail the run
            # already knows.
            failed_items_summary = _failed_items_summary(progress_state)
            if failed_items_summary:
                failure_payload["failed_items_summary"] = failed_items_summary
            failure_detail_snippet = _redact_secrets(
                "\n".join(line for line in (stderr_tail or [])[-15:] if line.strip())
            )
            if failure_detail_snippet:
                failure_payload["last_error_detail"] = failure_detail_snippet[:4000]
            failure_payload["output_fingerprints"] = {
                "stderr_line_count": len(stderr_tail),
                "stdout_line_count": len(stdout_tail),
                "stderr_sha256": hashlib.sha256(stderr_tail_snippet.encode("utf-8")).hexdigest()
                if stderr_tail_snippet
                else None,
                "stdout_sha256": hashlib.sha256(stdout_tail_snippet.encode("utf-8")).hexdigest()
                if stdout_tail_snippet
                else None,
            }
            # User-facing message — phrased by failure class. Recoverable
            # validator gates (graph_validation, phase_4_references_blocked,
            # phase_6_video_generation_blocked) read as "needs your input"
            # so an operator doesn't think the system crashed. Hard
            # failures (replicate_api, oom, pydantic_validation) keep the
            # blunt "Pipeline job failed" framing.
            soft_causes = {
                "graph_validation",
                "phase_4_references_blocked",
                "phase_6_video_generation_blocked",
                "pipeline_fail",
                "authoring_revision_mismatch",
                "authoring_revision_replan_required",
                "provider_output_invalid",
                "media_partial_failure",
                "insufficient_credits",
                "storyatom_wrap_incomplete",
                "waiting_for_story_atom",
                "storyatom_package_incomplete",
                "dialogue_check_failed",
                "dialogue_incomplete",
                "provider_transient",
                "provider_transport_timeout",
                "director_binding_required",
                "storyatom_timeout",
                "supabase_timeout",
                "replicate_api",
                "xai_api",
            }
            if failure_cause in soft_causes:
                # Pull the actionable diagnostic line, strip the
                # RuntimeError prefix, then translate validator-speak
                # into plain English ("dlg_009 12s exceeds Grok model
                # maximum" → "One dialogue line is about 2 seconds too
                # long for the video step. Ask Morpheus to shorten
                # it.") so beta users get copy they can act on instead
                # of internal node IDs and CLI flags.
                detail = stderr_summary or "see project logs"
                detail = detail.removeprefix("RuntimeError:").strip()
                detail = _humanize_validator_message(detail)
                if failure_cause in {
                    "authoring_revision_mismatch",
                    "authoring_revision_replan_required",
                }:
                    failure_message = (
                        "Authored Story Atom revision changed during execution; "
                        "replan and retry against the current revision."
                    )
                elif failure_cause == "insufficient_credits":
                    detail_row = failure_payload.get("insufficientCredits") or {}
                    item_label = str(detail_row.get("itemId") or "the next media item")
                    shortfall = detail_row.get("shortfallCredits")
                    shortfall_label = (
                        f" Add {float(shortfall):g} credits and retry."
                        if shortfall is not None
                        else " Add credits and retry."
                    )
                    failure_message = (
                        f"Generation paused before {item_label}: insufficient credits."
                        f"{shortfall_label}"
                    )
                elif failure_cause == "graph_validation":
                    failure_message = detail
                elif failure_cause == "media_partial_failure":
                    retry_targets = list(
                        dict.fromkeys(
                            str(item).strip()
                            for item in failure_payload.get("retryTargets") or ()
                            if str(item).strip()
                        )
                    )
                    failure_message = (
                        f"{len(retry_targets)} media item"
                        f"{'s' if len(retry_targets) != 1 else ''} did not finish; "
                        "Morpheus will retry only those items from the durable checkpoint."
                    )
                elif failure_cause == "phase_4_references_blocked":
                    failure_message = f"Reference build paused — {detail}"
                elif failure_cause == "phase_6_video_generation_blocked":
                    failure_message = f"Video generation paused — {detail}"
                elif failure_cause == "storyatom_wrap_incomplete":
                    failure_message = (
                        "Story Atom declared places without their interior or "
                        "exterior views. Outline asked location_agent to author "
                        "those wraps; retry after it pays the bags. Morpheus "
                        "does not invent missing location views."
                    )
                elif failure_cause == "waiting_for_story_atom":
                    leftover_ids = [
                        str(item.get("id") or "").strip()
                        for item in progress_state.failed_items
                        if "waiting_for_story_atom" in str(
                            item.get("error")
                            or item.get("errorDetail")
                            or item.get("errorType")
                            or ""
                        )
                        and str(item.get("id") or "").strip()
                    ]
                    if leftover_ids:
                        failure_payload["failedItemIds"] = leftover_ids
                        failure_payload["retryTargets"] = []
                        failure_message = (
                            "Some clips are waiting for Story Atom. "
                            "Ready clips already rendered."
                        )
                    else:
                        failure_message = (
                            "This step waited for the current story package. "
                            "Ask Morpheus to finish the leftover clips."
                        )
                elif failure_cause == "storyatom_package_incomplete":
                    failure_message = (
                        "The story package was not ready for this step. "
                        "Retry after Story Atom finishes authoring it."
                    )
                elif failure_cause in {"storyatom_repair_limit", "storyatom_outcome_unknown", "storyatom_output_capacity", "storyatom_source_authority", "storyatom_checkpoint_policy"}:
                    classification, failure_message = {
                        "storyatom_repair_limit": (
                            "repair_budget_exhausted",
                            "Story repair stopped at its spending limit. Preserved work needs system review.",
                        ),
                        "storyatom_outcome_unknown": (
                            "outcome_reconciliation",
                            "A previous story request needs reconciliation. Preserved work will not be purchased again.",
                        ),
                        "storyatom_output_capacity": (
                            "output_contract_capacity",
                            "Story authoring needs a capacity repair before another request can be purchased.",
                        ),
                        "storyatom_checkpoint_policy": (
                            "checkpoint_policy_repair",
                            "Restore the original cloud checkpoint settings before continuing; existing work is preserved.",
                        ),
                        "storyatom_source_authority": (
                            "source_authority_repair",
                            "Story source identity needs repair. Preserved work will not be purchased again.",
                        ),
                    }[failure_cause]
                    failure_payload.update({"requires_user_input": False, "recovery_mode": "system",
                        "retryable": False, "repair_classification": classification})
                elif failure_cause == "storyatom_authoring_incomplete":
                    detail = _story_atom_authoring_incomplete_detail(
                        stderr_tail, stdout_tail
                    )
                    if detail:
                        failure_payload["storyAtomIncomplete"] = detail
                    agent = str((detail or {}).get("agent") or "an outline agent")
                    wave = str((detail or {}).get("wave") or "")
                    subject = str((detail or {}).get("subject") or "")
                    where = " ".join(part for part in (wave, agent, subject) if part)
                    failure_message = (
                        "Story analysis is incomplete. "
                        + (f"{where} did not finish assigned authoring. " if where else "")
                        + "Existing authored work has been preserved."
                    )
                elif failure_cause == "storyatom_source_extent_invalid":
                    finding = source_extent_failure or {}
                    where = " ".join(str(finding.get(key) or "") for key in ("wave", "agent", "subject")).strip()
                    failure_payload.update({"requires_user_input": False, "recovery_mode": "system",
                        "retryable": False, "repair_classification": "source_extent_contract"})
                    failure_message = (
                        "Story authoring cited source rows outside the original document"
                        + (f" at {where}" if where else "")
                        + ". The authored output is preserved for source-level repair."
                    )
                elif failure_cause == "storyatom_edge_span_invalid":
                    finding = edge_span_failure or {}
                    where = " ".join(str(finding.get(key) or "") for key in ("wave", "agent", "subject")).strip()
                    failure_payload.update({"requires_user_input": False, "recovery_mode": "system",
                        "retryable": False, "repair_classification": "edge_span_contract"})
                    failure_message = (
                        "Story authoring emitted an invalid source span on an edge"
                        + (f" at {where}" if where else "")
                        + ". The authored output is preserved for source-level repair."
                    )
                elif failure_cause == "storyatom_authoring_problem":
                    problems = _story_atom_problem_lines(stderr_tail, stdout_tail)
                    failure_payload["storyAtomProblems"] = problems
                    failure_message = (
                        "Story Atom could not finish authoring this stage: "
                        + (" | ".join(problems) if problems else "see the failure excerpt")
                        + ". Adjust the story or its onboarding and retry."
                    )
                elif failure_cause in {"dialogue_check_failed", "dialogue_incomplete"}:
                    failure_message = (
                        detail
                        or "A clip stopped because spoken dialogue did not match the script."
                    )
                elif failure_cause == "provider_transient":
                    from core.replicate_retry_window import (
                        PROVIDER_TRANSIENT_RETRY_COPY,
                        PROVIDER_TRANSIENT_WAIT_COPY,
                        replicate_retry_window_is_waiting,
                    )

                    failure_message = (
                        PROVIDER_TRANSIENT_WAIT_COPY
                        if replicate_retry_window_is_waiting(failure_payload)
                        else PROVIDER_TRANSIENT_RETRY_COPY
                    )
                elif failure_cause == "director_binding_required":
                    failure_message = (
                        "Production did not start because this frame/video job has no "
                        "validated Director run binding. Prepare and authorize the current "
                        "production run before dispatching it again."
                    )
                elif failure_cause in {
                    "storyatom_timeout",
                    "provider_transport_timeout",
                    "supabase_timeout",
                    "replicate_api",
                    "xai_api",
                }:
                    failure_message = (
                        "A transient dependency remained unavailable after its bounded "
                        "automatic retries. The checkpoint is preserved for an operator retry."
                    )
                else:  # pipeline_fail
                    failure_message = detail
            else:
                failure_message = (
                    f"Pipeline job failed (exit {effective_returncode}, {failure_cause})"
                )
                # Prefer the structured per-item detail: it names the entity and
                # the error class, where the tail heuristic can land on a bare
                # "}" from a JSON tail and tell the operator nothing.
                detail_summary = failed_items_summary or stderr_summary
                # ...except when the classifier gave up. `unknown` means no
                # known marker matched, and the per-item detail is often a
                # generic class repeated per item ("render failed" x30 on live
                # `Brandon`) which says nothing about the cause. Carry the
                # stderr line as well so the message names something real.
                if failure_cause == "unknown" and stderr_summary:
                    detail_summary = (
                        f"{failed_items_summary} | {stderr_summary}"
                        if failed_items_summary
                        else stderr_summary
                    )
                if detail_summary and detail_summary.strip(" {}[]()"):
                    failure_message = f"{failure_message}: {detail_summary}"
                # The sha256 fingerprints below prove two failures match
                # without saying what either was. Persist a bounded, redacted
                # tail on every failure so the job row is diagnosable without
                # a live reproduction (docs/01-architecture/Reliability Contract.md
                # rule 8). Operational logs stay content-free.
                excerpt = _failure_excerpt(stderr_tail, stdout_tail)
                if excerpt:
                    failure_payload["stderr_excerpt"] = excerpt
            if storyatom_launch_intent is not None:
                if effective_returncode in (-15, -2):
                    failure_cause = "worker_shutdown_interrupted"
                    failure_payload["failure_cause"] = failure_cause
                    failure_payload["interrupt_signal"] = "SIGTERM" if effective_returncode == -15 else "SIGINT"
                failure_payload = _initial_launch_reconciliation_payload(
                    job, failure_payload, reason=failure_cause,
                )
                if not failure_message or failure_message == "This step stopped before it finished.":
                    failure_message = _INITIAL_LAUNCH_RECONCILIATION_MESSAGE
            repeated_failure_alert = _should_alert_repeated_failure(new_signature, same_count)
            if repeated_failure_alert:
                failure_payload["repeated_failure_alert"] = {
                    "same_failure_count": same_count,
                    "alert_threshold": REPEATED_FAILURE_ALERT_MIN_COUNT,
                    "max_same_failures": CIRCUIT_BREAKER_MAX_SAME_FAILURES,
                    "stderr_signature": new_signature,
                    "failure_cause": failure_cause,
                    "alerted_at": _utc_iso(),
                }
            await _transition_claimed_job(
                persistence,
                job,
                project_id=project_id,
                job_key=job_key,
                status="error",
                progress=100,
                message=failure_message[:500],
                active_phase=target_phase,
                target_phase=target_phase,
                payload=failure_payload,
            )
            if usage_handle is not None and tracker is not None:
                try:
                    await tracker.complete_job(
                        usage_handle,
                        status="failed",
                        metadata={
                            "exit_code": effective_returncode,
                            "stderr_signature": new_signature,
                            "same_failure_count": same_count,
                            "failure_cause": failure_cause,
                        },
                    )
                except Exception as _exc:
                    LOGGER.debug("Usage tracker complete_job (failure) failed: %s", _exc, exc_info=True)
            _econ_hold_id_fail = economy_hold_id
            try:
                from core.economy_settlement import settle_failed_job as _economy_settle_failed_job
                if _econ_hold_id_fail:
                    await _economy_settle_failed_job(
                        _econ_hold_id_fail,
                        f"{project_id}:{job_key}",
                        usage_job_id=(usage_handle.id if usage_handle is not None else None),
                        expected_authoring_revision=expected_authoring_revision or None,
                    )
            except Exception as _econ_exc:
                LOGGER.warning(
                    "economy_failed_job_settlement_failed hold=%s project=%s job=%s err=%s",
                    _econ_hold_id_fail, project_id, job_key, _econ_exc, exc_info=True,
                )
            log_event(
                LOGGER,
                logging.ERROR,
                "worker_job_failed",
                project_id=project_id,
                job_key=job_key,
                return_code=effective_returncode,
                stderr_signature=new_signature,
                same_failure_count=same_count,
                failure_cause=failure_cause,
            )
            if repeated_failure_alert:
                log_event(
                    LOGGER,
                    logging.ERROR,
                    "worker_repeated_failure_detected",
                    project_id=project_id,
                    job_key=job_key,
                    stderr_signature=new_signature,
                    same_failure_count=same_count,
                    alert_threshold=REPEATED_FAILURE_ALERT_MIN_COUNT,
                    max_same_failures=CIRCUIT_BREAKER_MAX_SAME_FAILURES,
                    failure_cause=failure_cause,
                    return_code=effective_returncode,
                    stderr_summary=(stderr_summary or "")[:500],
                    message=(
                        "Repeated worker failure detected before the circuit "
                        "breaker/dead-letter path stops retries."
                    ),
                )
            # Pillar 2.4A — mirror the failure into the structured
            # morpheuswire_pipeline_events table so the UI's Recent Failures
            # strip and operator SQL can see the row without grepping
            # Railway stdout. The Wave-2 log_event shadow stamps
            # (correlation_id, service_origin, timestamp_utc) into `details`
            # automatically; do NOT re-stamp them here. Failures to append
            # the event must NOT block job completion — the job is already
            # in status=error, logging is observability.
            try:
                await persistence.append_pipeline_event(
                    project_id=project_id,
                    event="worker_job_failed",
                    level="error",
                    job_key=job_key,
                    error_type=failure_cause,
                    message=failure_message[:1000],
                    details={
                        "return_code": effective_returncode,
                        "stderr_signature": new_signature,
                        "stderr_tail_sha256": hashlib.sha256(
                            stderr_tail_snippet.encode("utf-8")
                        ).hexdigest()
                        if stderr_tail_snippet
                        else None,
                        "stdout_tail_sha256": hashlib.sha256(
                            stdout_tail_snippet.encode("utf-8")
                        ).hexdigest()
                        if stdout_tail_snippet
                        else None,
                        "failure_cause": failure_cause,
                        "failure_detail": failure_detail,
                        "circuit_breaker": breaker_state,
                    },
                )
            except Exception as event_exc:  # pragma: no cover - observability best-effort
                log_exception(
                    LOGGER,
                    "worker_job_failed_event_emit_failed",
                    event_exc,
                    project_id=project_id,
                    job_key=job_key,
                )
    finally:
        # A user Stop noticed by the cancel watcher runs terminate -> tree
        # sync -> terminal transition -> hold settlement inside that task.
        # The main loop returns the moment `pause_applied` flips, which used
        # to land here and cancel the watcher mid-settlement: the row sat at
        # cancel_requested for five minutes and the hold was never settled
        # (2026-09-04 Production Audit, D-21). Let an in-progress stop finish
        # (bounded) before cancelling the watcher.
        if pause_applied and not cancel_watch_task.done():
            with suppress(Exception, asyncio.CancelledError):
                await asyncio.wait_for(
                    asyncio.shield(cancel_watch_task),
                    timeout=WORKER_USER_STOP_FINALIZE_TIMEOUT_SECONDS,
                )
        cancel_watch_task.cancel()
        # suppress(Exception) never caught CancelledError (a BaseException),
        # so the cancelled watcher's CancelledError escaped the run body and
        # the supervisor filed it unlogged.
        with suppress(Exception, asyncio.CancelledError):
            await cancel_watch_task
        if proc.returncode is None:
            await terminate_process_tree(proc, grace_seconds=5)
        stdout_task.cancel()
        stderr_task.cancel()


async def _publish_downstream_health_signals(persistence) -> None:
    """Publish one worker_health_signals row per downstream provider.

    Replicate keeps its REP coordination loop (aggregate collective health,
    modulate the local breaker). The xAI row is publish-only: the
    "xai.chat" breaker guards every chat call in-process, but until now it
    was never surfaced, so LLM-provider degradation was invisible to
    /system-health and the health score's circuit-breaker signal.
    """
    await publish_health_signal(
        persistence,
        WORKER_NAME,
        "replicate",
        _REPLICATE_BREAKER,
        _REPLICATE_BREAKER.get_latency_stats(),
    )
    xai_breaker = _get_xai_breaker()
    await publish_health_signal(
        persistence,
        WORKER_NAME,
        "xai",
        xai_breaker,
        xai_breaker.get_latency_stats(),
    )
    health_score = await aggregate_health_signals(persistence, "replicate")
    modulate_local_breaker(_REPLICATE_BREAKER, health_score)


async def main() -> None:
    if not os.getenv("MORPHEUSWIRE_DOTENV_LOADED"):
        load_dotenv(APP_DIR / ".env")
        os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"
    _require_env("SUPABASE_URL")
    _require_env("SUPABASE_SERVICE_ROLE_KEY")
    persistence = get_persistence_client()
    if persistence is None:
        log_event(
            LOGGER,
            logging.ERROR,
            "worker_start_misconfigured",
            reason="supabase_env_missing",
            message="SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set on the worker service.",
        )
        raise SystemExit("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required.")

    replicate_token = str(os.getenv("REPLICATE_API_TOKEN") or "").strip()
    xai_key = str(os.getenv("XAI_API_KEY") or "").strip()
    if not replicate_token or not xai_key:
        log_event(
            LOGGER,
            logging.ERROR,
            "worker_start_misconfigured",
            reason="generation_credentials_missing",
            replicate_configured=bool(replicate_token),
            xai_configured=bool(xai_key),
            message=(
                "REPLICATE_API_TOKEN and XAI_API_KEY are required on the worker service "
                "so the pipeline can reach Replicate and xAI. Set both in Railway before "
                "claiming jobs."
            ),
        )
        # Don't exit — let the health endpoint stay up so operators can see the
        # misconfiguration from the Railway dashboard. But refuse to claim jobs.

    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    # Route core.logging.log_event / log_exception at WARNING+ through
    # the structured Supabase events table so the UI's Recent Failures
    # panel stays in sync with Railway stdout without needing to grep.
    install_pipeline_event_sink()
    # Start the Admin Console usage tracker on this loop so deep LLM /
    # Replicate call sites can fire cost rows without blocking the job
    # runtime. No-op when SUPABASE_URL/SERVICE_ROLE_KEY are missing.
    install_usage_tracker()
    health_server = await _start_worker_health_server()
    log_event(
        LOGGER,
        logging.INFO,
        "worker_start",
        worker_name=WORKER_NAME,
        worker_origin=WORKER_ORIGIN,
        worker_revision=WORKER_BUILD_REVISION,
        projects_root=str(PROJECTS_DIR),
        poll_interval_seconds=POLL_INTERVAL_SECONDS,
        max_concurrent_jobs=MAX_CONCURRENT_JOBS,
        health_enabled=health_server is not None,
        health_port=_worker_health_port() if health_server is not None else None,
        replicate_configured=bool(replicate_token),
        xai_configured=bool(xai_key),
        sidecar_url=str(os.getenv("SW_SERVER_URL") or f"http://127.0.0.1:{os.getenv('SW_PORT', '8000')}"),
    )
    local_claims_blocked = _local_queue_claims_blocked()
    claim_block_reason = _queue_claim_block_reason()
    _WORKER_RUNTIME_STATUS["started_monotonic"] = time.monotonic()
    _WORKER_RUNTIME_STATUS["claims_blocked"] = bool(local_claims_blocked)
    _WORKER_RUNTIME_STATUS["claim_block_reason"] = claim_block_reason or None
    if local_claims_blocked:
        log_event(
            LOGGER,
            logging.WARNING,
            "worker_local_queue_claims_blocked",
            worker_name=WORKER_NAME,
            worker_origin=WORKER_ORIGIN,
            worker_revision=WORKER_BUILD_REVISION,
            block_reason=claim_block_reason or "unknown",
            message=(
                "Worker health is running, but MORPHEUSWIRE_DENY_QUEUE_CLAIMS is set. "
                "Unset it to claim jobs that match this worker origin."
            ),
        )

    last_rep_health_publish = 0.0
    last_worker_heartbeat = 0.0
    last_stale_running_repair = 0.0
    last_leftover_repair = 0.0
    from core.replicate_retry_window import REPLICATE_RETRY_GAP_SECONDS as leftover_repair_gap
    last_privacy_purge = 0.0
    last_unclaimable_queue_report = 0.0
    last_claim_prerequisite_report = 0.0
    # Seeded at loop entry, not 0.0: a worker that never claims must still look
    # "idle since startup" rather than "idle since the epoch".
    last_successful_claim = time.monotonic()

    async def _report_unclaimable_queue_if_due() -> None:
        nonlocal last_unclaimable_queue_report
        if UNCLAIMABLE_QUEUE_REPORT_INTERVAL_SECONDS <= 0:
            return
        now = time.monotonic()
        if now - last_unclaimable_queue_report < UNCLAIMABLE_QUEUE_REPORT_INTERVAL_SECONDS:
            return
        last_unclaimable_queue_report = now
        await report_unclaimable_queued_jobs(
            persistence,
            idle_seconds=now - last_successful_claim,
        )

    async def _purge_expired_privacy_data_if_due() -> None:
        nonlocal last_privacy_purge
        now = time.monotonic()
        if now - last_privacy_purge < 3600:
            return
        last_privacy_purge = now
        try:
            await persistence.rpc("purge_expired_morpheuswire_improvement_samples")
            await persistence.rpc("purge_expired_morpheuswire_api_call_logs")
        except Exception as exc:  # noqa: BLE001 - maintenance is retried hourly
            log_exception(
                LOGGER,
                "worker_privacy_purge_failed",
                exc,
                level=logging.WARNING,
                worker_name=WORKER_NAME,
            )

    async def _publish_rep_health_if_due() -> None:
        nonlocal last_rep_health_publish
        if not REP_HEALTH_ENABLED:
            return
        now = time.monotonic()
        if now - last_rep_health_publish < REP_HEALTH_PUBLISH_INTERVAL_SECONDS:
            return
        last_rep_health_publish = now
        try:
            await _publish_downstream_health_signals(persistence)
        except Exception as exc:  # pragma: no cover - best-effort coordination
            log_exception(
                LOGGER,
                "worker_rep_health_coordination_failed",
                exc,
                level=logging.WARNING,
                worker_name=WORKER_NAME,
            )

    async def _publish_worker_heartbeat_if_due() -> None:
        """Periodic worker-process heartbeat into worker_health_signals.

        SystemHealth hub (Admin Console) reads worker_health_signals and
        was rendering empty because only the per-Replicate-call rep
        publisher fired — so an idle worker (no jobs, no Replicate
        traffic) never appeared on the dashboard. This row is the
        worker process itself: alive, in_flight, breaker (open if jobs
        are misbehaving), so an operator can tell at a glance whether
        the queue has consumers without grepping Railway logs.

        Cheap upsert keyed by (worker_name, service_name='worker').
        Interval matches REP_HEALTH_PUBLISH_INTERVAL_S so the row
        never goes stale faster than the SystemHealth hub's freshness
        threshold.
        """
        nonlocal last_worker_heartbeat
        now = time.monotonic()
        if now - last_worker_heartbeat < REP_HEALTH_PUBLISH_INTERVAL_SECONDS:
            return
        last_worker_heartbeat = now
        try:
            slots_active = len(active_tasks)
            queue_stats = _queue_heartbeat_stats(
                await persistence.select_rows(
                    MORPHEUSWIRE_PIPELINE_JOBS_TABLE,
                    columns="status,next_eligible_at,created_at,updated_at",
                    filters={
                        "status": "in.(queued,running)",
                        "order": "created_at.asc",
                        "limit": "500",
                    },
                ),
                now=datetime.now(timezone.utc),
                slots_active=slots_active,
            )
            _note_worker_supabase_ok()
        except Exception as exc:  # pragma: no cover - observability best-effort
            _note_worker_supabase_failure()
            log_exception(
                LOGGER,
                "worker_heartbeat_queue_stats_failed",
                exc,
                level=logging.WARNING,
                worker_name=WORKER_NAME,
            )
            queue_stats = _queue_heartbeat_stats(
                [],
                now=datetime.now(timezone.utc),
                slots_active=len(active_tasks),
            )
        try:
            stats = {
                "avg_latency_ms": 0.0,
                "p99_latency_ms": 0.0,
                "error_rate_60s": 0.0,
                **queue_stats,
            }
            await publish_health_signal(
                persistence,
                WORKER_NAME,
                "worker",
                # Derived from the claim loop's own Supabase liveness — not
                # _REPLICATE_BREAKER, which reported 'closed' while this
                # worker was wedged on Supabase.
                _WORKER_RUNTIME_BREAKER,
                stats,
            )
        except Exception as exc:  # pragma: no cover - observability best-effort
            log_exception(
                LOGGER,
                "worker_heartbeat_publish_failed",
                exc,
                level=logging.WARNING,
                worker_name=WORKER_NAME,
            )

    # Bounded in-process concurrency. The semaphore is acquired BEFORE the
    # claim RPC so we never pull a job off the queue we don't have capacity
    # to start — that would block the next worker behind us and negate the
    # point of parallelism. The DB claim uses FOR UPDATE SKIP LOCKED so
    # concurrent calls from this loop (and from sibling worker pods) all
    # see disjoint rows.
    slot_sem = asyncio.Semaphore(MAX_CONCURRENT_JOBS)
    active_tasks: set[asyncio.Task[None]] = set()
    # Track the claimed-job dict behind each in-flight supervise task so a
    # shutdown signal can requeue exactly the rows this worker still owns
    # (see the SIGTERM/SIGINT handler below). Keyed by task so the claim
    # loop's done-callback can prune it in O(1).
    in_flight_jobs: dict[asyncio.Task[None], dict] = {}
    shutdown_event = asyncio.Event()
    shutdown_state: dict[str, Any] = {"signal": None, "task": None}

    async def _supervise_job(job: dict) -> None:
        # A job is running: the project is no longer waiting at a gate.
        await _clear_gate_waiting_best_effort(persistence, str(job.get("project_id") or ""))
        try:
            await run_claimed_job(job)
        except Exception as exc:
            project_id = str(job.get("project_id") or "")
            job_key = str(job.get("job_key") or job.get("id") or "")
            target_phase = int(job.get("target_phase") or 0)
            if isinstance(exc, ProjectFenceOwnershipLost):
                log_event(
                    LOGGER,
                    logging.WARNING,
                    "worker_job_ownership_lost",
                    project_id=project_id or None,
                    job_key=job_key,
                    target_phase=target_phase,
                    worker_name=WORKER_NAME,
                    message=str(exc),
                )
                return
            if project_id and job_key and (target_phase >= 6 or job_key == "production_stop") and _is_transient_supabase_error(exc):
                payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
                requeued = await _requeue_transient_supabase_job(
                    persistence,
                    job,
                    project_id=project_id,
                    job_key=job_key,
                    target_phase=target_phase,
                    active_phase=int(job.get("active_phase") or target_phase or 0) or None,
                    progress=int(job.get("progress") or 0),
                    payload=payload,
                    reason="phase_6_worker_transient_supabase_5xx",
                    error_summary=_transient_supabase_summary(exc),
                )
                if requeued:
                    return
            # Phase-3 loop fix D (2026-04-24): classify pre-subprocess
            # hydrate failures with a dedicated failure_cause so the UI
            # and SQL audit trails can distinguish them from generic
            # worker exceptions, and the retry UX surfaces a specific
            # "project tree sync missing" banner.
            supervisor_failure_cause = _worker_supervisor_failure_cause(exc)
            # Preserve existing payload keys (correlation_id, phaseNumbers,
            # prior_failure_cause, dead_lettered context, trace ids, etc.)
            # so supervisor-level failure metadata enriches rather than
            # clobbers the trace/debug context set upstream when the job
            # was enqueued. update_pipeline_job() replaces the `payload`
            # column wholesale, so the merge must happen here.
            existing_payload = job.get("payload")
            supervisor_payload: dict[str, Any] = (
                dict(existing_payload) if isinstance(existing_payload, dict) else {}
            )
            supervisor_payload.update(
                {
                    "failure_cause": supervisor_failure_cause,
                    "exception_type": type(exc).__name__,
                    "exception_message": str(exc)[:500],
                    "last_worker_host": WORKER_NAME,
                }
            )
            if supervisor_failure_cause in _STORYATOM_LAUNCH_FAILURE_CODES:
                supervisor_payload.update({
                    "retryable": False,
                    "requires_user_input": False,
                    "recovery_mode": "system",
                    "repair_classification": "launch_contract_reconciliation",
                })
            if project_id and job_key:
                # Retry the error-status write when Supabase is transiently
                # 5xx-ing. Without this, a Cloudflare 502 on the PATCH would
                # leave the job stuck as status=running and the claim RPC
                # would re-issue it on the next poll — the 15-reclaims-in-60s
                # hot loop seen on 2026-04-23.
                for mark_attempt in range(1, WORKER_ERROR_MARK_RETRIES + 1):
                    try:
                        await _transition_claimed_job(
                            persistence,
                            job,
                            project_id=project_id,
                            job_key=job_key,
                            status="error",
                            progress=100,
                            message=f"Worker error: {exc}",
                            active_phase=target_phase,
                            target_phase=target_phase,
                            payload=supervisor_payload,
                        )
                        break
                    except ProjectFenceOwnershipLost:
                        log_event(
                            LOGGER,
                            logging.WARNING,
                            "worker_job_error_mark_skipped_ownership_lost",
                            project_id=project_id,
                            job_key=job_key,
                            target_phase=target_phase,
                        )
                        return
                    except Exception as mark_exc:
                        if mark_attempt >= WORKER_ERROR_MARK_RETRIES:
                            log_exception(
                                LOGGER,
                                "worker_job_error_mark_failed",
                                mark_exc,
                                project_id=project_id,
                                job_key=job_key,
                                attempts=mark_attempt,
                            )
                            break
                        await asyncio.sleep(0.5 * (2 ** (mark_attempt - 1)))
            LOGGER.exception(
                "Queued worker job failed",
                extra={
                    "event": "worker_job_exception",
                    "project_id": project_id or None,
                    "fields": {
                        "job_key": job_key,
                        "worker_name": WORKER_NAME,
                    },
                },
            )
            # Pillar 2.4A — write a structured error row to
            # morpheuswire_pipeline_events so the UI and operator SQL see
            # supervisor-level crashes (run_claimed_job raised before the
            # subprocess lifecycle even completed) with the same shape as
            # subprocess-level failures. error_type="worker_exception"
            # distinguishes these from classified subprocess exits. Event
            # emission is best-effort; never block shutdown of the slot.
            if project_id and job_key:
                try:
                    await persistence.append_pipeline_event(
                        project_id=project_id,
                        event="worker_job_failed",
                        level="error",
                        job_key=job_key,
                        error_type=supervisor_failure_cause,
                        message=f"Worker supervisor error: {exc}",
                        details={
                            "failure_cause": supervisor_failure_cause,
                            "exception_type": type(exc).__name__,
                            "target_phase": target_phase,
                            "worker_name": WORKER_NAME,
                        },
                    )
                except Exception as event_exc:  # pragma: no cover
                    log_exception(
                        LOGGER,
                        "worker_job_failed_event_emit_failed",
                        event_exc,
                        project_id=project_id,
                        job_key=job_key,
                    )
            # Exceptions that escape run_claimed_job bypass both of its normal
            # terminal settlement branches. The live comic export failures
            # raised here during Storage sync and left three 18-credit holds
            # stranded until operator reconciliation.
            await _settle_supervisor_failed_job_hold(job)
            # Per-slot cooldown. Holds THIS task (and thus THIS slot)
            # open so the claim loop doesn't immediately hand the same
            # broken project back to the freed slot. With MAX_CONCURRENT_JOBS
            # > 1 the other slots keep claiming normally, so a single
            # persistently-broken project no longer starves the worker
            # the way it did in the serial-loop world.
            if WORKER_FAILURE_BACKOFF_SECONDS > 0:
                await asyncio.sleep(WORKER_FAILURE_BACKOFF_SECONDS)

    async def _drain_and_requeue_on_shutdown(jobs: list[dict], signal_name: str, *, cancel_active: bool = True) -> None:
        """Return unfinished or unstarted claims after the completion window.

        Completed tasks are excluded by finish_active_jobs. All queue writes
        still compare the original fence, and owner Stop takes precedence.
        Only the timed-out drain cancels active tasks; a late claim release
        must not interrupt a different job's paid response persistence.
        """
        for job in jobs:
            project_id = str(job.get("project_id") or "").strip()
            job_key = str(job.get("job_key") or job.get("id") or "").strip()
            if not project_id or not job_key:
                continue
            target_phase = int(job.get("target_phase") or 0)
            active_phase = int(job.get("active_phase") or target_phase or 0) or target_phase
            existing_payload = job.get("payload")
            interrupt_payload = dict(existing_payload) if isinstance(existing_payload, dict) else {}
            # Clear dispatch_revision so the post-deploy worker (new git SHA)
            # can claim immediately. Without this, live ops saw rows stuck
            # queued forever after every Railway rolling deploy.
            interrupt_payload = _clear_dispatch_revision_metadata(interrupt_payload)
            interrupt_payload["_clear_dispatch_revision_metadata"] = True
            interrupt_payload["interrupted_at"] = _utc_iso()
            interrupt_payload["interrupted_by"] = WORKER_NAME
            interrupt_payload["interrupt_signal"] = signal_name
            interrupt_payload["wait_reason"] = "shutdown_requeue"
            try:
                current = None
                try:
                    current = await _current_job_row(persistence, project_id, job_key)
                except Exception:
                    current = job
                if await _hold_if_user_stopped(
                    persistence,
                    current if isinstance(current, dict) else job,
                    project_id=project_id,
                    job_key=job_key,
                    target_phase=target_phase,
                    active_phase=active_phase,
                    progress=int((current or job).get("progress") or 0)
                    if isinstance(current or job, dict)
                    else 0,
                    payload=interrupt_payload,
                    message="Stopped by user",
                    owner_user_id=str(job.get("owner_user_id") or "").strip() or None,
                    owner_email=str(job.get("owner_email") or "").strip() or None,
                ):
                    continue
                initial_launch_blocked = _authorized_initial_storyatom_launch(job)
                if initial_launch_blocked:
                    # The terminal permit cannot be handed to another worker.
                    # Stop the owning task before flushing its closed SQLite
                    # checkpoint, and retain this fence until the final write.
                    owned_task = next((task for task, owned_job in in_flight_jobs.items()
                                       if owned_job is job), None)
                    if owned_task is not None and not owned_task.done():
                        owned_task.cancel()
                        await asyncio.gather(owned_task, return_exceptions=True)
                    interrupt_payload = _initial_launch_reconciliation_payload(
                        job, interrupt_payload, reason="worker_shutdown_interrupted",
                    )
                    interrupt_payload["wait_reason"] = "launch_outcome_reconciliation"
                    interrupt_payload["checkpointPreserved"] = False
                    launch_project_dir = str(job.get("_storyatom_launch_project_dir") or "").strip()
                    from workers.checkpoint_publication_bridge import registered_checkpoint_job
                    if launch_project_dir and not registered_checkpoint_job(job):
                        async def _launch_shutdown_sync_heartbeat(snapshot: dict[str, int]) -> None:
                            if not await _heartbeat_claimed_job(
                                persistence, job, project_id=project_id, job_key=job_key,
                                progress=int((current or job).get("progress") or 0),
                                message="Saving interrupted Story Atom launch checkpoint",
                                active_phase=active_phase, target_phase=target_phase,
                            ):
                                raise ProjectFenceOwnershipLost(
                                    f"project fence lost during launch shutdown sync for {project_id}/{job_key}"
                                )
                        await _launch_shutdown_sync_heartbeat({})
                        try:
                            await persistence.sync_project_tree(
                                Path(launch_project_dir), include_story_atom_store=True,
                                heartbeat=_launch_shutdown_sync_heartbeat,
                            )
                            interrupt_payload["checkpointPreserved"] = True
                        except ProjectFenceOwnershipLost:
                            raise
                        except Exception as sync_exc:
                            interrupt_payload["checkpointSyncError"] = type(sync_exc).__name__
                            log_exception(LOGGER, "worker_initial_launch_shutdown_sync_failed", sync_exc,
                                          project_id=project_id, job_key=job_key)
                # Mirror the subprocess -15/-2 requeue path (status='queued',
                # progress=0, worker_name cleared). update_pipeline_job zeros
                # attempt_count and clears next_eligible_at on the 'queued'
                # branch, so the next worker gets a fresh claim without
                # dead-letter pressure.
                await _transition_claimed_job(
                    persistence,
                    job,
                    project_id=project_id,
                    job_key=job_key,
                    status="error" if initial_launch_blocked else "queued",
                    progress=0,
                    message=_INITIAL_LAUNCH_RECONCILIATION_MESSAGE if initial_launch_blocked else (
                        "Interrupted by worker shutdown — requeued for the next "
                        "worker (revision pin cleared)."
                    ),
                    active_phase=active_phase,
                    target_phase=target_phase,
                    cancel_requested=False,
                    payload=interrupt_payload,
                )
                log_event(
                    LOGGER,
                    logging.WARNING,
                    "worker_initial_launch_shutdown_stopped" if initial_launch_blocked else "worker_shutdown_job_requeued",
                    worker_name=WORKER_NAME,
                    project_id=project_id,
                    job_key=job_key,
                    target_phase=target_phase,
                    signal=signal_name,
                )
            except Exception as exc:  # pragma: no cover - best-effort shutdown drain
                log_exception(
                    LOGGER,
                    "worker_shutdown_requeue_failed",
                    exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    job_key=job_key,
                )
        if cancel_active:
            for task in list(active_tasks):
                task.cancel()

    async def _finish_and_requeue_on_shutdown(signal_name: str) -> None:
        from workers.shutdown import finish_active_jobs

        async def heartbeat() -> None:
            _note_claim_loop_tick()
            await _publish_rep_health_if_due()
            await _publish_worker_heartbeat_if_due()

        jobs = await finish_active_jobs(in_flight_jobs,
            timeout_seconds=WORKER_SHUTDOWN_FINISH_TIMEOUT_SECONDS, heartbeat=heartbeat)
        await _drain_and_requeue_on_shutdown(jobs, signal_name)

    def _initiate_graceful_shutdown(signal_name: str) -> None:
        if shutdown_event.is_set():
            # A second signal (Railway escalating, or a double Ctrl-C). Let
            # the default disposition / pending SIGKILL take over instead of
            # re-draining — the first drain is already in flight.
            return
        shutdown_state["signal"] = signal_name
        # Stop new claims immediately. Existing tasks retain their leases and
        # sidecar until they finish, or the bounded completion interval expires.
        shutdown_event.set()
        log_event(
            LOGGER,
            logging.WARNING,
            "worker_shutdown_initiated",
            worker_name=WORKER_NAME,
            signal=signal_name,
            in_flight=len(in_flight_jobs),
        )
        shutdown_state["task"] = loop.create_task(
            _finish_and_requeue_on_shutdown(signal_name)
        )

    loop = asyncio.get_running_loop()
    for _shutdown_sig, _shutdown_sig_name in (
        (signal.SIGTERM, "SIGTERM"),
        (signal.SIGINT, "SIGINT"),
    ):
        try:
            loop.add_signal_handler(
                _shutdown_sig,
                _initiate_graceful_shutdown,
                _shutdown_sig_name,
            )
        except (NotImplementedError, RuntimeError):
            # add_signal_handler is unavailable on the Windows event loop (and
            # inside some embedded loops). Fall back to the process-global
            # signal.signal, hopping back onto the loop thread so the async
            # drain runs safely. This keeps local dev on Windows shutting down
            # cleanly instead of orphaning jobs.
            try:
                signal.signal(
                    _shutdown_sig,
                    lambda _signum, _frame, _name=_shutdown_sig_name: loop.call_soon_threadsafe(
                        _initiate_graceful_shutdown, _name
                    ),
                )
            except (ValueError, OSError, RuntimeError):
                # Non-main thread or an unsupported signal on this platform.
                # Best effort only — the subprocess -15/-2 requeue path in
                # run_claimed_job remains the backstop.
                log_event(
                    LOGGER,
                    logging.WARNING,
                    "worker_shutdown_handler_unavailable",
                    worker_name=WORKER_NAME,
                    signal=_shutdown_sig_name,
                )

    from observability.projector import run_projector
    projector_stop = asyncio.Event()
    projector_task = asyncio.create_task(run_projector(persistence, projector_stop))
    try:
        while not shutdown_event.is_set():
            _note_claim_loop_tick()
            _WORKER_RUNTIME_STATUS["active_jobs"] = len(active_tasks)
            await _publish_rep_health_if_due()
            await _publish_worker_heartbeat_if_due()
            await _purge_expired_privacy_data_if_due()
            last_claim_prerequisite_report = report_claim_prerequisites_if_due(
                last_claim_prerequisite_report
            )
            if local_claims_blocked:
                await asyncio.sleep(max(POLL_INTERVAL_SECONDS, 5.0))
                continue
            if not replicate_token or not xai_key:
                await asyncio.sleep(max(POLL_INTERVAL_SECONDS, 5.0))
                continue
            now = time.monotonic()
            if now - last_leftover_repair >= leftover_repair_gap:
                last_leftover_repair = now
                await repair_orphaned_generating_jobs(persistence)
            if now - last_stale_running_repair >= STALE_RUNNING_REPAIR_INTERVAL_SECONDS:
                last_stale_running_repair = now
                await repair_stale_running_jobs(persistence)
                await repair_wedged_cancel_requested_jobs(persistence)
                await repair_orphaned_prelaunch_jobs(persistence)
                # Ride the repair cadence rather than adding a poll-rate query.
                await _report_unclaimable_queue_if_due()
            await slot_sem.acquire()
            if shutdown_event.is_set():
                # A shutdown signal landed while we were parked waiting for a
                # slot. Hand the slot back and stop claiming; the drain task
                # requeues whatever is still in flight.
                slot_sem.release()
                break
            try:
                # Pass WORKER_ORIGIN to the claim RPC so the filter added in
                # migration 20260429030000_claim_rpc_worker_origin_filter.sql
                # keeps local-dev workers from stealing deploy jobs (and vice
                # versa). The follow-up deploy-origin alias migration lets
                # deploy-hermetic-v2 reclaim historical deploy/untagged rows
                # without opening the local-dev lane.
                from workers.av_audit import av_worker_capabilities
                if av_worker_capabilities(WORKER_ORIGIN):
                    await _with_transient_supabase_retry(
                        lambda: persistence.rpc('morpheuswire_reconcile_stopped_av_audits', {}),
                        operation_name='reconcile_stopped_av_audits',
                    )
                if shutdown_event.is_set():
                    slot_sem.release()
                    break
                job = await _with_transient_supabase_retry(
                    lambda: persistence.claim_pipeline_job(
                        WORKER_NAME,
                        worker_origin=WORKER_ORIGIN,
                        worker_revision=WORKER_BUILD_REVISION,
                        capabilities=av_worker_capabilities(WORKER_ORIGIN),
                    ),
                    operation_name="claim_pipeline_job",
                )
                _note_worker_supabase_ok()
            except Exception as exc:
                slot_sem.release()
                _note_worker_supabase_failure()
                if _is_transient_supabase_error(exc):
                    log_exception(
                        LOGGER,
                        "worker_claim_transient_supabase_failed",
                        exc,
                        level=logging.WARNING,
                    )
                    # The breaker opens after N consecutive failures; the
                    # heartbeat row it is published to lives in the database
                    # that is unreachable, so say it out loud instead.
                    if _worker_runtime_breaker_state() == "open":
                        await _dispatch_worker_alert(
                            "ERROR",
                            "worker_supabase_unreachable",
                            consecutive_failures=int(
                                _WORKER_RUNTIME_STATUS.get("consecutive_supabase_failures") or 0
                            ),
                            error_type=type(exc).__name__,
                        )
                    await asyncio.sleep(max(POLL_INTERVAL_SECONDS, 5.0))
                    continue
                raise
            if not job:
                slot_sem.release()
                await _maybe_sweep_gate_reminders(persistence)
                await asyncio.sleep(POLL_INTERVAL_SECONDS)
                continue
            if not _job_matches_worker_revision(job):
                if _is_rescue_claim(job):
                    # The SQL relaxed-running branch handed us a row whose
                    # dispatch_revision points at a dead deploy. Strip the
                    # pin and adopt the run instead of bouncing it back to
                    # queued — without this, the release path would loop
                    # the row in/out of queued every cooldown window.
                    job = await _adopt_rescue_claim(persistence, job)
                else:
                    await _release_stale_revision_claim(persistence, job)
                    slot_sem.release()
                    await asyncio.sleep(POLL_INTERVAL_SECONDS)
                    continue
            # Fix 6 / M5 — per-row attempt cap + exponential backoff +
            # dead-letter. The RPC has already flipped the row to
            # status='running', so we must decide here whether this claim
            # actually gets to spawn a subprocess. Returns None when the row
            # was dead-lettered or released back to queued; returns the
            # (possibly-updated) job otherwise. See
            # `_enforce_reclaim_policy_on_claim` for the full state table.
            policied_job = await _enforce_reclaim_policy_on_claim(persistence, job)
            if policied_job is None:
                slot_sem.release()
                await asyncio.sleep(POLL_INTERVAL_SECONDS)
                continue
            job = policied_job
            if shutdown_event.is_set():
                # A claim RPC can finish after SIGTERM. Return this unstarted
                # claim without cancelling the jobs currently draining.
                await _drain_and_requeue_on_shutdown([job], str(shutdown_state['signal']), cancel_active=False)
                slot_sem.release()
                break
            # Only a claim that survives the revision and reclaim gates counts
            # as "this worker is working" — a row we claimed and immediately
            # released is exactly the stall the diagnostic looks for.
            last_successful_claim = time.monotonic()
            _WORKER_RUNTIME_STATUS["last_successful_claim"] = last_successful_claim
            in_flight = len(active_tasks) + 1
            log_event(
                LOGGER,
                logging.INFO,
                "worker_job_claimed",
                worker_name=WORKER_NAME,
                job_key=str(job.get("job_key") or ""),
                project_id=str(job.get("project_id") or ""),
                target_phase=int(job.get("target_phase") or 0),
                in_flight=in_flight,
                max_concurrent_jobs=MAX_CONCURRENT_JOBS,
            )
            task = asyncio.create_task(_supervise_job(job))
            active_tasks.add(task)
            # Remember the job dict so a shutdown signal can requeue this row.
            in_flight_jobs[task] = job

            def _on_done(t: asyncio.Task[None]) -> None:
                active_tasks.discard(t)
                in_flight_jobs.pop(t, None)
                slot_sem.release()

            task.add_done_callback(_on_done)
    finally:
        # On a signalled shutdown, let the drain finish requeuing owned rows
        # and cancelling the in-flight subprocesses first — but bounded, so a
        # wedged Supabase PATCH can't hold us past Railway's SIGKILL grace
        # window. shield() keeps the timeout from cancelling a mid-requeue
        # write; we just stop waiting on it.
        shutdown_task = shutdown_state.get("task")
        if shutdown_task is not None:
            with suppress(Exception):
                await asyncio.wait_for(
                    asyncio.shield(shutdown_task),
                    timeout=WORKER_SHUTDOWN_FINISH_TIMEOUT_SECONDS + WORKER_SHUTDOWN_DRAIN_TIMEOUT_SECONDS,
                )
        if health_server is not None:
            health_server.close()
            with suppress(Exception):
                await health_server.wait_closed()
        # Drain in-flight jobs on shutdown so Railway restarts don't leave
        # orphaned "running" rows that only age out via the 5-min reclaim
        # window baked into claim_morpheuswire_pipeline_job. On a signalled
        # shutdown the rows are already requeued by the drain, so cancel the
        # supervise tasks (killing their subprocesses) instead of waiting out
        # full-length jobs; otherwise fall back to the historical wait-drain.
        if active_tasks:
            if shutdown_event.is_set():
                for task in list(active_tasks):
                    task.cancel()
            await asyncio.gather(*active_tasks, return_exceptions=True)
        projector_stop.set()
        try:
            await asyncio.wait_for(projector_task, timeout=12)
        except (TimeoutError, asyncio.CancelledError):
            projector_task.cancel()
            await asyncio.gather(projector_task, return_exceptions=True)
        # Let the fire-and-forget persistence syncs (checkpoint, manifest,
        # graph snapshot) finish before asyncio.run() cancels every task on
        # its way out; a sync cut off here is the durable copy a restarted
        # worker hydrates from. Bounded so a wedged upload cannot hold exit.
        with suppress(Exception):
            from persistence.runtime import drain_background_persistence

            await drain_background_persistence(timeout=WORKER_SHUTDOWN_DRAIN_TIMEOUT_SECONDS)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        # Quiesce the persistence module's background loop before the
        # asyncio.run() context tears down its executor — otherwise a
        # late checkpoint/manifest/graph-snapshot sync race fires
        # RuntimeError("cannot schedule new futures after shutdown")
        # on the way out (logged as `checkpoint_sync_failed`).
        try:
            from persistence.runtime import shutdown_persistence

            shutdown_persistence()
        except Exception:  # noqa: bare-except-ok
            pass
