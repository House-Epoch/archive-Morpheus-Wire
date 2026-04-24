"""Alert dispatcher stub.

Pillar 2.2B — application-level webhook alert dispatcher. When
MORPHEUSWIRE_ALERTS_WEBHOOK_URL is unset, dispatch_alert() no-ops silently.

Environment variable names match the documented operator surface in
``.env.example`` and ``AGENT_READ_HERE_FIRST/OBSERVABILITY.md``
(Devin Review comment id: BUG_pr-review-job-3fd0c5f54ba146e581d0e9fb5b4a056e_0002).
"""
import os
from typing import Any


def stalled_sweep_interval_seconds() -> int:
    """Sweep cadence for the stalled-project detection loop."""
    return int(os.getenv("MORPHEUSWIRE_ALERTS_STALLED_SWEEP_INTERVAL_SEC", "300"))


def stalled_threshold_minutes() -> int:
    """Stall threshold for the stalled-project detection loop."""
    return int(os.getenv("MORPHEUSWIRE_ALERTS_STALLED_THRESHOLD_MIN", "10"))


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


def register_circuit_breaker_alerts(breaker: Any = None, *, service_origin: str = "web") -> None:
    """Register circuit-breaker alert hooks. No-op in stub."""
    pass
