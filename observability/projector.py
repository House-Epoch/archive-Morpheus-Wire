"""Independent, bounded cloud projection work; never gates a production job."""
import asyncio
import logging
import time

LOGGER = logging.getLogger(__name__)


async def project_batch(client, *, reconcile=False):
    if reconcile:
        await client.rpc('morpheuswire_reconcile_execution_projection', {'p_limit': 10})
    return await client.rpc('morpheuswire_project_execution_outbox', {'p_limit': 25})


async def run_projector(client, stop: asyncio.Event, *, interval_seconds=5, timeout_seconds=10):
    next_reconcile = 0.0
    while not stop.is_set():
        now = time.monotonic()
        reconcile = now >= next_reconcile
        if reconcile:
            next_reconcile = now + 300
        try:
            result = await asyncio.wait_for(project_batch(client, reconcile=reconcile), timeout=timeout_seconds)
            if result.get('failed'):
                LOGGER.warning('execution_projection_incomplete failed=%d', result['failed'])
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - projection failure must never stop paid jobs
            LOGGER.warning('execution_projection_unavailable error_class=%s', type(exc).__name__)
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
        except TimeoutError:
            pass
