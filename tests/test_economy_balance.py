from __future__ import annotations

import asyncio
import json

from starlette.requests import Request

from web import economy_api


class FakeBalancePersistence:
    async def get_wallet(self, user_id: str) -> dict:
        assert user_id == "user-1"
        return {
            "balance_credits": 65,
            "lifetime_purchased": 100,
            "lifetime_spent": 35,
            "lifetime_granted": 0,
        }

    async def get_wallet_spend_summary(self, user_id: str) -> dict:
        assert user_id == "user-1"
        return {"held_credits": 20, "settled_spent_credits": 15}


def test_balance_separates_open_holds_from_settled_spend(monkeypatch) -> None:
    async def require_user(_request: Request) -> str:
        return "user-1"

    async def tier(_user_id: str) -> tuple[str, float]:
        return "payg", 1.8571

    monkeypatch.setattr(economy_api, "_require_user", require_user)
    monkeypatch.setattr(
        economy_api,
        "get_economy_persistence",
        lambda: FakeBalancePersistence(),
    )
    monkeypatch.setattr(economy_api, "resolve_user_tier", tier)
    request = Request({"type": "http", "method": "GET", "path": "/"})

    response = asyncio.run(economy_api.get_balance(request))
    body = json.loads(response.body)

    assert body["lifetime_spent"] == 35
    assert body["held_credits"] == 20
    assert body["settled_spent_credits"] == 15
