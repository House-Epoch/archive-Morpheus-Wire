"""Lightweight anomaly detection for time-series metrics.

Detects statistical deviations in error rates, latency, and cost metrics
using rolling-window z-score analysis.  Designed to run in-process against
the gateway's in-memory metrics and recent Supabase data — no external
ML pipeline required.

Anomaly types:
- ``error_rate_spike``  — error rate exceeds 2 sigma of rolling mean
- ``latency_spike``     — p95 latency exceeds 2 sigma of rolling mean
- ``cost_velocity``     — spend rate exceeds 2× the 7-day daily average
- ``traffic_surge``     — requests/min exceeds 3× the rolling average
- ``error_burst``       — >N errors of same type within a short window
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass(slots=True)
class Anomaly:
    """A detected anomaly."""
    anomaly_type: str
    severity: str  # "info", "warning", "critical"
    title: str
    description: str
    metric_name: str
    current_value: float
    expected_value: float
    deviation_sigma: float
    detected_at: str
    context: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "anomaly_type": self.anomaly_type,
            "severity": self.severity,
            "title": self.title,
            "description": self.description,
            "metric_name": self.metric_name,
            "current_value": round(self.current_value, 4),
            "expected_value": round(self.expected_value, 4),
            "deviation_sigma": round(self.deviation_sigma, 2),
            "detected_at": self.detected_at,
            "context": self.context,
        }


def _mean(values: list[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


def _stddev(values: list[float], mean: float) -> float:
    if len(values) < 2:
        return 0.0
    variance = sum((x - mean) ** 2 for x in values) / (len(values) - 1)
    return math.sqrt(variance)


def _z_score(current: float, mean: float, stddev: float) -> float:
    if stddev == 0.0:
        return 0.0 if current == mean else 999.0
    return (current - mean) / stddev


def _severity_from_sigma(sigma: float) -> str:
    if abs(sigma) >= 3.0:
        return "critical"
    if abs(sigma) >= 2.0:
        return "warning"
    return "info"


def detect_error_rate_anomaly(
    *,
    current_rate: float,
    historical_rates: list[float],
    window_label: str = "5m",
) -> Anomaly | None:
    """Detect if the current error rate is anomalously high."""
    if not historical_rates or current_rate == 0.0:
        return None

    avg = _mean(historical_rates)
    std = _stddev(historical_rates, avg)
    z = _z_score(current_rate, avg, std)

    if z < 2.0:
        return None

    return Anomaly(
        anomaly_type="error_rate_spike",
        severity=_severity_from_sigma(z),
        title=f"Error rate spike ({window_label})",
        description=(
            f"Current error rate {current_rate:.2%} is {z:.1f} sigma above "
            f"the rolling average of {avg:.2%}."
        ),
        metric_name="error_rate",
        current_value=current_rate,
        expected_value=avg,
        deviation_sigma=z,
        detected_at=datetime.now(timezone.utc).isoformat(),
        context={"window": window_label, "sample_size": len(historical_rates)},
    )


def detect_latency_anomaly(
    *,
    current_p95_ms: float,
    historical_p95s: list[float],
    window_label: str = "5m",
) -> Anomaly | None:
    """Detect if p95 latency is anomalously high."""
    if not historical_p95s or current_p95_ms == 0.0:
        return None

    avg = _mean(historical_p95s)
    std = _stddev(historical_p95s, avg)
    z = _z_score(current_p95_ms, avg, std)

    if z < 2.0:
        return None

    return Anomaly(
        anomaly_type="latency_spike",
        severity=_severity_from_sigma(z),
        title=f"Latency spike ({window_label})",
        description=(
            f"Current p95 latency {current_p95_ms:.0f}ms is {z:.1f} sigma above "
            f"the rolling average of {avg:.0f}ms."
        ),
        metric_name="latency_p95_ms",
        current_value=current_p95_ms,
        expected_value=avg,
        deviation_sigma=z,
        detected_at=datetime.now(timezone.utc).isoformat(),
        context={"window": window_label, "sample_size": len(historical_p95s)},
    )


def detect_cost_velocity_anomaly(
    *,
    current_daily_cost: float,
    historical_daily_costs: list[float],
) -> Anomaly | None:
    """Detect if daily spend rate is anomalously high (>2x 7-day avg)."""
    if not historical_daily_costs or current_daily_cost == 0.0:
        return None

    avg = _mean(historical_daily_costs)
    if avg == 0.0:
        return None

    ratio = current_daily_cost / avg
    if ratio < 2.0:
        return None

    z = _z_score(current_daily_cost, avg, _stddev(historical_daily_costs, avg))

    return Anomaly(
        anomaly_type="cost_velocity",
        severity="critical" if ratio >= 3.0 else "warning",
        title="Cost velocity alert",
        description=(
            f"Today's spend ${current_daily_cost:.2f} is {ratio:.1f}x "
            f"the 7-day average of ${avg:.2f}/day."
        ),
        metric_name="daily_cost_usd",
        current_value=current_daily_cost,
        expected_value=avg,
        deviation_sigma=z,
        detected_at=datetime.now(timezone.utc).isoformat(),
        context={"ratio": round(ratio, 2), "days_sampled": len(historical_daily_costs)},
    )


def detect_traffic_surge(
    *,
    current_rpm: float,
    historical_rpms: list[float],
) -> Anomaly | None:
    """Detect if requests/min significantly exceeds the rolling average."""
    if not historical_rpms or current_rpm == 0.0:
        return None

    avg = _mean(historical_rpms)
    if avg == 0.0:
        return None

    ratio = current_rpm / avg
    if ratio < 3.0:
        return None

    z = _z_score(current_rpm, avg, _stddev(historical_rpms, avg))

    return Anomaly(
        anomaly_type="traffic_surge",
        severity="warning" if ratio < 5.0 else "critical",
        title="Traffic surge detected",
        description=(
            f"Current {current_rpm:.0f} req/min is {ratio:.1f}x "
            f"the rolling average of {avg:.0f} req/min."
        ),
        metric_name="requests_per_minute",
        current_value=current_rpm,
        expected_value=avg,
        deviation_sigma=z,
        detected_at=datetime.now(timezone.utc).isoformat(),
        context={"ratio": round(ratio, 2), "sample_size": len(historical_rpms)},
    )


def detect_error_burst(
    *,
    error_type_counts: dict[str, int],
    threshold: int = 10,
    window_label: str = "1h",
) -> list[Anomaly]:
    """Detect error types with unusually high frequency."""
    anomalies: list[Anomaly] = []
    for error_type, count in error_type_counts.items():
        if count < threshold:
            continue
        severity = "critical" if count >= threshold * 3 else "warning"
        anomalies.append(Anomaly(
            anomaly_type="error_burst",
            severity=severity,
            title=f"Error burst: {error_type}",
            description=(
                f"{count} occurrences of '{error_type}' in the last {window_label} "
                f"(threshold: {threshold})."
            ),
            metric_name=f"error_count_{error_type}",
            current_value=float(count),
            expected_value=float(threshold),
            deviation_sigma=float(count) / max(float(threshold), 1.0),
            detected_at=datetime.now(timezone.utc).isoformat(),
            context={"error_type": error_type, "window": window_label},
        ))
    return anomalies


def run_anomaly_scan(
    *,
    error_rate_5m: float = 0.0,
    historical_error_rates: list[float] | None = None,
    latency_p95_ms: float = 0.0,
    historical_p95s: list[float] | None = None,
    current_daily_cost: float = 0.0,
    historical_daily_costs: list[float] | None = None,
    current_rpm: float = 0.0,
    historical_rpms: list[float] | None = None,
    error_type_counts: dict[str, int] | None = None,
) -> list[Anomaly]:
    """Run all anomaly detectors and return any found anomalies."""
    results: list[Anomaly] = []

    a = detect_error_rate_anomaly(
        current_rate=error_rate_5m,
        historical_rates=historical_error_rates or [],
    )
    if a:
        results.append(a)

    a = detect_latency_anomaly(
        current_p95_ms=latency_p95_ms,
        historical_p95s=historical_p95s or [],
    )
    if a:
        results.append(a)

    a = detect_cost_velocity_anomaly(
        current_daily_cost=current_daily_cost,
        historical_daily_costs=historical_daily_costs or [],
    )
    if a:
        results.append(a)

    a = detect_traffic_surge(
        current_rpm=current_rpm,
        historical_rpms=historical_rpms or [],
    )
    if a:
        results.append(a)

    if error_type_counts:
        results.extend(detect_error_burst(error_type_counts=error_type_counts))

    results.sort(key=lambda x: {"critical": 0, "warning": 1, "info": 2}.get(x.severity, 3))
    return results
