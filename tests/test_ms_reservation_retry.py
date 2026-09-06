"""Temporary database admission waits survive cloud restore and worker verification."""
import json
from copy import deepcopy
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing.runtime import DirectorRuntime
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.runs import ProductionRuns, canonical
from tests.test_ms_cloud_artifacts import StorageDouble
from workers import director_result


async def harness(monkeypatch, diagnostic, request, *, attempts=None, corrupt=False):
    db = StorageDouble()
    runs = ProductionRuns(db)
    run_id = diagnostic['run_id']
    db.rpc = AsyncMock(return_value={'valid': True})
    original_select = db.select_rows
    async def select(table, **kwargs):
        if table == 'morpheuswire_production_attempts':
            assert kwargs['filters'] == {'run_id': 'eq.' + run_id, 'id': 'eq.' + diagnostic['attempt_id']}
            return deepcopy(attempts or [])
        return await original_select(table, **kwargs)
    db.select_rows = select
    async def put(value):
        artifact = await runs.cloud.put(project_id='test-project', user_id=db.user,
            content=canonical(value), media_type='application/json', role='manifest')
        return artifact.reference()
    diagnostic = deepcopy(diagnostic)
    diagnostic['request_reference'] = await put(request)
    reference = await put(diagnostic)
    # Only indexed Storage bytes survive into a new verifier service. No runtime or disk cache survives.
    runs.cloud = CloudArtifacts(db, namespace='production')
    runs.get = AsyncMock(return_value={'context': {'prerequisites': []}})
    runs.budget.snapshot = AsyncMock(return_value={'revision_stamp': {'board_revision': 'board-1'}})
    monkeypatch.setattr(director_result, 'ProductionRuns', lambda _: runs)
    monkeypatch.setattr(director_result, 'durable_progress', AsyncMock(return_value={'done': 0, 'expected': 1}))
    db.corrupt = corrupt
    return db, reference


async def verify_emitted_reservation_retry(monkeypatch, runtime, result, stored, state):
    diagnostic = stored[-1]
    request = next(value for value in stored if value.get('request_digest') == diagnostic['request_digest'])
    db, reference = await harness(monkeypatch, diagnostic, request)
    result = {**result, 'diagnostic_reference': reference}
    binding = {'run_id': runtime.context['run_id'], 'operation': 'clips'}
    parsed = director_result.parse_director_result([json.dumps(result)], run_id=binding['run_id'],
        operation=binding['operation'], exit_code=75)
    job = {'id': runtime.fence['job_id'], 'project_fence_token': runtime.fence['fence_token'],
        'project_fence_version': runtime.fence['fence_version']}
    from workers import supabase_pipeline_worker as worker
    events = []
    monkeypatch.setattr(worker, 'log_event', lambda *args, **kwargs: events.append((args, kwargs)))
    assert await worker._verify_director_outcome(db, project_id='test-project', user_id=db.user,
        binding=binding, value=parsed, job=job) == {'done': 0, 'expected': 1}
    assert len(events) == 1
    assert events[0][1]['outcome_class'] == 'controlled_pending'
    assert events[0][1]['error_code'] == 'cloud_transaction_retry'
    assert events[0][1]['location'] == 'media_reservation'
    assert events[0][1]['database_code'] == diagnostic['database_code']
    db.rpc.assert_awaited_once_with('morpheuswire_validate_paid_recovery_claim', {
        'p_run_id': binding['run_id'], 'p_owner_user_id': db.user, 'p_job_id': job['id'],
        'p_fence_token': job['project_fence_token'], 'p_fence_version': job['project_fence_version']})


def retry():
    run_id, job_id, token, attempt_id = (str(uuid4()) for _ in range(4))
    diagnostic = {'format': 'ms.media_reservation_retry/v1', 'run_id': run_id, 'stage': 'frames',
        'target_id': 'frame-1', 'attempt_id': attempt_id, 'revision_stamp': {'board_revision': 'board-1'},
        'job_id': job_id, 'fence_token': token, 'fence_version': 3, 'request_reference': {},
        'request_digest': 'a' * 64, 'reason': 'database_transaction_retry', 'database_code': '55P03'}
    runtime = DirectorRuntime.__new__(DirectorRuntime)
    runtime.context = {'run_id': run_id}
    result = runtime.result('awaiting_reservation', stage='frames', target_id='frame-1', total=1)
    job = {'id': job_id, 'project_fence_token': token, 'project_fence_version': 3}
    binding = {'run_id': run_id, 'operation': 'frames'}
    return diagnostic, result, job, binding


@pytest.mark.asyncio
@pytest.mark.parametrize('fault', [None, 'submitted', 'submitting', 'paid', 'foreign_target',
    'foreign_revision', 'foreign_fence', 'stale_claim', 'unknown_code', 'corrupt', 'missing_claim'])
async def test_exact_cloud_retry_refuses_paid_or_stale_claims(monkeypatch, fault):
    diagnostic, value, job, binding = retry()
    attempt = {'id': diagnostic['attempt_id'], 'status': 'reserved', 'category': 'image',
        'target_id': 'frame-1', 'request_digest': diagnostic['request_digest'],
        'revision_stamp': diagnostic['revision_stamp']}
    if fault in {'submitted', 'submitting'}: attempt['status'] = fault
    if fault == 'paid': attempt['media_wallet'] = {'id': str(uuid4())}
    if fault == 'foreign_target': attempt['target_id'] = 'another-frame'
    if fault == 'foreign_revision': diagnostic['revision_stamp'] = {'board_revision': 'old'}
    if fault == 'foreign_fence': diagnostic['fence_version'] = 2
    if fault == 'unknown_code': diagnostic['database_code'] = 'XX000'
    db, reference = await harness(monkeypatch, diagnostic, {'request_digest': 'a' * 64},
        attempts=[attempt], corrupt=fault == 'corrupt')
    value['diagnostic_reference'] = reference
    if fault == 'stale_claim': db.rpc.side_effect = ValueError('current claim has been superseded')
    kwargs = {'project_id': 'test-project', 'user_id': db.user, 'binding': binding, 'value': value,
        'job': None if fault == 'missing_claim' else job}
    if fault:
        with pytest.raises((ValueError, RuntimeError)):
            await director_result.verify_director_result(db, **kwargs)
    else:
        assert await director_result.verify_director_result(db, **kwargs) == {'done': 0, 'expected': 1}
