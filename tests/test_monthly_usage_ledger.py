import asyncio
import json
from types import SimpleNamespace

import pytest

from persistence.economy import Economy
from web import economy_api


def test_monthly_summary_uses_unpaged_current_ledger_rpc():
    class Store(Economy):
        def __init__(self):
            pass

        async def rpc(self, name, *, payload):
            assert name == 'morpheuswire_monthly_usage_summary'
            assert payload == {'p_user_id': 'owner'}
            return dict(month_jobs=42, month_credits=6678, month_cost_usd=123, pending_credits=19)

    result = asyncio.run(Store().get_monthly_usage_summary('owner'))
    assert result['month_credits'] == 6678


def test_usage_endpoint_does_not_infer_zero_from_empty_legacy_holds(monkeypatch):
    class Store:
        async def list_usage_jobs_for_user(self, *args, **kwargs): return []
        async def sum_token_usage_by_job(self, *args): return {}
        async def list_all_holds_for_user(self, *args): return []
        async def get_project_names(self, *args): return {}
        async def get_monthly_usage_summary(self, user):
            assert user == 'owner'
            return dict(month_jobs=42, month_credits=6678, month_cost_usd=123, pending_credits=19)

    async def user(request): return 'owner'
    async def tier(user): return 'payg', 0
    monkeypatch.setattr(economy_api, '_require_user', user)
    monkeypatch.setattr(economy_api, 'resolve_user_tier', tier)
    monkeypatch.setattr(economy_api, '_require_persistence', lambda **kwargs: Store())
    body = json.loads(asyncio.run(economy_api.usage_history(SimpleNamespace(), limit=20, offset=40)).body)
    assert body['jobs'] == []
    assert body['summary']['month_credits'] == 6678
    assert body['summary']['month_jobs'] == 42


def test_missing_accounting_rpc_fails_instead_of_fabricating_zero():
    class Store(Economy):
        def __init__(self): pass
        async def rpc(self, *args, **kwargs): return None
    with pytest.raises(RuntimeError, match='unavailable'):
        asyncio.run(Store().get_monthly_usage_summary('owner'))
