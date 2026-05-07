from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

DEFAULT_WORKER_MAX_ATTEMPTS = 5
DEFAULT_RECLAIM_BASE_DELAY_SEC = 30.0
RECLAIM_MAX_DELAY_SEC = 300.0
DEFAULT_CIRCUIT_BREAKER_MAX_SAME_FAILURES = 3
DEFAULT_CIRCUIT_BREAKER_MAX_TOTAL_FAILURES = 10
DEFAULT_CIRCUIT_BREAKER_MAX_DISTINCT_SIGNATURES = 5


def read_attempt_count(payload: Any, column_value: Any = None) -> int:
    if column_value is not None:
        try:
            value = int(column_value)
            if value >= 0:
                return value
        except (TypeError, ValueError):
            pass
    if not isinstance(payload, dict):
        return 0
    raw = payload.get("attempt_count")
    if raw is None:
        return 0
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return 0
    return max(0, value)


def compute_reclaim_delay(
    attempt_count: int,
    *,
    base_delay: float = DEFAULT_RECLAIM_BASE_DELAY_SEC,
    max_delay: float = RECLAIM_MAX_DELAY_SEC,
) -> float:
    if attempt_count <= 0:
        return 0.0
    exponent = min(attempt_count - 1, 30)
    delay = base_delay * (2 ** exponent)
    return min(delay, max_delay)


def parse_iso_utc(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def is_backoff_elapsed(
    attempt_count: int,
    last_claim_at: Any,
    *,
    now: datetime | None = None,
    base_delay: float = DEFAULT_RECLAIM_BASE_DELAY_SEC,
    max_delay: float = RECLAIM_MAX_DELAY_SEC,
) -> bool:
    prior = parse_iso_utc(last_claim_at)
    if prior is None:
        return True
    current = now or datetime.now(timezone.utc)
    required = compute_reclaim_delay(
        attempt_count, base_delay=base_delay, max_delay=max_delay
    )
    return (current - prior).total_seconds() >= required
