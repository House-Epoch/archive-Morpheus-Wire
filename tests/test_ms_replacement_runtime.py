"""A separately authorized request never consumes or erases its predecessor."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.runtime import DirectorRuntime
from pipeline.production.recovery import recover_paid_requests
from web.routes.production_runs import storage_replacement_target


@pytest.mark.parametrize('status', ['operator_reconciliation', 'replacement_required'])
def test_missing_response_action_requires_exact_classified_pending_or_recovery_shape(status):
    attempt = str(uuid4())
    detail = {'format': 'ms.paid_recovery/v1', 'results': [{'attempt_id': attempt,
        'result': {'status': status, 'reason': 'provider_response_unavailable'}}]}
    assert storage_replacement_target(detail, failure_kind='provider_response_unavailable') == attempt
    assert storage_replacement_target(detail) is None
    ambiguous = deepcopy(detail)
    ambiguous['results'][0]['result']['reason'] = 'provider_recovery_window_exhausted'
    assert storage_replacement_target(ambiguous, failure_kind='provider_response_unavailable') is None
    assert storage_replacement_target({'format': 'ms.director_pending/v1', 'attempt_id': attempt,
        'provider_reason': 'provider_response_unavailable'}, failure_kind='provider_response_unavailable') == attempt
    assert storage_replacement_target({'message': 'provider_response_unavailable', 'attempt_id': attempt},
        failure_kind='provider_response_unavailable') is None


def test_only_classified_storage_failure_offers_an_owner_replacement():
    attempt = str(uuid4())
    detail = {'format': 'ms.paid_recovery/v1', 'results': [{'attempt_id': attempt,
        'result': {'status': 'operator_reconciliation', 'reason': 'provider_storage_limit'}}]}
    assert storage_replacement_target(detail) == attempt
    detail['results'][0]['result']['reason'] = 'awaiting_same_response'
    assert storage_replacement_target(detail) is None
    assert storage_replacement_target({'format': 'ms.director_pending/v1', 'attempt_id': attempt,
        'provider_reason': 'provider_storage_limit'}) == attempt
    assert storage_replacement_target({'message': 'provider_storage_limit', 'attempt_id': attempt}) is None


@pytest.mark.asyncio
async def test_fresh_runtime_follows_only_authorized_replacement_and_counts_it_as_repair(monkeypatch):
    from pipeline.production import replacements
    identity = {'project_id': 'test-project', 'user_id': str(uuid4()), 'run_id': str(uuid4())}
    revision = {'board_revision': 'current-board'}
    runtime = DirectorRuntime.__new__(DirectorRuntime)
    runtime.identity, runtime.context, runtime.repair = identity, identity, None
    original_id = runtime.id('authoring_visuals', 'owner', revision)
    new_id = str(uuid4())
    original = {'id': original_id, 'category': 'agent', 'status': 'submitted', 'provider_request_id': 'provider-original',
        'maximum_micro_usd': 2_598_304}
    before = deepcopy(original)
    async def select(table, *, filters):
        return [deepcopy(original)] if filters['id'] == 'eq.' + original_id else []
    runtime.client = SimpleNamespace(select_rows=select)
    mapping = {'original_attempt_id': original_id, 'replacement_attempt_id': new_id, 'revision_stamp': revision}
    service = SimpleNamespace(for_original=AsyncMock(return_value=None))
    monkeypatch.setattr(replacements, 'ReasoningReplacements', lambda _: service)
    assert await runtime.attempt_id('authoring_visuals', 'owner', revision) == original_id
    service.for_original.return_value = mapping
    assert await runtime.attempt_id('authoring_visuals', 'owner', revision) == new_id
    assert await runtime.attempt_id('authoring_visuals', 'owner', revision) == new_id
    assert runtime.reasoning_reservation_options(new_id) == {'repair': True, 'purpose': 'contract_repair'}
    assert original == before
    mapping['revision_stamp'] = {'board_revision': 'different'}
    with pytest.raises(DirectorInputError, match='revision'):
        await runtime.attempt_id('authoring_visuals', 'owner', revision)


@pytest.mark.asyncio
@pytest.mark.parametrize('original_status', ['submitted', 'complete', 'failed'])
async def test_reconciled_original_cannot_revert_authorized_lineage_or_lose_repair_cap_after_stop(monkeypatch, original_status):
    from pipeline.production import replacements
    identity = {'project_id': 'test-project', 'user_id': str(uuid4()), 'run_id': str(uuid4())}
    revision = {'board_revision': 'current-board'}
    runtime = DirectorRuntime.__new__(DirectorRuntime)
    runtime.identity, runtime.context, runtime.repair = identity, identity, None
    original_id = runtime.id('authoring_visuals', 'owner', revision)
    replacement_id = str(uuid4())
    original = {'id': original_id, 'category': 'agent', 'status': original_status}
    replacement = {'id': replacement_id, 'category': 'agent', 'status': 'submitted'}
    async def select(table, *, filters):
        return [deepcopy(row) for row in [original, replacement] if filters['id'] == 'eq.' + row['id']]
    async def lookup(**kwargs):
        if kwargs['attempt_id'] == original_id:
            return {'original_attempt_id': original_id, 'replacement_attempt_id': replacement_id, 'revision_stamp': revision}
        return None
    runtime.client = SimpleNamespace(select_rows=select)
    monkeypatch.setattr(replacements, 'ReasoningReplacements',
                        lambda _: SimpleNamespace(for_original=lookup))
    assert await runtime.attempt_id('authoring_visuals', 'owner', revision) == replacement_id
    replacement.update(status='canceled', cancel_requested=True,
        stopped_before_submission={'format': 'ms.owner_stop_before_submission/v1', 'reason': 'owner_stop',
            'fence_version': 1, 'stopped_at': '2026-09-06T00:00:00Z',
            'job_id': str(uuid4()), 'fence_token': str(uuid4())})
    resumed = await runtime.attempt_id('authoring_visuals', 'owner', revision)
    assert resumed not in {original_id, replacement_id}
    assert await runtime.attempt_id('authoring_visuals', 'owner', revision) == resumed
    assert runtime.reasoning_reservation_options(resumed) == {'repair': True, 'purpose': 'contract_repair'}


@pytest.mark.asyncio
async def test_automatic_recovery_preserves_replaced_debt_without_blocking_distinct_request(monkeypatch, tmp_path):
    from pipeline.production import recovery, replacements
    identity = {'project_id': 'test-project', 'user_id': str(uuid4()), 'run_id': str(uuid4())}
    original = {'id': str(uuid4()), 'run_id': identity['run_id'], 'category': 'agent', 'target_id': 'owner:owner',
        'status': 'submitted', 'provider_request_id': 'original-response', 'revision_stamp': {'board_revision': 'b1'},
        'maximum_micro_usd': 2_598_304}
    replacement = {'authorization_id': str(uuid4()), 'original_attempt_id': original['id'],
        'replacement_attempt_id': str(uuid4()), 'revision_stamp': original['revision_stamp']}
    db = SimpleNamespace(select_rows=AsyncMock(return_value=[original]), rpc=AsyncMock(return_value={'valid': True, 'project_id': 'test-project'}))
    monkeypatch.setattr(recovery, 'ProductionBudget', lambda *a, **kw: SimpleNamespace(snapshot=AsyncMock()))
    monkeypatch.setattr(replacements, 'ReasoningReplacements', lambda _: SimpleNamespace(list_for_run=AsyncMock(return_value=[replacement])))
    transport = SimpleNamespace(retrieve=AsyncMock(), submit=AsyncMock())
    args = {**identity, 'project_dir': tmp_path, 'job_id': str(uuid4()), 'fence_token': str(uuid4()), 'fence_version': 1,
        'reasoning_transport': transport, 'image_transport': None, 'video_transport': None}
    result = await recover_paid_requests(db, **args, include_replaced=False)
    assert result['results'][0]['result']['status'] == 'operator_replaced_pending_reconciliation'
    assert result['results'][0]['result']['retained_maximum_micro_usd'] == 2_598_304
    transport.retrieve.assert_not_awaited()
    transport.submit.assert_not_awaited()
    # Explicit reconciliation still reaches the original request. It is not
    # removed from the independently callable recovery service.
    paid = SimpleNamespace(execute=AsyncMock(return_value={'status': 'paid_response_recovered'}))
    monkeypatch.setattr(recovery, '_ReceiptOnlyReasoning', lambda *a, **kw: paid)
    result = await recover_paid_requests(db, **args)
    assert result['results'][0]['result']['status'] == 'paid_response_recovered'
    assert paid.execute.await_args.kwargs['attempt_id'] == original['id']
