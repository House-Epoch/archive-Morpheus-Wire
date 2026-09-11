"""Bounded process draining; job progress remains in Supabase and Storage."""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable


async def finish_active_jobs(jobs: dict[asyncio.Task, dict], *, timeout_seconds: float,
                             heartbeat: Callable[[], Awaitable[None]]) -> list[dict]:
    """Keep tasks and leases intact, then return only unfinished jobs.

    The caller has stopped claiming. Completion callbacks may remove entries
    while we wait. This process registry coordinates shutdown, not recovery.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_seconds
    while True:
        pending = {task for task in jobs if not task.done()}
        remaining = deadline - loop.time()
        if not pending or remaining <= 0:
            return [job for task, job in list(jobs.items()) if not task.done()]
        try:
            async with asyncio.timeout(min(remaining, 5.0)):
                await heartbeat()
        except (TimeoutError, OSError):
            # Job heartbeats remain owned by their tasks. A process heartbeat
            # timeout must not cancel an active paid stream.
            pass
        remaining = deadline - loop.time()
        if remaining > 0:
            await asyncio.wait(pending, timeout=min(remaining, 1.0))
