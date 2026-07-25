"""Application-level webhook alert dispatcher.

Pillar 2.2B — fires alert payloads to MORPHEUSWIRE_ALERTS_WEBHOOK_URL.
When the env var is unset, every public function no-ops silently so callers
never need to guard on availability.

Features:
- Fire-and-forget: callers are never blocked by alert delivery.
- Dedup TTL: identical (level, alert_type) pairs are suppressed for a
  configurable window (default 15 min) so a tight retry loop doesn't
  flood the channel.
- Fail-open: delivery errors are logged at DEBUG and swallowed.

Environment variable names match the documented operator surface in
``.env.example`` and ``docs/Architecture/WORKFLOW_LEDGER_OBSERVABILITY.md``.
"""

from __future__ import annotations

import hashlib
import logging
import os
import time
from datetime import datetime, timezone
from typing import Any

import httpx

logger = logging.getLogger("core.alerts")

_WEBHOOK_URL = (os.getenv("MORPHEUSWIRE_ALERTS_WEBHOOK_URL") or "").strip()
_DEDUP_TTL_SECONDS = int(os.getenv("MORPHEUSWIRE_ALERTS_DEDUP_TTL_SECONDS", "900"))
_MAX_DEDUP_ENTRIES = 500
_recent_hashes: dict[str, float] = {}


def stalled_sweep_interval_seconds() -> int:
    """Sweep cadence for the stalled-project detection loop."""
    return int(os.getenv("MORPHEUSWIRE_ALERTS_STALLED_SWEEP_INTERVAL_SEC", "300"))


def stalled_threshold_minutes() -> int:
    """Stall threshold for the stalled-project detection loop."""
    return int(os.getenv("MORPHEUSWIRE_ALERTS_STALLED_THRESHOLD_MIN", "10"))


def _is_duplicate(key: str) -> bool:
    """Return True if this key was seen within the dedup window."""
    now = time.monotonic()
    last_seen = _recent_hashes.get(key)
    if last_seen is not None and (now - last_seen) < _DEDUP_TTL_SECONDS:
        return True
    # Prune stale entries when the cache grows large
    if len(_recent_hashes) >= _MAX_DEDUP_ENTRIES:
        stale = [k for k, t in _recent_hashes.items() if (now - t) >= _DEDUP_TTL_SECONDS]
        for k in stale:
            _recent_hashes.pop(k, None)
    _recent_hashes[key] = now
    return False


async def dispatch_alert(
    level: str,
    alert_type: str,
    *,
    source: str | None = None,
    **kwargs: Any,
) -> None:
    """Dispatch an alert to the configured webhook, if any.

    Parameters match the existing call sites throughout the codebase
    (web_gateway.py, core/quotas.py). Extra keyword arguments are
    included in the JSON payload under ``details``.
    """
    if not _WEBHOOK_URL:
        return

    dedup_key = hashlib.sha256(f"{level}:{alert_type}".encode()).hexdigest()[:16]
    if _is_duplicate(dedup_key):
        return

    payload: dict[str, Any] = {
        "level": level,
        "alert_type": alert_type,
        "source": source or os.getenv("MORPHEUSWIRE_SERVICE_ROLE", "web"),
        "host": os.getenv("HOSTNAME") or os.getenv("RAILWAY_REPLICA_ID") or "unknown",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if kwargs:
        payload["details"] = {k: _safe_str(v) for k, v in kwargs.items()}

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=3.0)) as client:
            response = await client.post(
                _WEBHOOK_URL,
                json=payload,
                headers={"Content-Type": "application/json"},
            )
            if response.status_code >= 400:
                logger.debug(
                    "alert_webhook_non_2xx status=%d body=%s",
                    response.status_code,
                    response.text[:200],
                )
    except Exception as exc:
        logger.debug("alert_webhook_failed error=%s", str(exc)[:200])


def register_circuit_breaker_alerts(breaker: Any = None, *, service_origin: str = "web") -> None:
    """Register open/close alert hooks on a circuit breaker instance.

    When the breaker transitions to ``open``, fires an ERROR-level alert.
    When it closes again, fires an INFO-level recovery alert. Both are
    deduped by the standard TTL so rapid open/close oscillation doesn't
    flood the channel.
    """
    if breaker is None or not _WEBHOOK_URL:
        return
    # Idempotent per breaker: get_breaker() wires alerts at creation and the
    # gateway startup sweep may call this again for the same instance.
    if getattr(breaker, "_alerts_registered", False):
        return
    try:
        breaker._alerts_registered = True
    except Exception:  # pragma: no cover - exotic breaker doubles
        pass

    import asyncio

    def _on_open(name: str) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        loop.create_task(
            dispatch_alert(
                "ERROR",
                "circuit_breaker_open",
                source=service_origin,
                breaker_name=name,
            )
        )

    def _on_close(name: str) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        loop.create_task(
            dispatch_alert(
                "INFO",
                "circuit_breaker_closed",
                source=service_origin,
                breaker_name=name,
            )
        )

    # on_open/on_close are REGISTRATION methods (they append to the breaker's
    # listener lists) — assigning to them replaced the method and left the
    # listener lists empty, so no breaker alert ever fired.
    if callable(getattr(breaker, "on_open", None)):
        breaker.on_open(_on_open)
    if callable(getattr(breaker, "on_close", None)):
        breaker.on_close(_on_close)


def _safe_str(value: Any, *, limit: int = 500) -> str:
    """Coerce to string, truncating long values to keep payloads bounded."""
    text = str(value) if value is not None else ""
    return text[:limit] if len(text) > limit else text
