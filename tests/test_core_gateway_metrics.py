from __future__ import annotations

from core import gateway_metrics
from core.gateway_metrics import MetricsCollector, get_metrics_collector


def test_metrics_collector_snapshots_gateway_windows() -> None:
    collector = MetricsCollector()

    collector.record("GET", "/api/team/team-a/traffic", 200, 12.5)
    collector.record("POST", "/runtime/project-a/api/save", 503, 35.0)

    snapshot = collector.snapshot()

    assert snapshot["windows"]["1m"]["request_count"] == 2
    assert snapshot["windows"]["1m"]["error_5xx"] == 1
    assert snapshot["by_category_5m"]["admin_console"]["request_count"] == 1
    assert snapshot["by_category_5m"]["runtime"]["error_5xx"] == 1
    assert snapshot["by_method_5m"] == {"GET": 1, "POST": 1}
    assert snapshot["by_status_5m"] == {"2xx": 1, "5xx": 1}


def test_metrics_collector_prometheus_text_includes_breakdowns() -> None:
    collector = MetricsCollector()
    collector.record("GET", "/health", 200, 4.0)

    text = collector.prometheus_text()

    assert "gateway_uptime_seconds" in text
    assert "gateway_http_1m_requests_total 1" in text
    assert 'gateway_http_5m_by_category{category="health"} 1' in text
    assert 'gateway_http_5m_by_status{status="2xx"} 1' in text


def test_get_metrics_collector_returns_singleton(monkeypatch) -> None:
    monkeypatch.setattr(gateway_metrics, "_collector", None)

    assert get_metrics_collector() is get_metrics_collector()
