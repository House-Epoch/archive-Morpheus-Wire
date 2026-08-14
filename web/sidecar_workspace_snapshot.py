"""Keep expensive workspace snapshot assembly off the sidecar event loop."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import Any


class WorkspaceSnapshotExecutor:
    """Serialize snapshot builds while allowing HTTP and WebSocket I/O to run."""

    def __init__(self, *, cache_ttl_seconds: float = 2.0) -> None:
        self._lock: asyncio.Lock | None = None
        self._cache_ttl_seconds = max(0.0, cache_ttl_seconds)
        self._cached_project_id: str | None = None
        self._cached_snapshot: dict[str, Any] | None = None
        self._cached_at = 0.0

    def _build_lock(self) -> asyncio.Lock:
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock

    async def build(
        self,
        builder: Callable[..., dict[str, Any]],
        project_id: str,
        *,
        workers: Any,
    ) -> dict[str, Any]:
        """Run one snapshot build at a time in a worker thread.

        Both the initial HTTP request and the workspace WebSocket can ask for a
        full snapshot during startup. Serializing them avoids duplicate graph
        work, and ``to_thread`` prevents that synchronous work from starving
        unrelated control reads on the sidecar event loop.
        """

        async with self._build_lock():
            now = time.monotonic()
            if (
                self._cached_snapshot is not None
                and self._cached_project_id == project_id
                and now - self._cached_at < self._cache_ttl_seconds
            ):
                return self._cached_snapshot
            snapshot = await asyncio.to_thread(builder, project_id, workers=workers)
            self._cached_project_id = project_id
            self._cached_snapshot = snapshot
            self._cached_at = time.monotonic()
            return snapshot
