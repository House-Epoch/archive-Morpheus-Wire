from __future__ import annotations

import asyncio

from core import economy, economy_settlement


def test_completed_usage_is_charged_once_without_a_hold(monkeypatch) -> None:
    class Persistence:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        async def list_usage_unit_costs(self, usage_job_id: str):
            assert usage_job_id == "usage-1"
            return [
                {
                    "provider": "deepseek",
                    "model": "deepseek-chat",
                    "request_kind": "text",
                    "provider_reported_cost_usd": 0.02,
                },
                {
                    "provider": "replicate",
                    "model": "seedance",
                    "request_kind": "video",
                    "provider_reported_cost_usd": 0.25,
                    "billing_item_id": "media-item-1",
                },
            ]

        async def apply_incremental_charge(self, **kwargs):
            self.calls.append(kwargs)
            return {"reason": "charged", "charged_credits": kwargs["total_credits_now"]}

    persistence = Persistence()
    monkeypatch.setattr(economy_settlement, "economy_enabled", lambda: True)
    monkeypatch.setattr(economy_settlement, "get_economy_persistence", lambda: persistence)

    async def tier(_user_id: str):
        return "payg", 0.5

    monkeypatch.setattr(economy_settlement, "resolve_user_tier", tier)
    result = asyncio.run(
        economy_settlement.settle_postpaid_usage_job(
            "user-1", "project-1:atom_outline", usage_job_id="usage-1"
        )
    )
    assert result["reason"] == "charged"
    assert persistence.calls[0]["usage_job_id"] == "usage-1"
    assert persistence.calls[0]["project_id"] == "project-1"
    assert persistence.calls[0]["total_credits_now"] > 0
    assert persistence.calls[0]["metadata"]["usage_row_count"] == 1
    assert persistence.calls[0]["metadata"]["media_item_rows_excluded"] == 1
    assert result["billable_usd"] == persistence.calls[0]["metadata"]["billable_usd"]
    assert result["actual_base_cost_usd"] == result["billable_usd"]
    assert result["cost_route"]["basis"] == persistence.calls[0]["metadata"]["cost_basis"]


def test_preflight_never_writes_a_hold(monkeypatch) -> None:
    class Persistence:
        async def get_wallet(self, _user_id: str):
            return {"balance_credits": 10}

        async def create_hold(self, **_kwargs):
            raise AssertionError("credit holds are forbidden")

    monkeypatch.setattr(economy, "economy_enabled", lambda: True)
    monkeypatch.setattr(economy, "economy_audit_mode", lambda: False)
    monkeypatch.setattr(economy, "get_economy_persistence", lambda: Persistence())

    async def tier(_user_id: str):
        return "payg", economy.FALLBACK_MARKUP_RATES["payg"]

    monkeypatch.setattr(economy, "resolve_user_tier", tier)
    result = asyncio.run(
        economy.economy_preflight_gate(
            "user-1", "project-1:atom_outline", estimated_base_cost_usd=50
        )
    )
    assert result.allowed is True
    assert result.hold_id is None
    assert result.reason == "solvency_check_passed"
