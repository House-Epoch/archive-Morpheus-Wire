from __future__ import annotations

from types import SimpleNamespace

import pytest

from web import economy_api


@pytest.fixture
def unavailable_economy(monkeypatch):
    async def require_user(_request):
        return "user-1"

    monkeypatch.setattr(economy_api, "_require_user", require_user)
    monkeypatch.setattr(economy_api, "get_economy_persistence", lambda: None)
    return SimpleNamespace(headers={})


@pytest.mark.parametrize(
    "call",
    [
        lambda request: economy_api.get_balance(request),
        lambda request: economy_api.get_subscription(request),
        lambda request: economy_api.list_transactions(request),
        lambda request: economy_api.usage_history(request),
    ],
)
async def test_financial_reads_fail_closed_instead_of_returning_false_zero(
    unavailable_economy,
    call,
):
    with pytest.raises(economy_api.HTTPException) as exc_info:
        await call(unavailable_economy)

    assert exc_info.value.status_code == 503
    assert "temporarily unavailable" in str(exc_info.value.detail)


async def test_public_catalog_reads_report_unavailable(monkeypatch):
    monkeypatch.setattr(economy_api, "get_economy_persistence", lambda: None)

    with pytest.raises(economy_api.HTTPException) as tiers_error:
        await economy_api.list_tiers()
    with pytest.raises(economy_api.HTTPException) as packs_error:
        await economy_api.list_packs(SimpleNamespace(headers={}))

    assert tiers_error.value.status_code == 503
    assert packs_error.value.status_code == 503
