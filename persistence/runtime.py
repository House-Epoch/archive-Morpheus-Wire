from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx

from persistence.client import SupabaseSettings
from persistence.graph_snapshots import (
    MORPHEUSWIRE_GRAPH_SNAPSHOTS_TABLE,
    _lift_world_lock_pre_persist,
    _strip_null_bytes,
)
from persistence.grants import (
    ACCESS_GRANTS_TABLE,
    TRIAL_INVITE_TOKENS_TABLE,
    Grants,
    is_grant_active,
    normalize_email,
)
from persistence.pipeline_jobs import (
    _UNSET,
    _Unset,
    _current_service_build_revision,
    _pipeline_payload_revision,
    _preserve_pipeline_payload_metadata,
)
from persistence.pipeline_events import MORPHEUSWIRE_PIPELINE_EVENTS_TABLE
from persistence.pipeline_reports import PipelineReports, MORPHEUSWIRE_PIPELINE_REPORTS_TABLE
from persistence.projects import (
    MORPHEUSWIRE_PROJECTS_TABLE,
    USER_PROJECTS_TABLE,
    USER_PROJECT_APPROVAL_COLUMNS,
    is_morpheuswire_project_slug_conflict,
    project_metadata_from_dir,
    stable_project_slug,
)
from persistence.teams import (
    MORPHEUSWIRE_TEAM_MEMBERS_TABLE,
    MORPHEUSWIRE_TEAMS_TABLE,
    TEAM_COLUMNS,
    TEAM_MEMBER_COLUMNS,
    TEAM_ROLES,
    Teams,
    normalize_team_role,
    stable_team_slug,
)
from persistence.assets import (
    ASSET_SCAFFOLD_KINDS,
    MORPHEUSWIRE_PROJECT_ASSETS_TABLE,
    MORPHEUSWIRE_PROJECT_EXPORTS_TABLE,
    AssetCacheCorruption,
    Assets,
    _normalize_rel_path,
    _parse_iso_timestamp_seconds,
    guess_asset_kind,
    should_persist_rel_path,
)
from persistence.alpha import (
    ALPHA_FEEDBACK_COLUMNS,
    ALPHA_FEEDBACK_TABLE,
    BETA_SIGNUP_COLUMNS,
    BETA_SIGNUPS_TABLE,
    CONTACT_REQUEST_COLUMNS,
    CONTACT_REQUESTS_TABLE,
    Alpha,
    AlphaFeedback,
    BetaSignups,
    ContactRequests,
    Whitelist,
    normalize_public_email,
    normalize_request_status,
)
from persistence.usage import (
    MODEL_PRICING_COLUMNS,
    MORPHEUSWIRE_MODEL_PRICING_TABLE,
    MORPHEUSWIRE_RESOLVE_TEAM_QUOTA_RPC,
    MORPHEUSWIRE_TEAM_USAGE_MTD_RPC,
    MORPHEUSWIRE_TOKEN_USAGE_TABLE,
    MORPHEUSWIRE_USAGE_ALERTS_TABLE,
    MORPHEUSWIRE_USAGE_JOBS_TABLE,
    MORPHEUSWIRE_USAGE_QUOTAS_TABLE,
    TOKEN_REQUEST_KINDS,
    TOKEN_USAGE_COLUMNS,
    USAGE_ALERT_COLUMNS,
    USAGE_ALERT_SEVERITIES,
    USAGE_JOB_COLUMNS,
    USAGE_JOB_STATUSES,
    USAGE_QUOTA_COLUMNS,
    Usage,
    normalize_token_request_kind,
    normalize_usage_alert_severity,
    normalize_usage_job_status,
)
from core.logging import configure_logging, log_event, log_exception

LOGGER = configure_logging("morpheuswire-runtime")

# Sentinel project_id for system-scoped events (boot failures, auth errors,
# gateway-wide issues) so they remain queryable in morpheuswire_pipeline_events
# instead of being silently dropped by the sink drain.
SYSTEM_SCOPE_PROJECT_ID = "__system__"
MORPHEUSWIRE_PROJECT_MEMBERSHIPS_TABLE = "morpheuswire_project_memberships"
DEFAULT_GRAPH_SYNC_TTL_SECONDS = max(0, int(os.getenv("MORPHEUSWIRE_GRAPH_SYNC_TTL_SECONDS") or "5"))
_GRAPH_SYNC_CACHE: dict[str, dict[str, Any]] = {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def prefer_remote_graph_source() -> bool:
    """Prefer Supabase graph snapshots over local disk for web/cloud hosts.

    Web service role always prefers remote. See ``core.storage_policy``.
    """
    from core.storage_policy import prefer_remote_graph_source as _policy

    return _policy()


class SupabasePersistence(Alpha):
    def __init__(self, settings: SupabaseSettings, *, http_client: httpx.AsyncClient | None = None) -> None:
        super().__init__(settings, http_client=http_client)
        # Per-project hydration lock. When N concurrent callers all try
        # to hydrate the same project before the directory exists,
        # they each see `project_dir.exists() == False`, fall through
        # to the download loop, and each pulls every asset from Supabase
        # Storage — so prod logs show the same prompt/reference JSON being
        # fetched 20+ times in a <100ms window. Holding a per-project
        # asyncio.Lock around hydrate_project_tree collapses that
        # fan-out into a single download pass.
        # Each entry: (lock, last_used_monotonic). Idle, unlocked entries
        # older than _HYDRATE_LOCKS_TTL_SECONDS are pruned when the registry
        # grows beyond _HYDRATE_LOCKS_MAX_SIZE.
        self._hydrate_locks: dict[str, tuple[asyncio.Lock, float]] = {}
        self._hydrate_registry_lock = asyncio.Lock()


_PERSISTENCE: SupabasePersistence | None = None


# ----------------------------------------------------------------------
# Event-log sink: a lock-free asyncio.Queue + a single drain task that
# forwards payloads from core.logging.log_event / log_exception into
# SupabasePersistence.append_pipeline_event. Runs in whichever event loop
# install_pipeline_event_sink() was called from (worker main loop or
# web_gateway startup). Bounded so a log storm can't balloon memory.
# ----------------------------------------------------------------------

_EVENT_SINK_QUEUE: asyncio.Queue[dict[str, Any]] | None = None
_EVENT_SINK_TASK: asyncio.Task[None] | None = None
_EVENT_SINK_LOOP: asyncio.AbstractEventLoop | None = None

# Tracks events silently dropped when the sink queue is full.
# Exposed for the health endpoint via get_events_dropped_count().
_events_dropped: int = 0
_events_dropped_last_logged: float = 0.0  # monotonic seconds of last WARNING
_EVENTS_DROPPED_LOG_INTERVAL: float = 60.0  # log at most once per 60 s

_sink_logger = logging.getLogger("persistence.runtime.sink")


async def _event_sink_drain(persistence: SupabasePersistence, queue: asyncio.Queue) -> None:
    while True:
        try:
            payload = await queue.get()
        except asyncio.CancelledError:
            return
        try:
            fields = payload.get("fields") or {}
            if not isinstance(fields, dict):
                fields = {"value": fields}
            project_id = payload.get("project_id") or fields.get("project_id") or ""
            if not project_id:
                # System-scoped events (boot failures, auth errors, config
                # problems, gateway-wide issues) carry no project_id. Persist
                # them under a sentinel so they remain queryable from the
                # `morpheuswire_pipeline_events` table — operators can filter
                # via `WHERE project_id = '__system__'`. The previous behavior
                # silently dropped them, leaving Railway stdout as the only
                # surface (no SQL search, no Worker Overlay deep-link).
                project_id = SYSTEM_SCOPE_PROJECT_ID
            details = {k: v for k, v in fields.items() if k not in {"message", "project_id"}}
            await persistence.append_pipeline_event(
                project_id=str(project_id),
                event=str(payload.get("event") or ""),
                level=str(payload.get("level") or "info"),
                job_key=str(fields.get("job_key") or "") or None,
                run_id=str(fields.get("run_id") or "") or None,
                phase=str(fields.get("phase") or "") or None,
                stage=str(fields.get("stage") or "") or None,
                kind=str(fields.get("kind") or "") or None,
                item_id=str(fields.get("item_id") or fields.get("frame_id") or fields.get("asset_id") or "") or None,
                message=str(payload.get("message") or "")[:2000] or None,
                error_type=str(payload.get("error_type") or "") or None,
                details=details,
                repeat_count=payload.get("repeat_count"),
                last_seen_at=payload.get("last_seen_at"),
                dedup_key=payload.get("dedup_key"),
            )
        except Exception:  # noqa: bare-except-ok
            # Observability path — never let a persistence failure bubble.
            pass
        finally:
            with suppress_exception():
                queue.task_done()


class suppress_exception:
    """Tiny re-implementation of contextlib.suppress(Exception) so we don't
    import contextlib just for one use in the event-sink drain.

    Suppresses Exception subclasses only — KeyboardInterrupt and SystemExit
    inherit from BaseException directly and must propagate so a Ctrl-C or
    `sys.exit()` from a nested context still terminates the process. The
    previous `return True` swallowed *everything*, including operator
    interrupts, which made the worker hang on shutdown.
    """

    def __enter__(self) -> None:
        return None

    def __exit__(self, exc_type, exc, tb) -> bool:
        return exc_type is not None and issubclass(exc_type, Exception)


def install_pipeline_event_sink(
    loop: asyncio.AbstractEventLoop | None = None,
    *,
    max_queued: int = 512,
) -> None:
    """Wire core.logging -> SupabasePersistence.append_pipeline_event.

    Safe to call multiple times; later calls are no-ops. The sink drains on
    whichever event loop is running (or supplied). Logs above WARNING get
    forwarded; DEBUG/INFO stay in stdout only.
    """
    global _EVENT_SINK_QUEUE, _EVENT_SINK_TASK, _EVENT_SINK_LOOP
    if _EVENT_SINK_TASK is not None and not _EVENT_SINK_TASK.done():
        return
    persistence = get_persistence_client()
    if persistence is None:
        return
    resolved_loop = loop or asyncio.get_event_loop()
    _EVENT_SINK_LOOP = resolved_loop
    _EVENT_SINK_QUEUE = asyncio.Queue(maxsize=max_queued)
    _EVENT_SINK_TASK = resolved_loop.create_task(
        _event_sink_drain(persistence, _EVENT_SINK_QUEUE)
    )

    # core.logging is imported at the top of this module; reach back in
    # and register the sink closure. The closure pushes into the queue
    # without awaiting, so log_event stays non-blocking for callers.
    from core.logging import set_persistent_event_sink

    def _sink(payload: dict[str, Any]) -> None:
        queue = _EVENT_SINK_QUEUE
        target_loop = _EVENT_SINK_LOOP
        if queue is None or target_loop is None:
            return
        try:
            # put_nowait is safe because we never await here. Drop the event
            # if the queue is full — that's the bounded-memory guarantee.
            queue.put_nowait(payload)
        except asyncio.QueueFull:
            import time as _time
            global _events_dropped, _events_dropped_last_logged
            _events_dropped += 1
            now = _time.monotonic()
            if now - _events_dropped_last_logged >= _EVENTS_DROPPED_LOG_INTERVAL:
                _events_dropped_last_logged = now
                _sink_logger.warning(
                    "Event sink queue full — %d event(s) dropped so far. "
                    "Last dropped event type: %s",
                    _events_dropped,
                    payload.get("event_type", "<unknown>"),
                )
            return
        except RuntimeError:
            # Loop is closed or this callback ran on the wrong thread. Let
            # call_soon_threadsafe do the handoff in that case.
            try:
                target_loop.call_soon_threadsafe(_safe_put, queue, payload)
            except Exception as _exc:
                LOGGER.debug("call_soon_threadsafe handoff failed: %s", _exc, exc_info=True)

    set_persistent_event_sink(_sink)


def _safe_put(queue: asyncio.Queue, payload: dict[str, Any]) -> None:
    try:
        queue.put_nowait(payload)
    except Exception as _exc:
        LOGGER.debug("Event sink queue put failed: %s", _exc, exc_info=True)


def get_events_dropped_count() -> int:
    """Return the cumulative count of events dropped due to a full sink queue."""
    return _events_dropped


def get_persistence_client(http_client: httpx.AsyncClient | None = None) -> SupabasePersistence | None:
    global _PERSISTENCE
    settings = SupabaseSettings.from_env()
    if settings is None:
        return None
    if _PERSISTENCE is None:
        _PERSISTENCE = SupabasePersistence(settings, http_client=http_client)
        return _PERSISTENCE
    if http_client is not None and _PERSISTENCE.client is not http_client:
        _PERSISTENCE = SupabasePersistence(settings, http_client=http_client)
    return _PERSISTENCE


def fetch_graph_snapshot_sync(
    project_id: str,
    *,
    snapshot_kind: str = "current",
) -> dict[str, Any] | None:
    settings = SupabaseSettings.from_env()
    if settings is None:
        return None
    headers = {
        "apikey": settings.service_role_key,
        "Authorization": f"Bearer {settings.service_role_key}",
    }
    params = {
        "project_id": f"eq.{project_id}",
        "snapshot_kind": f"eq.{snapshot_kind}",
        "select": "project_id,snapshot_kind,graph,graph_checksum,metadata,updated_at",
        "limit": "1",
    }
    with httpx.Client(timeout=30.0) as client:
        response = client.get(
            f"{settings.url}/rest/v1/{MORPHEUSWIRE_GRAPH_SNAPSHOTS_TABLE}",
            params=params,
            headers=headers,
        )
        response.raise_for_status()
        rows = response.json()
    return rows[0] if isinstance(rows, list) and rows else None


def sync_graph_snapshot_to_local(project_dir: Path, *, force: bool = False) -> bool:
    # Story Atom's package plus Morpheus production state are hydrated from
    # project assets/Object Storage. Never recreate a narrative-v5 runtime
    # mirror merely because a migration-era snapshot row still exists.
    try:
        from pipeline.storyatom.v15_graph import find_sandbox_dir

        if find_sandbox_dir(project_dir) is not None:
            return False
    except Exception:  # noqa: BLE001 - preserve legacy hydration on uncertainty
        pass
    if not prefer_remote_graph_source():
        return False

    graph_path = project_dir / "graph" / "narrative_graph.json"
    cache_key = str(project_dir.resolve())
    cache_entry = _GRAPH_SYNC_CACHE.get(cache_key) or {}
    if (
        not force
        and graph_path.exists()
        and cache_entry
        and (time.monotonic() - float(cache_entry.get("fetched_at") or 0.0)) < DEFAULT_GRAPH_SYNC_TTL_SECONDS
    ):
        return False

    try:
        snapshot = fetch_graph_snapshot_sync(project_dir.name)
    except Exception as exc:
        log_exception(
            LOGGER,
            "supabase_graph_snapshot_sync_failed",
            exc,
            project_id=project_dir.name,
        )
        return False

    if not snapshot:
        return False

    graph_payload = snapshot.get("graph")
    if not isinstance(graph_payload, dict):
        return False

    raw = json.dumps(graph_payload, indent=2) + "\n"
    checksum = str(snapshot.get("graph_checksum") or hashlib.sha256(raw.encode("utf-8")).hexdigest())
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    # BEFORE the legacy checksum short-circuit below, not after. Every volume
    # this change exists to repair is ALREADY in the state that short-circuit
    # catches: earlier versions synced the legacy file faithfully, so it
    # matches the snapshot, while the v5 file is still the scaffold. Running
    # the v5 repair after the early return would heal nothing until the remote
    # graph happened to change for some unrelated reason, and force=True does
    # not bypass the checksum return either.
    v5_synced = _sync_snapshot_to_local_v5(project_dir, graph_payload)
    if graph_path.exists():
        existing_raw = graph_path.read_text(encoding="utf-8")
        existing_checksum = hashlib.sha256(existing_raw.encode("utf-8")).hexdigest()
        if existing_checksum == checksum:
            _GRAPH_SYNC_CACHE[cache_key] = {
                "checksum": checksum,
                "fetched_at": time.monotonic(),
            }
            return v5_synced

    graph_path.write_text(raw, encoding="utf-8")
    _GRAPH_SYNC_CACHE[cache_key] = {
        "checksum": checksum,
        "fetched_at": time.monotonic(),
    }
    return True


def _write_v5_only(v5_path: Path, graph_payload: dict) -> None:
    """Atomically write the canonical v5 graph, leaving the legacy mirror alone.

    Same temp-then-replace discipline as
    persistence.graph_snapshots.write_local_graph_files, minus that helper's
    legacy dual-write: the caller owns graph/narrative_graph.json and compares
    its checksum immediately after we return, so rewriting those bytes here
    would make the comparison read what we just wrote and cost a redundant
    write on every sync.
    """
    v5_path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(graph_payload, indent=2, ensure_ascii=False) + "\n"
    tmp = v5_path.with_suffix(v5_path.suffix + ".tmp")
    tmp.write_text(raw, encoding="utf-8")
    tmp.replace(v5_path)


def _sync_snapshot_to_local_v5(project_dir: Path, graph_payload: dict) -> bool:
    """Land the remote snapshot on the CANONICAL graph-v5 path too.

    sync_graph_snapshot_to_local only ever wrote graph/narrative_graph.json.
    Everything the Studio actually gates on reads the v5 file instead --
    load_graph_v5, _graph_facts, ensemble_phase_status, direct_outline_scenes
    -- so on a web/sidecar host the v5 copy was only ever populated by the
    project-assets hydrate and never refreshed from the authoritative
    snapshot. A project whose sidecar spawned before atom_outline finished
    kept its zero-scene scaffold v5 graph permanently: the Outline tab showed
    "Outline is generating" with 0 scene cards and the phase status resolved
    to `onboarding` (progress 2) forever, while creative_output/atom_outline.md
    and bible/*.json -- files that did NOT exist locally at spawn, so the
    hydrate downloaded them -- carried the full ten-scene outline. Observed
    live 2026-07-26 on a fresh project after the listing-sync fix (#238).

    Never downgrade, and ties belong to local: a snapshot that is not
    STRICTLY richer than the local file is refused via graph_content_score,
    the same guard graph_snapshots.py already uses to stop an empty shell
    clobbering a completed graph. That keeps a mid-render local graph
    (carrying stamps not yet pushed) from being rolled back by an older
    snapshot.
    """
    try:
        from persistence.graph_snapshots import graph_content_score
    except Exception:  # noqa: BLE001 - never break the legacy sync
        return False

    v5_path = project_dir / "graph" / "narrative_graph.v5.json"
    try:
        from pipeline.storyatom.legacy_v5 import story_atom_owns_project

        if story_atom_owns_project(project_dir):
            return False
        if int(graph_payload.get("schema_version") or 0) != 5:
            # Legacy-shaped snapshot: the v5 file is not ours to write.
            return False
        # A missing or unreadable local v5 is healed unconditionally.
        # load_graph_v5 returns {} for an unparseable file, which reads to the
        # Studio as "not a direct project" -- leaving that in place would
        # preserve a broken workspace we can repair for free.
        if not v5_path.is_file():
            _write_v5_only(v5_path, graph_payload)
            return True
        try:
            local = json.loads(v5_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _write_v5_only(v5_path, graph_payload)
            return True
        if local == graph_payload:
            return False
        # STRICTLY richer, not >=. Equal score does NOT mean equal content:
        # patch_direct_graph_node writes a field edit locally and only then
        # schedules the remote persist, while workspace_graph.py forces a sync
        # in between. Ordinary Studio edits and freshly-written render stamps
        # leave graph_content_score untouched, so a >= guard would let the
        # stale remote payload tie and overwrite them -- and the pending
        # persist task would then upload the rolled-back graph.
        if graph_content_score(graph_payload) <= graph_content_score(local):
            return False
        _write_v5_only(v5_path, graph_payload)
        return True
    except Exception as exc:  # noqa: BLE001
        log_exception(
            LOGGER,
            "supabase_graph_snapshot_v5_sync_failed",
            exc,
            project_id=project_dir.name,
        )
        return False


# ---------------------------------------------------------------------------
# Background event loop for fire-and-forget persistence from synchronous
# pipeline code. The pipeline subprocess runs blocking helpers (store.save,
# checkpoint writes) many times per phase; blocking each one on
# asyncio.run(...) of a Supabase round-trip would add minutes to a long
# phase. A single long-lived daemon loop lets us schedule the round-trip
# without blocking the caller. Tasks still run in order of submission per
# project because httpx's async client pipelines per connection.
# ---------------------------------------------------------------------------
import threading as _bg_threading

_background_loop: "asyncio.AbstractEventLoop | None" = None
_background_loop_lock = _bg_threading.Lock()
# Set True from shutdown_persistence() before the host loop closes.
# Once True, _fire_and_forget becomes a no-op so we don't try to
# schedule new HTTP work on an executor that's tearing down — the
# observed RuntimeError("cannot schedule new futures after shutdown")
# came from a checkpoint sync racing the worker's asyncio.run() exit.
# All callers (schedule_graph_snapshot_sync / schedule_manifest_sync /
# schedule_checkpoint_sync) are best-effort observability; the next
# worker run's periodic sync_project_tree catches up.
_shutting_down: bool = False
# In-flight fire-and-forget futures scheduled onto the background loop. Tracked so
# shutdown_persistence() can DRAIN them before the loop is torn down — otherwise a
# snapshot still awaiting an httpx round-trip gets its loop closed mid-flight,
# raising "RuntimeError: Event loop is closed" (the graph_snapshot_sync_failed x32
# noise seen on direct orchestrator runs, which never called shutdown_persistence).
_inflight_futures: "set" = set()
_inflight_lock = _bg_threading.Lock()


def _get_background_loop() -> "asyncio.AbstractEventLoop":
    """Return a long-lived daemon event loop, starting it on first use."""
    global _background_loop
    with _background_loop_lock:
        if _background_loop is None or _background_loop.is_closed():
            loop = asyncio.new_event_loop()

            def _runner() -> None:
                asyncio.set_event_loop(loop)
                try:
                    loop.run_forever()
                finally:
                    loop.close()

            thread = _bg_threading.Thread(
                target=_runner,
                daemon=True,
                name="supabase-persistence-bg",
            )
            thread.start()
            _background_loop = loop
        return _background_loop


def shutdown_persistence(*, drain_timeout: float = 20.0) -> None:
    """Mark persistence shutting down and stop the background loop.

    Worker finally-blocks call this right before asyncio.run() returns.
    Subsequent _fire_and_forget calls become no-ops, and the daemon
    background loop is asked to stop so its run_forever() unwinds and
    the thread exits cleanly. Idempotent.
    """
    global _shutting_down
    _shutting_down = True
    # Drain in-flight fire-and-forget work (graph/manifest snapshot syncs) BEFORE
    # stopping the loop, so an awaiting httpx call isn't cut off with "Event loop
    # is closed". Bounded so a hung upload can never block process exit.
    with _inflight_lock:
        pending = [f for f in _inflight_futures if not f.done()]
    for fut in pending:
        try:
            fut.result(timeout=drain_timeout)
        except Exception:  # noqa: bare-except-ok - best-effort drain; never block exit
            pass
    with _background_loop_lock:
        loop = _background_loop
        if loop is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(loop.stop)
            except Exception:  # noqa: bare-except-ok
                pass


def _fire_and_forget(coro_factory) -> None:
    """Schedule ``coro_factory()`` to run without blocking the caller.

    Uses the current running loop if there is one (web handlers / async
    code), otherwise the dedicated background loop. Exceptions are logged
    by the coroutine itself — this helper never raises. Becomes a no-op
    once shutdown_persistence() has been called so we don't race the
    host loop's executor teardown.
    """
    if _shutting_down:
        return
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(coro_factory())
        return
    except RuntimeError:
        pass
    try:
        bg_loop = _get_background_loop()
        fut = asyncio.run_coroutine_threadsafe(coro_factory(), bg_loop)
        # Track the future so shutdown can drain in-flight work; auto-remove on done.
        with _inflight_lock:
            _inflight_futures.add(fut)
        fut.add_done_callback(
            lambda f: _inflight_futures.discard(f)  # noqa: bare-except-ok - set discard never raises
        )
    except Exception:
        logging.getLogger("SupabasePersistence").exception(
            "persistence_background_schedule_failed"
        )


def schedule_graph_snapshot_sync(
    project_dir: Path,
    *,
    reason: str = "pipeline_save",
) -> None:
    """Fire-and-forget upsert of the graph snapshot + `_fs/graph/narrative_graph.json`
    sync, triggered on every `GraphStore.save()` so the cloud copy is at
    most one in-flight write behind disk — instead of up to 30 s behind
    (the old worker mid-phase sync interval).

    Safe from both sync pipeline code and async web handlers. Swallows its
    own errors; logs under `graph_snapshot_sync_failed`.
    """
    persistence = get_persistence_client()
    if persistence is None:
        return

    async def _runner() -> None:
        try:
            from pipeline.storyatom.graph_edit import resolve_project_graph_path

            story_graph = resolve_project_graph_path(project_dir)
            if story_graph is not None:
                targets = [story_graph, project_dir / "graph" / "production_state.json"]
                for target in targets:
                    if target.is_file():
                        rel = target.relative_to(project_dir).as_posix()
                        await persistence.ensure_asset_synced(project_dir, rel, local_path=target)
                return
            await persistence.upsert_graph_snapshot(project_dir, reason=reason)
            # Narrative mirrors remain the compatibility path for old projects.
            for rel in (
                "graph/narrative_graph.v5.json",
                "graph/narrative_graph.json",
            ):
                target = project_dir / rel
                if target.exists() and target.is_file():
                    await persistence.ensure_asset_synced(
                        project_dir, rel, local_path=target
                    )
        except Exception:
            logging.getLogger("SupabasePersistence").exception(
                "graph_snapshot_sync_failed",
                extra={
                    "event": "graph_snapshot_sync_failed",
                    "project_id": project_dir.name,
                    "fields": {"reason": reason},
                },
            )

    _fire_and_forget(_runner)


def schedule_manifest_sync(
    project_dir: Path,
    *,
    reason: str = "phase_transition",
) -> None:
    """Fire-and-forget upload of `project_manifest.json` to Supabase
    Storage. Called from `advance_phase` / `mark_project_complete` so
    phase completion lands on Storage immediately instead of waiting
    for the worker's 30-second `sync_project_tree` pass.

    This is the second half of the integrity pair with
    `schedule_graph_snapshot_sync`: the graph has phase artifacts, the
    manifest has phase status flags — a mid-phase crash that lost the
    manifest but kept the graph used to leave production pods in a
    rebuild loop because catchup read the stub manifest and saw every
    phase as incomplete (see fix 74e696a). Syncing both together on
    every transition keeps the two in step.

    Safe from sync pipeline code and async web handlers.
    """
    persistence = get_persistence_client()
    if persistence is None:
        return

    async def _runner() -> None:
        try:
            target = project_dir / "project_manifest.json"
            if target.exists() and target.is_file():
                await persistence.ensure_asset_synced(
                    project_dir, "project_manifest.json", local_path=target
                )
        except Exception:
            logging.getLogger("SupabasePersistence").exception(
                "manifest_sync_failed",
                extra={
                    "event": "manifest_sync_failed",
                    "project_id": project_dir.name,
                    "fields": {"reason": reason},
                },
            )

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        try:
            asyncio.run(_runner())
        except Exception:
            logging.getLogger("SupabasePersistence").exception(
                "manifest_sync_failed",
                extra={
                    "event": "manifest_sync_failed",
                    "project_id": project_dir.name,
                    "fields": {"reason": reason, "mode": "blocking_sync"},
                },
            )
        return

    _fire_and_forget(_runner)


def schedule_checkpoint_sync(
    project_dir: Path,
    *,
    phase_number: int,
) -> None:
    """Fire-and-forget sync of `logs/pipeline/phase_N_checkpoint.json` to
    Supabase Storage immediately after the pipeline writes it. Without
    this, checkpoint writes only reach the cloud at the next
    `sync_project_tree` pass (~30 s). A worker crash between a checkpoint
    write and the next periodic sync would force the next worker to redo
    the work covered by that checkpoint.

    Safe from both sync pipeline code and async web handlers.
    """
    persistence = get_persistence_client()
    if persistence is None:
        return

    async def _runner() -> None:
        try:
            rel = f"logs/pipeline/phase_{int(phase_number)}_checkpoint.json"
            target = project_dir / rel
            if target.exists() and target.is_file():
                await persistence.ensure_asset_synced(
                    project_dir, rel, local_path=target
                )
        except Exception:
            logging.getLogger("SupabasePersistence").exception(
                "checkpoint_sync_failed",
                extra={
                    "event": "checkpoint_sync_failed",
                    "project_id": project_dir.name,
                    "fields": {"phase": int(phase_number)},
                },
            )

    _fire_and_forget(_runner)


def schedule_graph_persistence(
    project_dir: Path,
    *,
    operation: str,
    node_type: str,
    node_id: str,
    actor: str,
    payload: dict[str, Any] | None = None,
) -> None:
    persistence = get_persistence_client()
    if persistence is None:
        return

    async def _runner() -> None:
        try:
            from pipeline.storyatom.graph_edit import resolve_project_graph_path

            story_graph = resolve_project_graph_path(project_dir)
            await persistence.ensure_project(
                project_dir,
                include_graph_snapshot=story_graph is None,
            )
            await persistence.record_graph_op(
                project_id=project_dir.name,
                operation=operation,
                node_type=node_type,
                node_id=node_id,
                actor=actor,
                payload=payload,
            )
            if story_graph is not None:
                targets = [story_graph, project_dir / "graph" / "production_state.json"]
                for target in targets:
                    if target.is_file():
                        rel = target.relative_to(project_dir).as_posix()
                        await persistence.ensure_asset_synced(project_dir, rel, local_path=target)
                return
            await persistence.upsert_graph_snapshot(project_dir, reason=operation)
            # Sync the two coordination files that every downstream consumer
            # (worker hydration, web scaffold refresh) needs.  This makes local
            # dev behave identically to Railway: the graph + manifest are in
            # Supabase Storage immediately after every mutation.
            for rel in ("project_manifest.json", "graph/narrative_graph.json"):
                target = project_dir / rel
                if target.exists() and target.is_file():
                    await persistence.ensure_asset_synced(
                        project_dir, rel, local_path=target
                    )
        except Exception as exc:
            logging.getLogger("SupabasePersistence").exception(
                "graph persistence failed",
                extra={
                    "event": "graph_persistence_failed",
                    "project_id": project_dir.name,
                    "fields": {
                        "node_type": node_type,
                        "node_id": node_id,
                        "operation": operation,
                        "actor": actor,
                    },
                },
            )

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(_runner())
        return
    loop.create_task(_runner())
