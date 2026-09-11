"""Real cloud artifact boundary with intercepted provider GETs; no paid calls."""
import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from pipeline.directing import paid
from pipeline.production.board import canonical
from tests.test_ms_reasoning_storage_failure import DIGEST, RESPONSE, setup_service


def missing(identity=RESPONSE):
    return paid.ProviderHTTPFailure(404, canonical({'code': 'not-found',
        'error': f'Response with id={identity} not found'}), truncated=False, api_key='test-secret-key')


def options(db):
    return {'project_id': 'test-project', 'user_id': db.user, 'run_id': db.attempt['run_id'],
        'attempt_id': db.attempt['id'], 'job_id': str(uuid4()), 'fence_token': str(uuid4()), 'fence_version': 1}


def clock(monkeypatch):
    times = [datetime(2026, 9, 11, 12, tzinfo=timezone.utc)]
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return times[0]
    monkeypatch.setattr(paid, 'datetime', Clock)
    return times


@pytest.mark.asyncio
async def test_missing_deadline_survives_discard_and_parks_without_refunding_or_reposting(monkeypatch, tmp_path):
    times = clock(monkeypatch)
    db, fresh = await setup_service()
    initial, budget = deepcopy(db.attempt), deepcopy(db.budget)
    opts = options(db)
    service, transport = fresh()
    transport.retrieve.side_effect = missing()
    assert (await service.execute(**opts))['status'] == 'awaiting_same_response'
    first_ref = db.attempt['diagnostic_manifests'][-1]
    first_bytes = (await service.cloud.read(project_id='test-project', user_id=db.user,
        artifact_id=first_ref['artifact_id']))[1]
    assert json.loads(first_bytes)['missing_since'] == times[0].isoformat()
    transport.submit.assert_not_called()
    del service, transport
    # The replacement service gets no prior memory or scratch. Only Storage
    # bytes and the database attempt retain the recovery deadline.
    scratch = tmp_path / 'old-worker'
    scratch.mkdir(); scratch.rmdir()
    times[0] += paid.MISSING_RESPONSE_GRACE - timedelta(seconds=1)
    service, transport = fresh()
    transport.retrieve.side_effect = missing()
    assert (await service.execute(**opts))['status'] == 'awaiting_same_response'
    assert db.attempt['diagnostic_manifests'][-1] == first_ref
    del service, transport
    times[0] += timedelta(seconds=1)
    service, transport = fresh()
    transport.retrieve.side_effect = missing()
    result = await service.execute(**opts)
    assert result['status'] == 'operator_reconciliation'
    assert result['reason'] == 'provider_response_unavailable'
    transport.retrieve.assert_awaited_once_with(RESPONSE)
    transport.submit.assert_not_called()
    service.budget.settle_attempt.assert_not_called()
    del service, transport
    service, transport = fresh()
    assert (await service.execute(**opts))['reason'] == 'provider_response_unavailable'
    transport.retrieve.assert_not_called()
    transport.submit.assert_not_called()
    assert db.budget == budget
    assert {k: v for k, v in db.attempt.items() if k != 'diagnostic_manifests'} == {
        k: v for k, v in initial.items() if k != 'diagnostic_manifests'}


@pytest.mark.asyncio
async def test_delayed_success_can_be_saved_even_after_missing_grace(monkeypatch):
    times = clock(monkeypatch)
    db, fresh = await setup_service()
    service, transport = fresh()
    opts = options(db)
    transport.retrieve.side_effect = missing()
    await service.execute(**opts)
    del service, transport
    times[0] += timedelta(hours=1)
    service, transport = fresh()
    response = {'id': RESPONSE, 'status': 'completed', 'output': [], 'usage': {}}
    transport.retrieve.return_value = response
    result = await service.execute(**opts)
    assert result['status'] == 'awaiting_actual_cost'
    ref = service.budget.record_response.await_args.kwargs['response_manifest']
    _, raw = await service.cloud.read(project_id='test-project', user_id=db.user, artifact_id=ref['artifact_id'])
    assert json.loads(raw) == response
    transport.submit.assert_not_called()


@pytest.mark.asyncio
async def test_historical_missing_evidence_starts_one_window_and_foreign_404_cannot_park(monkeypatch):
    times = clock(monkeypatch)
    db, fresh = await setup_service()
    service, transport = fresh()
    ref = await service.cloud.put(project_id='test-project', user_id=db.user, role='observation',
        media_type='application/json', content=canonical({**missing().evidence,
            'request_digest': DIGEST, 'provider_request_id': RESPONSE}))
    db.attempt['diagnostic_manifests'] = [ref.reference()]
    transport.retrieve.side_effect = missing()
    assert (await service.execute(**options(db)))['status'] == 'awaiting_same_response'
    times[0] += timedelta(hours=1)
    service, transport = fresh()
    transport.retrieve.side_effect = missing('another-response')
    result = await service.execute(**options(db))
    assert result['status'] == 'operator_reconciliation'
    assert result['reason'] == 'provider_recovery_window_exhausted'
    assert not any([json.loads((await service.cloud.read(project_id='test-project', user_id=db.user,
        artifact_id=item['artifact_id']))[1]).get('failure_class') == 'provider_response_unavailable'
        for item in db.attempt['diagnostic_manifests']])
    transport.submit.assert_not_called()
