"""REP-style cross-worker health coordination for circuit breakers."""

from __future__ import annotations

import os
import socket
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

WORKER_HEALTH_TABLE = "worker_health_signals"


@dataclass
class DownstreamHealthScore:
    service_name: str
    worker_count: int = 0
    collective_error_rate: float = 0.0
    collective_avg_latency_ms: float = 0.0
    collective_p99_latency_ms: float = 0.0
    recommended_concurrency: int = 4
    should_preemptive_open: bool = False
    open_fraction: float = 0.0


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_ts(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def _float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _breaker_state(breaker: Any) -> str:
    return str(getattr(breaker, "state", "closed") or "closed")


def _service_build_revision() -> str:
    return (
        str(
            os.getenv("MORPHEUSWIRE_BUILD_REVISION")
            or os.getenv("RAILWAY_GIT_COMMIT_SHA")
            or os.getenv("GIT_COMMIT_SHA")
            or os.getenv("SOURCE_COMMIT")
            or os.getenv("RAILWAY_DEPLOYMENT_ID")
            or ""
        ).strip()[:12]
        or "dev"
    )


def _worker_host_id() -> str:
    return (
        str(
            os.getenv("RAILWAY_REPLICA_ID")
            or os.getenv("RAILWAY_DEPLOYMENT_ID")
            or os.getenv("HOSTNAME")
            or socket.gethostname()
            or ""
        ).strip()
        or "unknown"
    )


def _sensitivity_text(service_name: str, stats: dict[str, Any], breaker: Any) -> str:
    p99 = _float(stats.get("p99_latency_ms"))
    error_rate = _float(stats.get("error_rate_60s"))
    concurrency = _int(os.getenv("MORPHEUSWIRE_WORKER_MAX_CONCURRENT_JOBS"), 4)
    if error_rate >= 0.25:
        recommendation = max(1, concurrency // 2)
    elif p99 >= 5000:
        recommendation = max(1, concurrency - 1)
    else:
        recommendation = concurrency
    return (
        f"{service_name} breaker={_breaker_state(breaker)} "
        f"error_rate_60s={error_rate:.2f} p99={p99:.0f}ms. "
        f"If this worsens, reduce concurrency from {concurrency} to {recommendation}."
    )


_OPS_HEALTH_FIELDS = (
    "slots_active",
    "slots_free",
    "slots_backoff",
    "queue_depth",
    "avg_wait_seconds",
    "eta_seconds",
    "heartbeat_metadata",
)


async def publish_health_signal(
    persistence: Any,
    worker_name: str,
    service_name: str,
    breaker: Any,
    latency_stats: dict[str, Any] | None = None,
) -> None:
    """Upsert one worker/service health signal into Supabase."""
    if persistence is None or not getattr(persistence, "enabled", True):
        return
    stats = latency_stats or {}
    concurrency = _int(os.getenv("MORPHEUSWIRE_WORKER_MAX_CONCURRENT_JOBS"), 4)
    payload = {
        "worker_name": worker_name,
        "service_name": service_name,
        "breaker_state": _breaker_state(breaker),
        "error_rate_60s": _float(stats.get("error_rate_60s")),
        "avg_latency_ms": _float(stats.get("avg_latency_ms")),
        "p99_latency_ms": _float(stats.get("p99_latency_ms")),
        "concurrency_level": concurrency,
        "host_id": _worker_host_id(),
        "version": _service_build_revision(),
        "sensitivity_text": _sensitivity_text(service_name, stats, breaker),
        "updated_at": _utc_now_iso(),
    }
    for key in _OPS_HEALTH_FIELDS:
        if key in stats:
            payload[key] = stats[key]
    try:
        await persistence.upsert_rows(
            WORKER_HEALTH_TABLE,
            payload,
            on_conflict="worker_name,service_name",
        )
    except Exception:
        ops_keys = [key for key in _OPS_HEALTH_FIELDS if key in payload]
        if not ops_keys:
            raise
        fallback = {key: value for key, value in payload.items() if key not in _OPS_HEALTH_FIELDS}
        await persistence.upsert_rows(
            WORKER_HEALTH_TABLE,
            fallback,
            on_conflict="worker_name,service_name",
        )


async def aggregate_health_signals(
    persistence: Any,
    service_name: str,
    *,
    stale_seconds: int | None = None,
) -> DownstreamHealthScore:
    """Aggregate non-stale worker health rows for one downstream service."""
    if persistence is None or not getattr(persistence, "enabled", True):
        return DownstreamHealthScore(service_name=service_name)
    stale_seconds = int(
        stale_seconds
        if stale_seconds is not None
        else os.getenv("MORPHEUSWIRE_REP_HEALTH_STALE_SECONDS", "60")
    )
    threshold_iso = datetime.fromtimestamp(
        datetime.now(timezone.utc).timestamp() - stale_seconds,
        timezone.utc,
    ).isoformat()
    rows = await persistence.select_rows(
        WORKER_HEALTH_TABLE,
        filters={
            "service_name": f"eq.{service_name}",
            "updated_at": f"gte.{threshold_iso}",
        },
    )
    if not rows:
        return DownstreamHealthScore(service_name=service_name)

    now = datetime.now(timezone.utc)
    weighted_error = 0.0
    weighted_avg_latency = 0.0
    weighted_p99 = 0.0
    total_weight = 0.0
    open_count = 0
    concurrency_values: list[int] = []
    for row in rows:
        updated_at = _parse_ts(row.get("updated_at"))
        age = (now - updated_at).total_seconds() if updated_at else stale_seconds
        weight = 0.5 if age > 30 else 1.0
        total_weight += weight
        weighted_error += _float(row.get("error_rate_60s")) * weight
        weighted_avg_latency += _float(row.get("avg_latency_ms")) * weight
        weighted_p99 += _float(row.get("p99_latency_ms")) * weight
        if str(row.get("breaker_state") or "").lower() == "open":
            open_count += 1
        concurrency_values.append(max(1, _int(row.get("concurrency_level"), 4)))

    worker_count = len(rows)
    collective_error = weighted_error / max(total_weight, 1.0)
    collective_latency = weighted_avg_latency / max(total_weight, 1.0)
    collective_p99 = weighted_p99 / max(total_weight, 1.0)
    open_fraction = open_count / max(worker_count, 1)
    preemptive_threshold = _float(
        os.getenv("MORPHEUSWIRE_REP_HEALTH_PREEMPTIVE_OPEN_THRESHOLD"),
        0.5,
    )
    base_concurrency = min(concurrency_values) if concurrency_values else 4
    if open_fraction >= preemptive_threshold or collective_error >= 0.4:
        recommended = 1
    elif collective_error >= 0.2 or collective_p99 >= 5000:
        recommended = max(1, base_concurrency // 2)
    else:
        recommended = base_concurrency
    return DownstreamHealthScore(
        service_name=service_name,
        worker_count=worker_count,
        collective_error_rate=collective_error,
        collective_avg_latency_ms=collective_latency,
        collective_p99_latency_ms=collective_p99,
        recommended_concurrency=recommended,
        should_preemptive_open=open_fraction >= preemptive_threshold,
        open_fraction=open_fraction,
    )


def modulate_local_breaker(breaker: Any, health_score: DownstreamHealthScore) -> None:
    """Apply collective health to one local CircuitBreaker."""
    if breaker is None or not hasattr(breaker, "apply_health_modulation"):
        return
    if health_score.worker_count <= 0:
        breaker.apply_health_modulation()
        return
    if health_score.should_preemptive_open:
        breaker.apply_health_modulation(failure_threshold=1, preemptive_open=True)
        return
    if health_score.collective_error_rate >= 0.25:
        breaker.apply_health_modulation(failure_threshold=3, open_seconds=45.0)
    elif health_score.collective_p99_latency_ms >= 5000:
        breaker.apply_health_modulation(failure_threshold=5, open_seconds=30.0)
    else:
        breaker.apply_health_modulation()
