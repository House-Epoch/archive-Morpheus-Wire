"""Lightweight in-memory request metrics for the web gateway.

Tracks request counts, error rates, and latency percentiles in sliding
time windows.  Designed for single-replica Railway deployments; the
data is process-local and resets on restart — no external dependencies.

Uses time-bucketed 1-minute aggregation windows instead of a linear
deque scan so that ``snapshot()`` and ``prometheus_text()`` are O(W)
where W is the window size in minutes (~15), not O(N) where N is the
record count (up to 50K).

Usage:
    from gateway_metrics import get_metrics_collector, MetricsMiddleware

    app.add_middleware(MetricsMiddleware)
    collector = get_metrics_collector()
    snapshot = collector.snapshot()
"""

from __future__ import annotations

import random
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

# ---------------------------------------------------------------------------
# Route categorisation
# ---------------------------------------------------------------------------

_ROUTE_CATEGORIES = [
    ("/api/team/", "team_console"),
    ("/api/projects/", "project_api"),
    ("/api/health", "health"),
    ("/health", "health"),
    ("/ready", "health"),
    ("/bridge/", "bridge"),
    ("/auth/", "auth"),
    ("/runtime/", "runtime"),
]


def _categorise_route(path: str) -> str:
    for prefix, category in _ROUTE_CATEGORIES:
        if path.startswith(prefix):
            return category
    if path.startswith("/assets/") or path.endswith((".js", ".css", ".ico", ".png", ".svg")):
        return "static"
    return "other"


# ---------------------------------------------------------------------------
# Time-bucketed aggregation
# ---------------------------------------------------------------------------

_LATENCY_RESERVOIR_SIZE = 200
_CATEGORY_RESERVOIR_SIZE = 50


@dataclass
class _CategoryBucket:
    """Per-category stats within a single minute bucket."""

    request_count: int = 0
    error_4xx: int = 0
    error_5xx: int = 0
    latency_reservoir: list[float] = field(default_factory=list)
    _reservoir_count: int = 0

    def record(self, status_code: int, latency_ms: float) -> None:
        self.request_count += 1
        if 400 <= status_code < 500:
            self.error_4xx += 1
        elif status_code >= 500:
            self.error_5xx += 1
        self._reservoir_count += 1
        if len(self.latency_reservoir) < _CATEGORY_RESERVOIR_SIZE:
            self.latency_reservoir.append(latency_ms)
        else:
            j = random.randint(0, self._reservoir_count - 1)
            if j < _CATEGORY_RESERVOIR_SIZE:
                self.latency_reservoir[j] = latency_ms


@dataclass
class _MinuteBucket:
    """Aggregated metrics for a single 1-minute window."""

    minute_ts: int  # Unix timestamp floored to minute
    request_count: int = 0
    error_4xx: int = 0
    error_5xx: int = 0
    latency_sum: float = 0.0
    latency_reservoir: list[float] = field(default_factory=list)
    _reservoir_count: int = 0
    by_category: dict[str, _CategoryBucket] = field(default_factory=dict)
    by_method: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    by_status: dict[str, int] = field(default_factory=lambda: defaultdict(int))

    def record(
        self,
        category: str,
        method: str,
        status_code: int,
        latency_ms: float,
    ) -> None:
        self.request_count += 1
        if 400 <= status_code < 500:
            self.error_4xx += 1
        elif status_code >= 500:
            self.error_5xx += 1
        self.latency_sum += latency_ms
        cat_bucket = self.by_category.get(category)
        if cat_bucket is None:
            cat_bucket = _CategoryBucket()
            self.by_category[category] = cat_bucket
        cat_bucket.record(status_code, latency_ms)
        self.by_method[method] += 1
        self.by_status[f"{status_code // 100}xx"] += 1
        # Reservoir sampling for latency percentiles: keep up to
        # _LATENCY_RESERVOIR_SIZE samples per bucket, uniformly sampled.
        self._reservoir_count += 1
        if len(self.latency_reservoir) < _LATENCY_RESERVOIR_SIZE:
            self.latency_reservoir.append(latency_ms)
        else:
            j = random.randint(0, self._reservoir_count - 1)
            if j < _LATENCY_RESERVOIR_SIZE:
                self.latency_reservoir[j] = latency_ms


@dataclass
class _WindowStats:
    window_seconds: int
    request_count: int = 0
    error_4xx: int = 0
    error_5xx: int = 0
    latencies: list[float] = field(default_factory=list)

    @property
    def error_rate(self) -> float:
        if self.request_count == 0:
            return 0.0
        return (self.error_4xx + self.error_5xx) / self.request_count

    @property
    def requests_per_minute(self) -> float:
        if self.window_seconds == 0:
            return 0.0
        return (self.request_count / self.window_seconds) * 60.0

    def percentile(self, p: float) -> float:
        if not self.latencies:
            return 0.0
        sorted_l = sorted(self.latencies)
        idx = int(len(sorted_l) * p / 100.0)
        idx = min(idx, len(sorted_l) - 1)
        return sorted_l[idx]

    def to_dict(self) -> dict[str, Any]:
        return {
            "window_seconds": self.window_seconds,
            "request_count": self.request_count,
            "error_4xx": self.error_4xx,
            "error_5xx": self.error_5xx,
            "error_rate": round(self.error_rate, 4),
            "requests_per_minute": round(self.requests_per_minute, 2),
            "latency_p50_ms": round(self.percentile(50), 2),
            "latency_p95_ms": round(self.percentile(95), 2),
            "latency_p99_ms": round(self.percentile(99), 2),
            "latency_avg_ms": round(
                sum(self.latencies) / len(self.latencies), 2
            ) if self.latencies else 0.0,
        }


# ---------------------------------------------------------------------------
# Collector
# ---------------------------------------------------------------------------

_MAX_BUCKETS = 20  # Keep 20 minutes of 1-minute buckets


class MetricsCollector:
    """Time-bucketed sliding-window request metrics store.

    Records are aggregated into 1-minute buckets on write. Reads
    (snapshot, prometheus_text) sum the relevant buckets — O(W) where
    W is the window size in minutes, instead of O(N) record scan.
    """

    def __init__(self) -> None:
        self._buckets: dict[int, _MinuteBucket] = {}
        self._boot_time: float = time.time()

    @staticmethod
    def _minute_key(ts: float | None = None) -> int:
        return int((ts or time.time()) // 60) * 60

    def _get_or_create_bucket(self, minute_ts: int) -> _MinuteBucket:
        bucket = self._buckets.get(minute_ts)
        if bucket is not None:
            return bucket
        # Evict old buckets beyond retention window
        if len(self._buckets) >= _MAX_BUCKETS:
            oldest = min(self._buckets)
            del self._buckets[oldest]
        bucket = _MinuteBucket(minute_ts=minute_ts)
        self._buckets[minute_ts] = bucket
        return bucket

    def record(
        self,
        method: str,
        path: str,
        status_code: int,
        latency_ms: float,
    ) -> None:
        minute_ts = self._minute_key()
        bucket = self._get_or_create_bucket(minute_ts)
        bucket.record(
            category=_categorise_route(path),
            method=method,
            status_code=status_code,
            latency_ms=latency_ms,
        )

    def _buckets_in_window(self, seconds: int) -> list[_MinuteBucket]:
        cutoff = self._minute_key() - seconds
        return [b for b in self._buckets.values() if b.minute_ts >= cutoff]

    def _window_stats(self, seconds: int) -> _WindowStats:
        stats = _WindowStats(window_seconds=seconds)
        for b in self._buckets_in_window(seconds):
            stats.request_count += b.request_count
            stats.error_4xx += b.error_4xx
            stats.error_5xx += b.error_5xx
            stats.latencies.extend(b.latency_reservoir)
        return stats

    def _category_breakdown(self, seconds: int) -> dict[str, dict[str, Any]]:
        merged: dict[str, _WindowStats] = {}
        for b in self._buckets_in_window(seconds):
            for cat, cb in b.by_category.items():
                if cat not in merged:
                    merged[cat] = _WindowStats(window_seconds=seconds)
                m = merged[cat]
                m.request_count += cb.request_count
                m.error_4xx += cb.error_4xx
                m.error_5xx += cb.error_5xx
                m.latencies.extend(cb.latency_reservoir)
        return {cat: stats.to_dict() for cat, stats in sorted(merged.items())}

    def _method_breakdown(self, seconds: int) -> dict[str, int]:
        methods: dict[str, int] = {}
        for b in self._buckets_in_window(seconds):
            for method, count in b.by_method.items():
                methods[method] = methods.get(method, 0) + count
        return dict(sorted(methods.items()))

    def _status_breakdown(self, seconds: int) -> dict[str, int]:
        statuses: dict[str, int] = {}
        for b in self._buckets_in_window(seconds):
            for bucket_name, count in b.by_status.items():
                statuses[bucket_name] = statuses.get(bucket_name, 0) + count
        return dict(sorted(statuses.items()))

    def snapshot(self) -> dict[str, Any]:
        now = time.time()
        return {
            "uptime_seconds": round(now - self._boot_time, 1),
            "total_buckets": len(self._buckets),
            "windows": {
                "1m": self._window_stats(60).to_dict(),
                "5m": self._window_stats(300).to_dict(),
                "15m": self._window_stats(900).to_dict(),
            },
            "by_category_5m": self._category_breakdown(300),
            "by_method_5m": self._method_breakdown(300),
            "by_status_5m": self._status_breakdown(300),
            "generated_at": now,
        }

    def prometheus_text(self) -> str:
        """Render metrics in Prometheus exposition format (text/plain 0.0.4).

        Allows scraping by Prometheus, Grafana Agent, or any compatible
        collector without adding a dependency on the prometheus_client lib.
        """
        lines: list[str] = []
        now = time.time()
        uptime = now - self._boot_time

        lines.append("# HELP gateway_uptime_seconds Seconds since gateway boot.")
        lines.append("# TYPE gateway_uptime_seconds gauge")
        lines.append(f"gateway_uptime_seconds {uptime:.1f}")
        lines.append("")

        for window_label, window_s in [("1m", 60), ("5m", 300), ("15m", 900)]:
            stats = self._window_stats(window_s)
            pfx = f"gateway_http_{window_label}"
            lines.append(f"# HELP {pfx}_requests_total Request count in the {window_label} window.")
            lines.append(f"# TYPE {pfx}_requests_total gauge")
            lines.append(f'{pfx}_requests_total {stats.request_count}')
            lines.append(f'{pfx}_errors_4xx {stats.error_4xx}')
            lines.append(f'{pfx}_errors_5xx {stats.error_5xx}')
            lines.append(f'{pfx}_latency_p50_ms {stats.percentile(50):.2f}')
            lines.append(f'{pfx}_latency_p95_ms {stats.percentile(95):.2f}')
            lines.append(f'{pfx}_latency_p99_ms {stats.percentile(99):.2f}')
            lines.append("")

        breakdown = self._category_breakdown(300)
        for cat, cat_stats in breakdown.items():
            lines.append(f'gateway_http_5m_by_category{{category="{cat}"}} {cat_stats["request_count"]}')

        lines.append("")
        status_bd = self._status_breakdown(300)
        for bucket_name, count in status_bd.items():
            lines.append(f'gateway_http_5m_by_status{{status="{bucket_name}"}} {count}')

        lines.append("")
        return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_collector: MetricsCollector | None = None


def get_metrics_collector() -> MetricsCollector:
    global _collector
    if _collector is None:
        _collector = MetricsCollector()
    return _collector


# ---------------------------------------------------------------------------
# ASGI middleware
# ---------------------------------------------------------------------------

class MetricsMiddleware(BaseHTTPMiddleware):
    """Records request latency and status for every HTTP request."""

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)
        self._collector = get_metrics_collector()

    async def dispatch(self, request: Request, call_next) -> Response:  # type: ignore[override]
        start = time.monotonic()
        response: Response | None = None
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        except Exception:
            status_code = 500
            raise
        finally:
            elapsed_ms = (time.monotonic() - start) * 1000.0
            self._collector.record(
                method=request.method,
                path=request.url.path,
                status_code=status_code,
                latency_ms=elapsed_ms,
            )
