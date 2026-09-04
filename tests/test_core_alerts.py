from __future__ import annotations

import asyncio
from typing import Any

from core import alerts


def test_dispatch_alert_noops_without_webhook(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_ALERTS_WEBHOOK_URL", "")

    asyncio.run(alerts.dispatch_alert("ERROR", "test_alert"))


def test_dispatch_alert_posts_bounded_payload_and_dedupes(monkeypatch) -> None:
    sent: list[dict[str, Any]] = []

    class FakeResponse:
        status_code = 200
        text = "ok"

    class FakeAsyncClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> "FakeAsyncClient":
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        async def post(
            self,
            url: str,
            *,
            json: dict[str, Any],
            headers: dict[str, str],
        ) -> FakeResponse:
            sent.append({"url": url, "json": json, "headers": headers})
            return FakeResponse()

    monkeypatch.setenv("MORPHEUSWIRE_ALERTS_WEBHOOK_URL", "https://example.test/webhook")
    monkeypatch.setattr(alerts, "_recent_hashes", {})
    monkeypatch.setattr(alerts.httpx, "AsyncClient", FakeAsyncClient)

    asyncio.run(
        alerts.dispatch_alert(
            "ERROR",
            "test_alert",
            source="unit",
            message="x" * 600,
        )
    )
    asyncio.run(alerts.dispatch_alert("ERROR", "test_alert", source="unit"))

    assert len(sent) == 1
    assert sent[0]["url"] == "https://example.test/webhook"
    assert sent[0]["headers"] == {"Content-Type": "application/json"}
    payload = sent[0]["json"]
    assert payload["level"] == "ERROR"
    assert payload["alert_type"] == "test_alert"
    assert payload["source"] == "unit"
    assert payload["details"]["message"] == "x" * 500


def test_stalled_alert_settings_read_environment(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_ALERTS_STALLED_SWEEP_INTERVAL_SEC", "42")
    monkeypatch.setenv("MORPHEUSWIRE_ALERTS_STALLED_THRESHOLD_MIN", "7")

    assert alerts.stalled_sweep_interval_seconds() == 42
    assert alerts.stalled_threshold_minutes() == 7
