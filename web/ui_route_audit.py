"""Off-loop, per-project coalesced persistence of UI route audit events.

Every Studio route used to append its audit line *and rebuild the whole UI
phase report* synchronously inside the HTTP middleware, on the gateway event
loop. The report build opens the Story Atom package, derives gate facts and
walks the artifact tree: on a live workspace that was a ``blocking_call_on_loop``
stall of about one second per request (LoopWatchdog, 2026-09-04), which is how
a healthy pod turns into "Workspace fetch timed out after 75s".

This scheduler keeps the audit durable and the report fresh while never
blocking the loop:

* ``record`` is synchronous and O(1): it queues the event and makes sure one
  drain task exists for the project.
* the drain task appends the queued events and rebuilds the report in a worker
  thread, then waits a short debounce so a burst of requests (the workspace
  open fans out a dozen calls) produces one rebuild, not twelve.
* a failure is logged and never raised into the request path.

Outside a running event loop (unit tests that call the recorder directly) the
work is done inline, so the behaviour is unchanged for callers that were
relying on the synchronous contract.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

AppendEvent = Callable[[Path, dict[str, Any]], None]
WriteReport = Callable[[str, Path], Any]
ToThread = Callable[..., Awaitable[Any]]

DEFAULT_DEBOUNCE_SECONDS = 2.0


@dataclass
class _ProjectQueue:
    project_dir: Path
    pending: list[dict[str, Any]] = field(default_factory=list)
    task: asyncio.Task[None] | None = None


class UiRouteAuditScheduler:
    def __init__(
        self,
        *,
        append_event: AppendEvent,
        write_report: WriteReport,
        debounce_seconds: float = DEFAULT_DEBOUNCE_SECONDS,
        to_thread: ToThread = asyncio.to_thread,
        logger: logging.Logger | None = None,
    ) -> None:
        self._append_event = append_event
        self._write_report = write_report
        self._debounce_seconds = max(0.0, float(debounce_seconds))
        self._to_thread = to_thread
        self._log = logger or logging.getLogger("HTTP")
        self._queues: dict[str, _ProjectQueue] = {}

    # -- request path -------------------------------------------------------

    def record(self, project_dir: Path | None, project_id: str | None, event: dict[str, Any]) -> None:
        """Queue one audit event; never blocks, never raises."""
        if project_dir is None or not project_id:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop is None:
            self._persist(project_dir, project_id, [dict(event)])
            return
        queue = self._queues.get(project_id)
        if queue is None:
            queue = _ProjectQueue(project_dir=project_dir)
            self._queues[project_id] = queue
        queue.project_dir = project_dir
        queue.pending.append(dict(event))
        if queue.task is None or queue.task.done():
            queue.task = loop.create_task(
                self._drain(project_id), name=f"ui-route-audit:{project_id}"
            )

    # -- background --------------------------------------------------------

    async def _drain(self, project_id: str) -> None:
        queue = self._queues.get(project_id)
        if queue is None:
            return
        try:
            while queue.pending:
                events, queue.pending = queue.pending, []
                await self._to_thread(self._persist, queue.project_dir, project_id, events)
                if self._debounce_seconds > 0:
                    # Let a burst accumulate before the next rebuild.
                    await asyncio.sleep(self._debounce_seconds)
        finally:
            if not queue.pending:
                self._queues.pop(project_id, None)
            queue.task = None

    def _persist(self, project_dir: Path, project_id: str, events: list[dict[str, Any]]) -> None:
        try:
            for event in events:
                self._append_event(project_dir, event)
            self._write_report(project_id, project_dir)
        except Exception:  # noqa: BLE001 - audit persistence is best-effort
            last = events[-1] if events else {}
            self._log.warning(
                "Failed to persist UI route audit",
                extra={
                    "event": "ui_route_audit_failed",
                    "project_id": project_id,
                    "fields": {
                        "path": last.get("path"),
                        "method": last.get("method"),
                        "batched": len(events),
                    },
                },
                exc_info=True,
            )

    # -- introspection / tests --------------------------------------------

    def pending_count(self, project_id: str) -> int:
        queue = self._queues.get(project_id)
        return len(queue.pending) if queue else 0

    async def flush(self) -> None:
        """Wait for every in-flight drain to finish (tests and shutdown)."""
        tasks = [q.task for q in list(self._queues.values()) if q.task is not None and not q.task.done()]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
