"""Event-loop stalls reach /metrics and the alert sink; the sink reads its URL lazily."""
from __future__ import annotations

from typing import Any

import pytest

from core import alerts
from core import gateway_metrics


def test_loop_stalls_are_monotonic_counters_on_metrics() -> None:
    collector = gateway_metrics.MetricsCollector()
    collector.record_loop_stall(1.5)
    collector.record_loop_stall(0.25)

    text = collector.prometheus_text()

    assert collector.loop_stalls_total == 2
    assert "# TYPE gateway_loop_stalls_total counter" in text
    assert "gateway_loop_stalls_total 2" in text
    assert "gateway_loop_stall_seconds_total 1.750" in text


def test_dispatch_alert_sync_is_a_no_op_without_a_webhook(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_ALERTS_WEBHOOK_URL", raising=False)
    assert alerts.alerts_configured() is False
    assert alerts.dispatch_alert_sync("ERROR", "event_loop_stall", lag_s=2.0) is False


def test_dispatch_alert_sync_posts_and_dedupes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_ALERTS_WEBHOOK_URL", "https://hooks.example.test/alerts")
    monkeypatch.setattr(alerts, "_recent_hashes", {})
    posts: list[dict[str, Any]] = []

    class _Response:
        status_code = 204

    class _Client:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        def __enter__(self) -> "_Client":
            return self

        def __exit__(self, *_exc: Any) -> None:
            return None

        def post(self, url: str, *, json: dict[str, Any], headers: dict[str, str]) -> _Response:
            posts.append({"url": url, "json": json, "headers": headers})
            return _Response()

    monkeypatch.setattr(alerts.httpx, "Client", _Client)

    first = alerts.dispatch_alert_sync("ERROR", "event_loop_stall", source="web", lag_s=1.2, diagnosis="blocking_call_on_loop")
    second = alerts.dispatch_alert_sync("ERROR", "event_loop_stall", source="web", lag_s=1.4)

    assert first is True
    assert second is False, "same level+type inside the dedup window must not post twice"
    assert len(posts) == 1
    payload = posts[0]["json"]
    assert payload["alert_type"] == "event_loop_stall"
    assert payload["source"] == "web"
    assert payload["details"]["diagnosis"] == "blocking_call_on_loop"


def test_dispatch_alert_sync_reads_the_url_lazily(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_ALERTS_WEBHOOK_URL", raising=False)
    assert alerts.alerts_configured() is False
    monkeypatch.setenv("MORPHEUSWIRE_ALERTS_WEBHOOK_URL", "https://hooks.example.test/late")
    assert alerts.alerts_configured() is True
