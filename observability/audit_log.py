"""Admin audit log — records every staff action in the Admin Console.

Every mutation (member grant, trial creation, error resolution, project
status change, etc.) is logged with the actor, action, target, and a
before/after diff so the organisation has a tamper-evident audit trail.

Writes go through the same Supabase PostgREST path used by the rest of
admin_console_api.py, so RLS policies and network config are reused.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger("observability.audit")

AUDIT_LOG_TABLE = "morpheuswire_admin_audit_log"

# In-memory buffer for fire-and-forget writes. Entries are drained by a
# background task every 2 seconds (or when the buffer reaches 50 entries).
_BUFFER: list[dict[str, Any]] = []
_BUFFER_MAX = 50
_DRAIN_INTERVAL = 2.0
_drain_task: asyncio.Task[None] | None = None


def record_admin_action(
    *,
    actor_email: str,
    actor_role: str,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    team_id: str | None = None,
    before_state: dict[str, Any] | None = None,
    after_state: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Queue an audit log entry (non-blocking, fire-and-forget)."""
    entry = {
        "actor_email": actor_email,
        "actor_role": actor_role,
        "action": action,
        "resource_type": resource_type,
        "resource_id": resource_id or None,
        "team_id": team_id or None,
        "before_state": before_state or None,
        "after_state": after_state or None,
        "metadata": metadata or None,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "ip_address": None,
    }
    _BUFFER.append(entry)

    if len(_BUFFER) >= _BUFFER_MAX:
        _schedule_drain()


def _schedule_drain() -> None:
    """Trigger an immediate buffer drain."""
    global _drain_task
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    if _drain_task is None or _drain_task.done():
        _drain_task = loop.create_task(_drain_buffer())


async def _drain_buffer() -> None:
    """Flush buffered audit entries to Supabase."""
    if not _BUFFER:
        return

    entries = list(_BUFFER)
    _BUFFER.clear()

    try:
        from web.admin_console_api import _pgrest_write
        await _pgrest_write("POST", AUDIT_LOG_TABLE, body=entries)
    except Exception as exc:
        logger.warning(
            "audit_log_drain_failed count=%d error=%s",
            len(entries),
            str(exc)[:200],
        )
        # Re-queue failed entries (up to buffer max to prevent unbounded growth)
        remaining_capacity = _BUFFER_MAX - len(_BUFFER)
        if remaining_capacity > 0:
            _BUFFER.extend(entries[:remaining_capacity])


async def start_audit_drain_loop() -> None:
    """Background loop that periodically flushes the audit buffer."""
    while True:
        await asyncio.sleep(_DRAIN_INTERVAL)
        if _BUFFER:
            await _drain_buffer()


def install_audit_drain(loop: asyncio.AbstractEventLoop | None = None) -> None:
    """Install the background drain task. Call once at gateway startup."""
    global _drain_task
    try:
        _loop = loop or asyncio.get_running_loop()
    except RuntimeError:
        return
    if _drain_task is None or _drain_task.done():
        _drain_task = _loop.create_task(start_audit_drain_loop())
