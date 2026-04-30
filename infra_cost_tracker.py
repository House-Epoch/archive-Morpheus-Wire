"""Railway infrastructure cost tracking — compute, network, and storage.

Mirrors the architecture of ``usage_tracking.py``: bounded asyncio.Queue,
background drain task, self-healing on missing tables, fire-and-forget sync
adapters.

Each runtime sidecar session (``server.py`` process spawned by the gateway)
and pipeline worker run records one row into ``screenwire_infra_costs``.
The row opens when the process starts and closes when it exits, with the
duration and resource dimensions filled in so the DB trigger can compute
costs from the ``screenwire_infra_pricing`` rate card.

The daily rollup trigger on the table maintains
``screenwire_infra_cost_daily`` for the Team Console dashboard.

Table shape lives in
``supabase/migrations/20260430000000_infra_cost_tracking.sql``.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from supabase_persistence import (
    SupabasePersistence,
    get_supabase_persistence,
)

logger = logging.getLogger("infra_cost_tracker")

INFRA_COSTS_TABLE = "screenwire_infra_costs"
INFRA_PRICING_TABLE = "screenwire_infra_pricing"

_INFRA_DISABLED_UNTIL: float = 0.0
_INFRA_COOLDOWN_SECONDS = 300

# ---------------------------------------------------------------------------
# Fallback pricing — used when the DB rate card is unreachable.
# Rates match the seed rows in the migration.
# ---------------------------------------------------------------------------

FALLBACK_RAILWAY_PRICING: dict[str, float] = {
    "vcpu_per_minute": 0.000231,
    "memory_gb_per_minute": 0.000231,
    "network_egress_per_gb": 0.10,
    "storage_per_gb_month": 0.25,
}


def estimate_compute_cost(
    *,
    vcpu_count: float = 1.0,
    memory_gb: float = 0.5,
    duration_minutes: float,
) -> float:
    vcpu_rate = FALLBACK_RAILWAY_PRICING["vcpu_per_minute"]
    mem_rate = FALLBACK_RAILWAY_PRICING["memory_gb_per_minute"]
    return round(
        vcpu_count * duration_minutes * vcpu_rate
        + memory_gb * duration_minutes * mem_rate,
        6,
    )


def estimate_network_cost(*, egress_mb: float) -> float:
    rate = FALLBACK_RAILWAY_PRICING["network_egress_per_gb"]
    return round(egress_mb / 1024.0 * rate, 6)


# ---------------------------------------------------------------------------
# Handle returned by start_session
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class InfraCostHandle:
    id: str
    project_id: str | None
    team_id: str | None
    user_id: str | None
    service_kind: str
    instance_id: str | None
    region: str | None
    vcpu_count: float
    memory_gb: float
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: dict[str, Any] = field(default_factory=dict)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Async tracker
# ---------------------------------------------------------------------------

class InfraCostTracker:
    """Bounded-queue writer for infrastructure cost rows.

    Same model as ``UsageTracker`` — non-blocking, self-healing,
    singleton-per-process via ``get_infra_tracker()``.
    """

    def __init__(self, persistence: SupabasePersistence, *, max_queued: int = 512):
        self._persistence = persistence
        self._queue: asyncio.Queue[tuple[str, str, dict[str, Any]]] = asyncio.Queue(
            maxsize=max_queued
        )
        self._task: asyncio.Task[None] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._team_cache: dict[str, str | None] = {}

    # ---- lifecycle ----

    def ensure_running(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        if self._task is not None and not self._task.done():
            return
        resolved_loop = loop or asyncio.get_event_loop()
        self._loop = resolved_loop
        self._task = resolved_loop.create_task(self._drain())

    async def _drain(self) -> None:
        while True:
            try:
                method, table, row = await self._queue.get()
            except asyncio.CancelledError:
                return
            try:
                await self._write(method, table, row)
            except Exception as exc:
                logger.debug("infra_tracker_write_failed: %s", exc)
            finally:
                try:
                    self._queue.task_done()
                except Exception as _exc:
                    logger.debug("Queue task_done failed: %s", _exc, exc_info=True)

    async def _write(self, method: str, table: str, row: dict[str, Any]) -> None:
        global _INFRA_DISABLED_UNTIL
        if time.monotonic() < _INFRA_DISABLED_UNTIL:
            return
        try:
            if method == "PATCH":
                row_id = row.pop("_patch_id", None)
                if row_id:
                    await self._persistence._request(  # noqa: SLF001
                        "PATCH",
                        f"/rest/v1/{table}",
                        params={"id": f"eq.{row_id}"},
                        headers=self._persistence._headers({"Prefer": "return=minimal"}),  # noqa: SLF001
                        json=row,
                    )
                    return
            await self._persistence._request(  # noqa: SLF001
                "POST",
                f"/rest/v1/{table}",
                headers=self._persistence._headers({"Prefer": "return=minimal"}),  # noqa: SLF001
                json=row,
            )
        except RuntimeError as exc:
            text = str(exc)
            if "relation" in text and INFRA_COSTS_TABLE in text:
                _INFRA_DISABLED_UNTIL = time.monotonic() + _INFRA_COOLDOWN_SECONDS
                logger.warning(
                    "Infra cost tables missing; pausing writes for %ds (self-heals after migration).",
                    _INFRA_COOLDOWN_SECONDS,
                )
                return
            logger.debug("infra_tracker_transport: %s", text)

    # ---- team resolution ----

    async def _team_for_project(self, project_id: str | None) -> str | None:
        if not project_id:
            return None
        cached = self._team_cache.get(project_id)
        if cached is not None or project_id in self._team_cache:
            return cached
        try:
            rows = await self._persistence.select_rows(
                "screenwire_projects",
                filters={"id": f"eq.{project_id}", "select": "team_id"},
                columns="team_id",
            )
        except Exception:
            rows = []
        team_id = None
        if rows:
            team_id = rows[0].get("team_id")
        self._team_cache[project_id] = team_id
        return team_id

    # ---- public API ----

    async def start_session(
        self,
        *,
        project_id: str | None = None,
        service_kind: str = "runtime_sidecar",
        user_id: str | None = None,
        team_id: str | None = None,
        instance_id: str | None = None,
        region: str | None = None,
        vcpu_count: float = 1.0,
        memory_gb: float = 0.5,
        metadata: dict[str, Any] | None = None,
    ) -> InfraCostHandle:
        resolved_team = team_id or await self._team_for_project(project_id)
        handle = InfraCostHandle(
            id=str(uuid.uuid4()),
            project_id=project_id,
            team_id=resolved_team,
            user_id=user_id,
            service_kind=service_kind,
            instance_id=instance_id or os.getenv("RAILWAY_DEPLOYMENT_ID"),
            region=region or os.getenv("RAILWAY_REGION", "us-west1"),
            vcpu_count=vcpu_count,
            memory_gb=memory_gb,
            metadata=dict(metadata or {}),
        )
        payload: dict[str, Any] = {
            "id": handle.id,
            "project_id": project_id,
            "team_id": resolved_team,
            "user_id": user_id,
            "service_kind": service_kind,
            "instance_id": handle.instance_id,
            "region": handle.region,
            "started_at": _iso(handle.started_at),
            "vcpu_count": handle.vcpu_count,
            "memory_gb": handle.memory_gb,
            "metadata": handle.metadata,
        }
        await self._enqueue("POST", INFRA_COSTS_TABLE, payload)
        return handle

    async def end_session(
        self,
        handle: InfraCostHandle,
        *,
        network_egress_mb: float = 0.0,
        storage_gb: float = 0.0,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        ended_at = _utc_now()
        duration_ms = max(0, int((ended_at - handle.started_at).total_seconds() * 1000))
        duration_minutes = duration_ms / 60_000.0

        compute_cost = estimate_compute_cost(
            vcpu_count=handle.vcpu_count,
            memory_gb=handle.memory_gb,
            duration_minutes=duration_minutes,
        )
        network_cost = estimate_network_cost(egress_mb=network_egress_mb)

        merged_metadata = {**handle.metadata, **(metadata or {})}
        patch: dict[str, Any] = {
            "_patch_id": handle.id,
            "ended_at": _iso(ended_at),
            "duration_ms": duration_ms,
            "network_egress_mb": round(network_egress_mb, 2),
            "network_cost_usd": network_cost,
            "storage_gb": round(storage_gb, 4),
            "compute_cost_usd": compute_cost,
            "total_cost_usd": round(compute_cost + network_cost, 6),
            "metadata": merged_metadata,
        }
        await self._enqueue("PATCH", INFRA_COSTS_TABLE, patch)

    # ---- internal queue helper ----

    async def _enqueue(self, method: str, table: str, row: dict[str, Any]) -> None:
        self.ensure_running()
        try:
            self._queue.put_nowait((method, table, row))
        except asyncio.QueueFull:
            logger.warning(
                "infra_tracker queue full (size=%d); dropping %s row",
                self._queue.maxsize,
                table,
            )


# ---------------------------------------------------------------------------
# Module singleton
# ---------------------------------------------------------------------------

_TRACKER: InfraCostTracker | None = None


def get_infra_tracker() -> InfraCostTracker | None:
    """Return the process-wide tracker, or None if Supabase is not configured."""
    global _TRACKER
    if _TRACKER is not None:
        return _TRACKER
    persistence = get_supabase_persistence()
    if persistence is None:
        return None
    _TRACKER = InfraCostTracker(persistence)
    return _TRACKER


def install_infra_tracker(loop: asyncio.AbstractEventLoop | None = None) -> None:
    """Start the drain task. Safe to call repeatedly."""
    tracker = get_infra_tracker()
    if tracker is None:
        return
    tracker.ensure_running(loop=loop)


# ---------------------------------------------------------------------------
# Fire-and-forget sync adapters
# ---------------------------------------------------------------------------

def _submit_coroutine(coro: Any) -> None:
    tracker = get_infra_tracker()
    if tracker is None:
        coro.close()
        return
    loop = tracker._loop  # noqa: SLF001
    if loop is not None and loop.is_running():
        asyncio.run_coroutine_threadsafe(coro, loop)
        return
    try:
        asyncio.get_event_loop().create_task(coro)
    except RuntimeError:
        try:
            asyncio.run(coro)
        except Exception as _exc:
            logger.debug("Synchronous infra drain failed: %s", _exc, exc_info=True)


def start_session_sync(**kwargs: Any) -> InfraCostHandle | None:
    """Sync fire-and-forget session start. Returns a handle for later end_session_sync."""
    tracker = get_infra_tracker()
    if tracker is None:
        return None
    handle = InfraCostHandle(
        id=str(uuid.uuid4()),
        project_id=kwargs.get("project_id"),
        team_id=kwargs.get("team_id"),
        user_id=kwargs.get("user_id"),
        service_kind=kwargs.get("service_kind", "runtime_sidecar"),
        instance_id=kwargs.get("instance_id") or os.getenv("RAILWAY_DEPLOYMENT_ID"),
        region=kwargs.get("region") or os.getenv("RAILWAY_REGION", "us-west1"),
        vcpu_count=kwargs.get("vcpu_count", 1.0),
        memory_gb=kwargs.get("memory_gb", 0.5),
        metadata=dict(kwargs.get("metadata") or {}),
    )
    _submit_coroutine(tracker.start_session(**kwargs))
    return handle


def end_session_sync(handle: InfraCostHandle, **kwargs: Any) -> None:
    """Sync fire-and-forget session end."""
    tracker = get_infra_tracker()
    if tracker is None:
        return
    _submit_coroutine(tracker.end_session(handle, **kwargs))


# ---------------------------------------------------------------------------
# Context managers
# ---------------------------------------------------------------------------

@asynccontextmanager
async def track_infra_session(
    *,
    project_id: str | None = None,
    service_kind: str = "runtime_sidecar",
    **kwargs: Any,
):
    """Async context manager that opens an infra cost row on entry and
    closes it on exit with computed costs.

    Example:
        async with track_infra_session(project_id=pid, service_kind="runtime_sidecar") as session:
            # ... run sidecar ...
            pass
    """
    tracker = get_infra_tracker()
    if tracker is None:
        yield None
        return
    handle = await tracker.start_session(
        project_id=project_id, service_kind=service_kind, **kwargs
    )
    try:
        yield handle
    finally:
        await tracker.end_session(handle)


@contextmanager
def track_infra_session_sync(
    *,
    project_id: str | None = None,
    service_kind: str = "runtime_sidecar",
    **kwargs: Any,
):
    """Sync context manager for infra cost tracking."""
    handle = start_session_sync(
        project_id=project_id, service_kind=service_kind, **kwargs
    )
    try:
        yield handle
    finally:
        if handle is not None:
            end_session_sync(handle)
