from copy import deepcopy
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4
import pytest
from pipeline.production.coverage_recovery import legacy_coverage_rejection
from pipeline.directing import intent_authoring as owner
from web.production_recovery import saved_media_recovery


def evidence():
    plan = {'format': 'ms.spend_authorization/v1', 'scene_ids': ['scene_1']}
    request = {'request_id': 'owner_1', 'phase': 'coverage', 'task': {'runtime_context': {
        'spend_authorization': plan, 'assignment': {'scene_allocations': [
            {'scene_id': 'scene_1', 'minimum': 1, 'target': 1, 'maximum': 1}]}}}}
    response = {'request_id': 'owner_1', 'status': 'needs_replan', 'result': None,
                'errors': [{'code': 'FrameBudgetTooSmall', 'severity': 'blocking'},
                           {'code': 'ChronologyExceedsExactFrameCap', 'severity': 'blocking'}]}
    return plan, request, response


@pytest.mark.parametrize('fault', [None, 'legacy', 'modern_request', 'unknown_error', 'wrong_request', 'ready', 'different_allocation'])
def test_only_obsolete_allocation_failure_is_repairable(fault):
    plan, request, response = evidence()
    if fault == 'legacy': plan['format'] = 'legacy'
    if fault == 'modern_request': request['task']['runtime_context']['coverage_policy'] = 'ms.sequential_coverage/v1'
    if fault == 'unknown_error': response['errors'].append({'code': 'SOURCE_INVALID', 'severity': 'blocking'})
    if fault == 'wrong_request': response['request_id'] = 'other'
    if fault == 'ready': response['status'] = 'ready'
    if fault == 'different_allocation': request['task']['runtime_context']['assignment']['scene_allocations'][0]['target'] = 2
    assert legacy_coverage_rejection(plan, request, response) is (fault is None)


@pytest.mark.asyncio
async def test_recovery_keeps_original_paid_result_and_uses_one_distinct_repair_target(monkeypatch):
    plan, request, response = evidence()
    attempt = {'id': str(uuid4()), 'status': 'complete', 'outcome': 'delivered'}
    ref = {'artifact_id': 'original-output'}
    runtime = SimpleNamespace(context={'plan': plan}, identity={'project_id': 'project', 'user_id': 'owner'},
                              read=AsyncMock(return_value=response))
    paid_owner = SimpleNamespace(_restore=AsyncMock(return_value=(SimpleNamespace(
        assembled=SimpleNamespace(task_json=json.dumps({'OWNER_REQUEST': request}))), None)))
    next_step = AsyncMock(return_value={'status': 'complete'})
    monkeypatch.setattr(owner, 'prepare_claimed_production', next_step)
    paid = {'status': 'needs_input', 'reason': 'paid_response_validation_failed', 'attempt': attempt, 'output_reference': ref}
    original = deepcopy(paid)
    assert await owner._finish_owner(runtime, paid_owner, paid, 'coverage', 'authoring_coverage') == {'status': 'complete'}
    assert paid == original
    assert next_step.await_args.kwargs['coverage_compatibility_repair']['original_attempt_id'] == attempt['id']
    runtime._pending = AsyncMock(return_value={'status': 'needs_input'})
    next_step.reset_mock()
    assert await owner._finish_owner(runtime, paid_owner, paid, 'coverage', 'authoring_coverage_sequential_v1') == {'status': 'needs_input'}
    next_step.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('authorized', [True, False])
async def test_display_requires_settled_owned_response_and_authorized_budget(authorized):
    plan, request, response = evidence()
    run_id, attempt_id = str(uuid4()), str(uuid4())
    stamp = {'budget_revision': 'same'}
    attempt = {'id': attempt_id, 'status': 'complete', 'outcome': 'delivered', 'category': 'agent',
               'revision_stamp': stamp, 'artifact_id': 'output', 'input_manifest': {'artifact_id': 'paid'}}
    runs = SimpleNamespace(client=SimpleNamespace(select_rows=AsyncMock(return_value=[attempt])),
        budget=SimpleNamespace(snapshot=AsyncMock(return_value={'state': 'authorized' if authorized else 'closed',
            'revision_stamp': stamp, 'plan': plan})), _json=AsyncMock(side_effect=[
                {'input_reference': {'artifact_id': 'input'}}, {'task_json': json.dumps({'OWNER_REQUEST': request})}, response]))
    result = await saved_media_recovery(runs, project_id='project', user_id='owner',
        run={'run_id': run_id, 'status': 'pending_preparation', 'context': {'revision_stamp': stamp}},
        job={'job_key': 'production_prepare', 'status': 'error'},
        result={'run_id': run_id, 'stage': 'prepare', 'target_id': 'authoring_coverage'},
        detail={'format': 'ms.director_pending/v1', 'target_id': 'authoring_coverage', 'reason': 'needs_input',
                'provider_reason': 'paid_response_validation_failed', 'attempt_id': attempt_id,
                'output_reference': {'artifact_id': 'output'}})
    assert result['resolution']['action'] == ('resume_authorized_coverage_repair' if authorized else 'operator_attention')
