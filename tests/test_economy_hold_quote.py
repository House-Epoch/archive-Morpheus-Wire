from __future__ import annotations

import asyncio
import math

from core import economy


def test_required_hold_credits_is_buffered_ceiling_with_floor() -> None:
    estimated_usd = 2.5
    raw = economy.estimate_job_cost(
        estimated_usd,
        economy.FALLBACK_MARKUP_RATES["payg"],
    )

    assert economy.required_hold_credits_for_job(
        estimated_usd,
        buffer_percent=0.20,
    ) == math.ceil(raw * 1.20 - 1e-9)
    assert economy.required_hold_credits_for_job(
        0.0,
        min_hold_credits=7,
        buffer_percent=0.20,
    ) == 7


def test_preflight_uses_same_required_hold_calculation(monkeypatch) -> None:
    class Persistence:
        def __init__(self) -> None:
            self.hold_credits = 0
            self.balance = 10_000

        async def get_wallet(self, _user_id):
            return {"balance_credits": self.balance}

        async def debit_credits(self, _user_id, credits, *_args, **_kwargs):
            self.hold_credits = int(credits)
            self.balance -= int(credits)
            return {"id": "txn-1"}

        async def create_hold(self, **kwargs):
            assert int(kwargs["hold_credits"]) == self.hold_credits
            return {"id": "hold-1"}

    persistence = Persistence()
    monkeypatch.setattr(economy, "economy_enabled", lambda: True)
    monkeypatch.setattr(economy, "economy_audit_mode", lambda: False)
    monkeypatch.setattr(economy, "get_economy_persistence", lambda: persistence)

    async def tier(_user_id):
        return "payg", economy.FALLBACK_MARKUP_RATES["payg"]

    monkeypatch.setattr(economy, "resolve_user_tier", tier)
    monkeypatch.setattr(economy, "hold_buffer_percent", lambda: 0.20)
    estimated_usd = 4.25
    expected = economy.required_hold_credits_for_job(
        estimated_usd,
        markup_rate=economy.FALLBACK_MARKUP_RATES["payg"],
        tier_id="payg",
        min_hold_credits=3,
        buffer_percent=0.20,
    )

    result = asyncio.run(
        economy.economy_preflight_gate(
            "user-1",
            "project-1:media_restyle",
            estimated_base_cost_usd=estimated_usd,
            min_hold_credits=3,
        )
    )

    assert result.allowed is True
    assert result.required_hold_credits == expected
    assert persistence.hold_credits == expected

