"""Reliable publisher for committed workflow outbox rows."""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any


LOGGER = logging.getLogger("persistence.outbox")
OUTBOX_TABLE = "morpheuswire_outbox_events"


async def publish_outbox_once(client: Any, *, limit: int = 50) -> tuple[int, int]:
    """Publish a bounded pending batch; return (published, attempted)."""
    rows = await client.select_rows(
        OUTBOX_TABLE,
        filters={
            "published_at": "is.null",
            "order": "created_at.asc",
            "limit": str(max(1, min(limit, 200))),
        },
        columns="id",
    )
    published = 0
    for row in rows:
        event_id = str(row.get("id") or "").strip()
        if not event_id:
            continue
        result = await client.rpc(
            "morpheuswire_publish_staff_outbox_event",
            {"p_event_id": event_id},
        )
        if result is True:
            published += 1
    return published, len(rows)


async def outbox_publisher_loop(client: Any, *, interval_seconds: float | None = None) -> None:
    interval = interval_seconds
    if interval is None:
        interval = max(0.5, float(os.getenv("MORPHEUSWIRE_OUTBOX_POLL_SECONDS") or "2"))
    while True:
        try:
            published, attempted = await publish_outbox_once(client)
            if published:
                LOGGER.info("staff_outbox_published published=%d attempted=%d", published, attempted)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - retry loop must survive dependency outages
            LOGGER.warning("staff_outbox_publish_failed error_type=%s", type(exc).__name__)
        await asyncio.sleep(interval)


__all__ = ["OUTBOX_TABLE", "outbox_publisher_loop", "publish_outbox_once"]
