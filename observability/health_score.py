"""Composite health score (0–100) for the Morpheus Wire platform.

Aggregates signals from multiple subsystems into a single number that
the Command Center can display as a prominent gauge.  Higher is better.

Scoring model (weights sum to 1.0):

+---------------------+--------+-----------------------------------------------+
| Signal              | Weight | Scoring rule                                  |
+=====================+========+===============================================+
| Gateway latency p95 | 0.15   | 100 if <200ms, linear down to 0 at >=2000ms  |
| Error rate (5m)     | 0.25   | 100 if 0%, linear down to 0 at >=10%          |
| Supabase reachable  | 0.20   | 100 if ok, 0 if unreachable                   |
| Worker health       | 0.20   | 100 if all closed, 50 if any degraded, 0 open |
| Active alerts       | 0.10   | 100 if 0 critical, 80 if <=2, linear to 0     |
| Circuit breakers    | 0.10   | 100 if all closed, 30 if half_open, 0 if open |
+---------------------+--------+-----------------------------------------------+

Worker health and circuit breakers are independent inputs: the worker
signal counts service_name='worker' heartbeat rows (one per worker
process), while breaker_states carries per-downstream breaker rows
(replicate, xai, ...) plus the scoring process's own local breakers.
Feeding both from the same rows double-counts one input as 30% of the
composite — see web/admin_console_api.py::_apply_worker_health_rows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class HealthSignals:
    """Raw signals fed into the health score computation."""
    gateway_p95_ms: float = 0.0
    error_rate_5m: float = 0.0
    supabase_ok: bool = True
    worker_count: int = 0
    worker_healthy: int = 0
    worker_degraded: int = 0
    worker_open: int = 0
    critical_alerts: int = 0
    warning_alerts: int = 0
    breaker_states: list[str] = field(default_factory=list)


@dataclass(slots=True)
class HealthScoreResult:
    """Computed health score with per-signal breakdown."""
    score: int
    grade: str
    breakdown: dict[str, dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "grade": self.grade,
            "breakdown": self.breakdown,
        }


def _clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, value))


def _linear_score(value: float, best: float, worst: float) -> float:
    if worst == best:
        return 100.0 if value <= best else 0.0
    raw = 100.0 * (1.0 - (value - best) / (worst - best))
    return _clamp(raw)


def _grade(score: int) -> str:
    if score >= 90:
        return "A"
    if score >= 75:
        return "B"
    if score >= 50:
        return "C"
    if score >= 25:
        return "D"
    return "F"


def compute_health_score(signals: HealthSignals) -> HealthScoreResult:
    """Compute a weighted composite health score from raw signals."""

    # 1. Gateway latency p95
    latency_score = _linear_score(signals.gateway_p95_ms, best=200, worst=2000)

    # 2. Error rate (5m window)
    error_score = _linear_score(signals.error_rate_5m * 100, best=0, worst=10)

    # 3. Supabase reachability
    supabase_score = 100.0 if signals.supabase_ok else 0.0

    # 4. Worker health
    if signals.worker_count == 0:
        worker_score = 100.0
    elif signals.worker_open > 0:
        worker_score = 0.0
    elif signals.worker_degraded > 0:
        healthy_ratio = signals.worker_healthy / max(signals.worker_count, 1)
        worker_score = 50.0 + 50.0 * healthy_ratio
    else:
        worker_score = 100.0

    # 5. Active alerts
    if signals.critical_alerts == 0 and signals.warning_alerts == 0:
        alert_score = 100.0
    elif signals.critical_alerts == 0:
        alert_score = _clamp(100.0 - signals.warning_alerts * 10)
    else:
        alert_score = _clamp(80.0 - signals.critical_alerts * 30 - signals.warning_alerts * 5)

    # 6. Circuit breakers
    if not signals.breaker_states:
        breaker_score = 100.0
    else:
        has_open = any(s == "open" for s in signals.breaker_states)
        has_half = any(s == "half_open" for s in signals.breaker_states)
        if has_open:
            breaker_score = 0.0
        elif has_half:
            breaker_score = 30.0
        else:
            breaker_score = 100.0

    weights = {
        "gateway_latency": 0.15,
        "error_rate": 0.25,
        "supabase": 0.20,
        "workers": 0.20,
        "alerts": 0.10,
        "circuit_breakers": 0.10,
    }
    scores = {
        "gateway_latency": latency_score,
        "error_rate": error_score,
        "supabase": supabase_score,
        "workers": worker_score,
        "alerts": alert_score,
        "circuit_breakers": breaker_score,
    }

    composite = sum(scores[k] * weights[k] for k in weights)
    final = int(round(_clamp(composite)))

    breakdown = {}
    for key in weights:
        breakdown[key] = {
            "score": round(scores[key], 1),
            "weight": weights[key],
            "weighted": round(scores[key] * weights[key], 1),
        }

    return HealthScoreResult(score=final, grade=_grade(final), breakdown=breakdown)
