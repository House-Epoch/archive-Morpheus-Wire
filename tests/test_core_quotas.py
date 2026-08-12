from __future__ import annotations

import asyncio
from typing import Any

from core import quotas


def test_check_team_quota_allows_when_persistence_disabled(monkeypatch) -> None:
    """No Supabase means nothing can be billed, so there is no ceiling to hold.

    Deliberately still an allow: the economy gate degrades identically for the
    same condition, so refusing here would break local dev without protecting
    any spend. The case that must fail closed is persistence being configured
    and its lookups failing — covered below.
    """
    monkeypatch.setattr(quotas, "get_usage_persistence", lambda: None)

    decision = asyncio.run(quotas.check_team_quota("team-a"))

    assert decision.allowed is True
    assert decision.reason == "persistence_disabled"
    assert decision.as_dict()["usage"]["jobs_limit"] is None


def test_quota_backend_outage_denies_instead_of_granting_unlimited(monkeypatch) -> None:
    """A transient Supabase error used to read as ``within_quota``.

    The quota lookup returning nothing leaves every ceiling ``None``, which the
    comparison chain treats as unlimited -- so one database blip handed a team
    unmetered spend on the paid path.
    """

    class Flaky:
        async def rpc(self, name: str, *, payload: dict[str, Any]):
            raise RuntimeError("supabase unavailable")

    monkeypatch.setattr(quotas, "get_usage_persistence", Flaky)
    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", "true")
    monkeypatch.delenv(quotas.QUOTA_MAINTENANCE_MODE_ENV, raising=False)

    decision = asyncio.run(quotas.check_team_quota("team-a"))

    assert decision.allowed is False
    assert decision.reason == "team_quota_lookup_failed"


def test_maintenance_mode_is_the_explicit_way_to_keep_serving(monkeypatch) -> None:
    """Serving through an outage stays possible -- but only on purpose."""

    class Flaky:
        async def rpc(self, name: str, *, payload: dict[str, Any]):
            raise RuntimeError("supabase unavailable")

    monkeypatch.setattr(quotas, "get_usage_persistence", Flaky)
    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", "true")
    monkeypatch.setenv(quotas.QUOTA_MAINTENANCE_MODE_ENV, "allow")

    decision = asyncio.run(quotas.check_team_quota("team-a"))

    assert decision.allowed is True
    assert decision.reason == "team_quota_lookup_failed_maintenance_allow"


def test_check_team_quota_blocks_and_emits_alerts(monkeypatch) -> None:
    class UsagePersistence:
        async def rpc(
            self,
            name: str,
            *,
            payload: dict[str, Any],
        ) -> list[dict[str, Any]]:
            assert payload == {"target_team_id": "team-a"}
            if name == "resolve_morpheuswire_team_quota":
                return [
                    {
                        "tier": "pro",
                        "jobs_limit_monthly": 2,
                        "tokens_limit_monthly": None,
                        "cost_limit_monthly_usd": None,
                        "alert_threshold_percent": 80,
                        "feature_flags": {"can_export_csv": True},
                    }
                ]
            if name == "morpheuswire_team_usage_mtd":
                return [{"jobs_count": 2, "total_tokens": 0, "total_cost_usd": 0.0}]
            raise AssertionError(f"unexpected rpc {name}")

    class UsageTracker:
        def __init__(self) -> None:
            self.alerts: list[dict[str, Any]] = []

        async def emit_alert(self, **kwargs: Any) -> None:
            self.alerts.append(kwargs)

    tracker = UsageTracker()
    dispatched: list[dict[str, Any]] = []

    async def dispatch_alert(level: str, alert_type: str, **kwargs: Any) -> None:
        dispatched.append({"level": level, "alert_type": alert_type, **kwargs})

    monkeypatch.setattr(quotas, "get_usage_persistence", UsagePersistence)
    monkeypatch.setattr(quotas, "get_usage_tracker", lambda: tracker)
    monkeypatch.setattr(quotas, "dispatch_alert", dispatch_alert)

    decision = asyncio.run(
        quotas.check_team_quota("team-a", expected_additional_jobs=1)
    )

    assert decision.allowed is False
    assert decision.reason == "jobs_quota_exceeded"
    assert decision.jobs_used == 3
    assert decision.utilization_percent_jobs == 150.0
    assert tracker.alerts == [
        {
            "team_id": "team-a",
            "alert_kind": "quota_exceeded",
            "severity": "critical",
            "percent_used": 150.0,
            "message": "Jobs usage at 150.0% of the monthly quota (threshold 80%).",
            "details": {"dimension": "jobs", "tier": "pro"},
        }
    ]
    assert [alert["alert_type"] for alert in dispatched] == [
        "tierguard_threshold_crossed",
        "tierguard_trip",
    ]
