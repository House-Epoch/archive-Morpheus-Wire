"""Alert dispatcher stub.

Pillar 2.2B — application-level webhook alert dispatcher. When
MORPHEUSWIRE_ALERTS_WEBHOOK_URL is unset, dispatch_alert() no-ops silently.
"""
import os
from typing import Any

stalled_sweep_interval_seconds = lambda: int(os.getenv("STALLED_SWEEP_INTERVAL_SECONDS", "300"))
stalled_threshold_minutes = lambda: int(os.getenv("STALLED_THRESHOLD_MINUTES", "10"))


async def dispatch_alert(
    level: str,
    alert_type: str,
    *,
    source: str | None = None,
    **kwargs: Any,
) -> None:
    """Dispatch an alert to the configured webhook, if any."""
    url = os.getenv("MORPHEUSWIRE_ALERTS_WEBHOOK_URL")
    if not url:
        return
    # Real implementation would POST to webhook here.
    # Real implementation would POST to webhook here.


def register_circuit_breaker_alerts(breaker: Any = None, *, service_origin: str = "web") -> None:
    """Register circuit-breaker alert hooks. No-op in stub."""
    pass
