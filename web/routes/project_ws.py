from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect


def _interval_env(name: str, default: float) -> float:
    try:
        value = float(str(os.getenv(name) or "").strip() or default)
    except ValueError:
        return default
    return value if value > 0 else default


# Shared poll cadence. These used to be per-connection: every websocket client
# ran its own 1s worker poll and 5s snapshot poll, and each worker poll fanned
# out to 6 Supabase reads on morpheuswire_pipeline_jobs plus one on
# worker_health_signals. N clients therefore multiplied identical queries
# N-fold. Measured live on railway-dev 2026-07-24: 8-14 pipeline_jobs reads/sec
# for two projects, which exhausted the Supabase connection pool and took the
# whole web pod down (even /healthz timed out).
#
# The poll now runs ONCE per project in a shared feed regardless of how many
# sockets are attached, so Supabase load is O(projects), not O(clients).
_WORKER_POLL_INTERVAL = _interval_env("MORPHEUSWIRE_WS_WORKER_POLL_SECONDS", 2.0)
_SNAPSHOT_POLL_INTERVAL = _interval_env("MORPHEUSWIRE_WS_SNAPSHOT_POLL_SECONDS", 30.0)
_ACTIVE_SNAPSHOT_POLL_INTERVAL = _interval_env(
    "MORPHEUSWIRE_WS_ACTIVE_SNAPSHOT_POLL_SECONDS", 5.0
)
# How often a connected client wakes to check the feed. Pure in-memory check,
# no network, so this stays tight for responsiveness.
_CLIENT_TICK_SECONDS = 1.0
_PROGRESSIVE_POLL_SECONDS = 2.0


@dataclass(frozen=True)
class ProjectWebSocketDependencies:
    ensure_project_dir: Callable[[str], Awaitable[Path]]
    set_project_context: Callable[[Path], Any]
    reset_project_context: Callable[[Any], None]
    log: Callable[..., None]
    workspace_snapshot: Callable[[str], Awaitable[dict[str, Any]]]
    project_workers_payload: Callable[[str], Awaitable[list[dict[str, Any]]]]
    get_project_asset_revision: Callable[[], int]
    get_project_asset_event: Callable[[], dict[str, Any] | None]
    bind_user_context: Callable[[WebSocket], Any] | None = None
    reset_user_context: Callable[[Any], None] | None = None
    progressive_run_events: Callable[[str, str, int, int, str], Awaitable[dict[str, Any] | None]] | None = None


class _ProjectFeed:
    """One polling loop per project, shared by every attached websocket.

    Holds the latest workspace snapshot and worker payload plus a monotonic
    `version` that increments whenever either changes. Clients read the cached
    values and never issue their own queries.
    """

    def __init__(self, project_id: str, project_dir: Path, deps: ProjectWebSocketDependencies) -> None:
        self._project_id = project_id
        self._project_dir = project_dir
        self._deps = deps
        self._refcount = 0
        self._task: asyncio.Task[None] | None = None
        self._ready = asyncio.Event()

        self.version = 0
        self.snapshot: dict[str, Any] | None = None
        self.workers: list[dict[str, Any]] | None = None
        self.asset_event: dict[str, Any] | None = None
        self.asset_revision: int | None = None
        # Bumped only when a full snapshot lands, so clients can tell a
        # workspace_update apart from a worker-only refresh.
        self.snapshot_version = 0

    async def _refresh_snapshot(self) -> None:
        snapshot = await self._deps.workspace_snapshot(self._project_id)
        self.snapshot = snapshot
        self.workers = snapshot["workers"]
        self.snapshot_version += 1
        self.version += 1

    @staticmethod
    def _checkpoint_signature(workers: list[dict[str, Any]] | None) -> tuple[tuple[Any, ...], ...]:
        # A worker's status is a checkpoint too. Frame/clip jobs bump
        # `completedCount` as they go, so their completion always refreshed
        # the snapshot; script_generation reports no per-item counter, so its
        # running -> complete flip only pushed a worker_snapshot and the gate
        # waited for the idle 30 s cadence (live 2026-09-01: "Scripting in
        # progress" for two minutes after the queue row completed).
        return tuple(
            (
                worker.get("id"),
                str(worker.get("status") or "").lower(),
                worker.get("completedCount"),
                (worker.get("lastCompleted") or {}).get("completedAt")
                if isinstance(worker.get("lastCompleted"), dict)
                else None,
            )
            for worker in (workers or [])
            if isinstance(worker, dict)
        )

    def _snapshot_poll_interval(self) -> float:
        active_statuses = {"queued", "running", "idle"}
        if any(
            str(worker.get("status") or "").lower() in active_statuses
            for worker in (self.workers or [])
            if isinstance(worker, dict)
        ):
            return _ACTIVE_SNAPSHOT_POLL_INTERVAL
        return _SNAPSHOT_POLL_INTERVAL

    async def _run(self) -> None:
        # The snapshot/worker builders read the active project via a ContextVar,
        # so the shared task must establish it itself -- it does not inherit the
        # context of whichever connection happened to start the feed.
        token = self._deps.set_project_context(self._project_dir)
        try:
            last_worker_poll = 0.0
            last_snapshot_poll = 0.0
            while True:
                try:
                    now = time.monotonic()
                    revision = self._deps.get_project_asset_revision()

                    if self.asset_revision is None or revision != self.asset_revision:
                        # Local assets changed: refresh everything immediately.
                        self.asset_revision = revision
                        await self._refresh_snapshot()
                        self.asset_event = self._deps.get_project_asset_event()
                        last_snapshot_poll = now
                        last_worker_poll = now
                    elif now - last_snapshot_poll >= self._snapshot_poll_interval():
                        await self._refresh_snapshot()
                        last_snapshot_poll = now
                        last_worker_poll = now
                    elif now - last_worker_poll >= _WORKER_POLL_INTERVAL:
                        workers = await self._deps.project_workers_payload(self._project_id)
                        last_worker_poll = now
                        if workers != self.workers:
                            if self._checkpoint_signature(workers) != self._checkpoint_signature(self.workers):
                                await self._refresh_snapshot()
                                last_snapshot_poll = now
                            else:
                                self.workers = workers
                                self.version += 1

                    self._ready.set()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    # A transient Supabase failure must not kill the feed for
                    # every attached client; keep the last good values and retry
                    # on the next tick.
                    logging.getLogger("WebSocket").warning(
                        "Project feed poll failed",
                        exc_info=True,
                        extra={"event": "ws_feed_poll_failed", "project_id": self._project_id},
                    )
                    self._ready.set()
                await asyncio.sleep(_CLIENT_TICK_SECONDS)
        finally:
            self._deps.reset_project_context(token)

    async def wait_until_ready(self) -> None:
        await self._ready.wait()


_feeds: dict[str, _ProjectFeed] = {}
_feeds_lock: asyncio.Lock | None = None


def _get_feeds_lock() -> asyncio.Lock:
    global _feeds_lock
    if _feeds_lock is None:
        _feeds_lock = asyncio.Lock()
    return _feeds_lock


async def _acquire_feed(
    project_id: str, project_dir: Path, deps: ProjectWebSocketDependencies
) -> _ProjectFeed:
    async with _get_feeds_lock():
        feed = _feeds.get(project_id)
        if feed is None:
            feed = _ProjectFeed(project_id, project_dir, deps)
            _feeds[project_id] = feed
        feed._refcount += 1
        if feed._task is None or feed._task.done():
            feed._task = asyncio.create_task(feed._run())
        return feed


async def _release_feed(project_id: str) -> None:
    async with _get_feeds_lock():
        feed = _feeds.get(project_id)
        if feed is None:
            return
        feed._refcount -= 1
        if feed._refcount > 0:
            return
        # Last client gone: stop polling so an idle project costs nothing.
        _feeds.pop(project_id, None)
        task = feed._task
        feed._task = None
    if task is not None:
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass


def reset_project_feeds() -> None:
    """Cancel and drop all feed state (tests).

    Clearing the registry alone orphaned any running poll task: it kept polling
    against the previous test's fakes and could outlive the process fixture.
    """
    for feed in list(_feeds.values()):
        task = feed._task
        feed._task = None
        feed._refcount = 0
        if task is not None and not task.done():
            task.cancel()
    _feeds.clear()


def create_project_ws_router(deps: ProjectWebSocketDependencies) -> APIRouter:
    router = APIRouter()

    @router.websocket("/ws/projects/{project_id}")
    async def project_events_socket(websocket: WebSocket, project_id: str) -> None:
        project_dir = await deps.ensure_project_dir(project_id)
        token = deps.set_project_context(project_dir)
        # HTTP middleware does not run for websockets. Bind the gateway's
        # authenticated identity before the shared feed task is created so
        # durable production reads inherit the same authorization context.
        user_token = deps.bind_user_context(websocket) if deps.bind_user_context else None
        user_id = ""
        try:
            from web.sidecar_identity_context import current_request_user_ctx
            user_id = str(current_request_user_ctx().get("id") or "").strip()
        except Exception:
            user_id = ""
        try:
            after_run_sequence = max(0, int(websocket.query_params.get("after_run_sequence", "0")))
        except (TypeError, ValueError):
            after_run_sequence = 0
        try:
            after_project_sequence = max(0, int(websocket.query_params.get("after_project_sequence", "0")))
        except (TypeError, ValueError):
            after_project_sequence = 0
        cursor_run_id = str(websocket.query_params.get("after_run_id") or "").strip()
        progressive_run_id: str | None = None
        last_progressive_poll = 0.0
        feed: _ProjectFeed | None = None
        try:
            await websocket.accept()
            deps.log("WebSocket", "Accepted project websocket", project_id=project_id)
            await websocket.send_json({"type": "connected", "data": {"projectId": project_id}})

            feed = await _acquire_feed(project_id, project_dir, deps)
            await feed.wait_until_ready()

            ws_seq_counter = 0
            snapshot = feed.snapshot
            if snapshot is None:
                # Feed's first poll failed; fall back to a direct read so the
                # client still gets an initial paint.
                snapshot = await deps.workspace_snapshot(project_id)
            worker_snapshot = feed.workers if feed.workers is not None else snapshot["workers"]
            ws_seq_counter += 1
            await websocket.send_json(
                {"type": "workspace_update", "data": snapshot, "seq": ws_seq_counter}
            )
            await websocket.send_json({"type": "worker_snapshot", "data": worker_snapshot})
            await websocket.send_json({"type": "project_update", "data": snapshot["project"]})

            seen_version = feed.version
            seen_snapshot_version = feed.snapshot_version
            last_worker_snapshot = worker_snapshot
            last_asset_event = feed.asset_event

            while True:
                try:
                    await asyncio.wait_for(
                        websocket.receive_text(), timeout=_CLIENT_TICK_SECONDS
                    )
                except asyncio.TimeoutError:
                    pass

                # Durable events are read per authenticated socket, never from
                # the project-wide in-memory feed. This keeps two owners on a
                # shared project isolated while preserving the shared workspace
                # snapshot polling behavior.
                now = time.monotonic()
                if (deps.progressive_run_events is not None and user_id
                        and now - last_progressive_poll >= _PROGRESSIVE_POLL_SECONDS):
                    last_progressive_poll = now
                    try:
                        result = await deps.progressive_run_events(
                            project_id, user_id, after_project_sequence,
                            after_run_sequence, cursor_run_id
                        )
                        if isinstance(result, dict):
                            run_id = str(result.get("runId") or "").strip()
                            if run_id != progressive_run_id:
                                progressive_run_id = run_id or None
                                after_run_sequence = 0
                                cursor_run_id = run_id
                            for scope, rows, cursor in (
                                ("project", result.get("projectEvents", []), after_project_sequence),
                                ("run", result.get("runEvents", []), after_run_sequence),
                            ):
                                for event in rows if isinstance(rows, list) else []:
                                    if not isinstance(event, dict):
                                        continue
                                    try:
                                        sequence = int(event.get("sequence") or 0)
                                    except (TypeError, ValueError):
                                        continue
                                    if sequence <= cursor:
                                        continue
                                    await websocket.send_json({
                                        "type": "progressive_run_event",
                                        "scope": scope,
                                        "data": event,
                                        "runId": progressive_run_id if scope == "run" else None,
                                        "seq": sequence,
                                    })
                                    if scope == "project":
                                        after_project_sequence = sequence
                                    else:
                                        after_run_sequence = sequence
                    except WebSocketDisconnect:
                        raise
                    except Exception:
                        logging.getLogger("WebSocket").warning(
                            "Progressive run event replay failed",
                            exc_info=True,
                            extra={"event": "ws_progressive_events_failed", "project_id": project_id},
                        )

                if feed.version == seen_version:
                    continue
                seen_version = feed.version

                if feed.snapshot_version != seen_snapshot_version and feed.snapshot is not None:
                    seen_snapshot_version = feed.snapshot_version
                    snapshot = feed.snapshot
                    worker_snapshot = snapshot["workers"]
                    ws_seq_counter += 1
                    await websocket.send_json(
                        {"type": "workspace_update", "data": snapshot, "seq": ws_seq_counter}
                    )
                    await websocket.send_json(
                        {"type": "worker_snapshot", "data": worker_snapshot}
                    )
                    await websocket.send_json(
                        {"type": "project_update", "data": snapshot["project"]}
                    )
                    for worker in worker_snapshot:
                        await websocket.send_json({"type": "worker_update", "data": worker})
                    if feed.asset_event is not None and feed.asset_event is not last_asset_event:
                        last_asset_event = feed.asset_event
                        await websocket.send_json(feed.asset_event)
                    last_worker_snapshot = worker_snapshot
                    continue

                worker_snapshot = feed.workers or []
                if worker_snapshot != last_worker_snapshot:
                    await websocket.send_json(
                        {"type": "worker_snapshot", "data": worker_snapshot}
                    )
                    for worker in worker_snapshot:
                        await websocket.send_json({"type": "worker_update", "data": worker})
                    last_worker_snapshot = worker_snapshot
        except WebSocketDisconnect:
            deps.log("WebSocket", "Project websocket disconnected", project_id=project_id)
            return
        except Exception:
            logging.getLogger("WebSocket").exception(
                "Project websocket failed",
                extra={"event": "websocket_failed", "project_id": project_id},
            )
            return
        finally:
            if feed is not None:
                await _release_feed(project_id)
            deps.reset_project_context(token)
            if deps.reset_user_context is not None:
                deps.reset_user_context(user_token)

    return router
