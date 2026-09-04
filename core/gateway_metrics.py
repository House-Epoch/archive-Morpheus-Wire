"""Lightweight in-memory request metrics for the web gateway.

Tracks request counts, error rates, and latency percentiles in sliding
time windows.  Designed for single-replica Railway deployments; the
data is process-local and resets on restart — no external dependencies.

Usage:
    from core.gateway_metrics import get_metrics_collector, MetricsMiddleware

    app.add_middleware(MetricsMiddleware)
    collector = get_metrics_collector()
    snapshot = collector.snapshot()
"""

from __future__ import annotations

import time
from collections import deque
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
    ("/api/team/", "admin_console"),
    ("/api/admin/", "admin_console"),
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
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class _RequestRecord:
    timestamp: float
    method: str
    category: str
    status_code: int
    latency_ms: float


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

_MAX_RECORDS = 50_000  # cap memory; ~4MB at worst


class MetricsCollector:
    """Thread-safe sliding-window request metrics store."""

    def __init__(self) -> None:
        self._records: deque[_RequestRecord] = deque(maxlen=_MAX_RECORDS)
        self._boot_time: float = time.time()
        # Event-loop stalls reported by core.loop_watchdog since boot. True
        # monotonic counters (unlike the sliding-window gauges below), so a
        # scraper can rate() them and alert on any increase.
        self._loop_stalls_total: int = 0
        self._loop_stall_seconds_total: float = 0.0

    def record_loop_stall(self, lag_s: float) -> None:
        self._loop_stalls_total += 1
        self._loop_stall_seconds_total += max(0.0, float(lag_s))

    @property
    def loop_stalls_total(self) -> int:
        return self._loop_stalls_total

    def record(
        self,
        method: str,
        path: str,
        status_code: int,
        latency_ms: float,
    ) -> None:
        self._records.append(_RequestRecord(
            timestamp=time.time(),
            method=method,
            category=_categorise_route(path),
            status_code=status_code,
            latency_ms=latency_ms,
        ))

    def _window_stats(self, seconds: int) -> _WindowStats:
        cutoff = time.time() - seconds
        stats = _WindowStats(window_seconds=seconds)
        for rec in self._records:
            if rec.timestamp < cutoff:
                continue
            stats.request_count += 1
            if 400 <= rec.status_code < 500:
                stats.error_4xx += 1
            elif rec.status_code >= 500:
                stats.error_5xx += 1
            stats.latencies.append(rec.latency_ms)
        return stats

    def _category_breakdown(self, seconds: int) -> dict[str, dict[str, Any]]:
        cutoff = time.time() - seconds
        buckets: dict[str, _WindowStats] = {}
        for rec in self._records:
            if rec.timestamp < cutoff:
                continue
            if rec.category not in buckets:
                buckets[rec.category] = _WindowStats(window_seconds=seconds)
            b = buckets[rec.category]
            b.request_count += 1
            if 400 <= rec.status_code < 500:
                b.error_4xx += 1
            elif rec.status_code >= 500:
                b.error_5xx += 1
            b.latencies.append(rec.latency_ms)
        return {cat: stats.to_dict() for cat, stats in sorted(buckets.items())}

    def _method_breakdown(self, seconds: int) -> dict[str, int]:
        cutoff = time.time() - seconds
        methods: dict[str, int] = {}
        for rec in self._records:
            if rec.timestamp < cutoff:
                continue
            methods[rec.method] = methods.get(rec.method, 0) + 1
        return dict(sorted(methods.items()))

    def _status_breakdown(self, seconds: int) -> dict[str, int]:
        cutoff = time.time() - seconds
        statuses: dict[str, int] = {}
        for rec in self._records:
            if rec.timestamp < cutoff:
                continue
            bucket = f"{rec.status_code // 100}xx"
            statuses[bucket] = statuses.get(bucket, 0) + 1
        return dict(sorted(statuses.items()))

    def snapshot(self) -> dict[str, Any]:
        now = time.time()
        return {
            "uptime_seconds": round(now - self._boot_time, 1),
            "total_records_buffered": len(self._records),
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
        lines.append("# HELP gateway_loop_stalls_total Event-loop stalls reported by the watchdog since boot.")
        lines.append("# TYPE gateway_loop_stalls_total counter")
        lines.append(f"gateway_loop_stalls_total {self._loop_stalls_total}")
        lines.append("# HELP gateway_loop_stall_seconds_total Seconds the event loop was stalled since boot.")
        lines.append("# TYPE gateway_loop_stall_seconds_total counter")
        lines.append(f"gateway_loop_stall_seconds_total {self._loop_stall_seconds_total:.3f}")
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
        for bucket, count in status_bd.items():
            lines.append(f'gateway_http_5m_by_status{{status="{bucket}"}} {count}')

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
