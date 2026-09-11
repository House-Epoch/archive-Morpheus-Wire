import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.directing.executor_config import director_route
from pipeline.directing import intent_authoring as owner
from pipeline.production.coverage_output import coverage_route, truncated_coverage
from tests.test_ms_executor_config import config_fixture


def evidence():
    plan = {'format': 'ms.spend_authorization/v1'}
    request = {'phase': 'coverage', 'task': {'runtime_context': {
        'spend_authorization': plan, 'coverage_policy': 'ms.sequential_coverage/v1'}}}
    attempt = {'id': 'attempt', 'status': 'complete', 'outcome': 'delivered',
        'provider_request_id': 'response', 'tariff_snapshot': {'model': 'grok-4.6'},
        'response_manifest': {'artifact_id': 'raw'}}
    response = {'id': 'response', 'model': 'grok-4.6', 'status': 'incomplete',
        'incomplete_details': {'reason': 'max_output_tokens'}, 'max_output_tokens': 8192}
    return plan, request, attempt, response


@pytest.mark.parametrize('fault', [None, 'different_response', 'different_model', 'pending', 'completed', 'unknown_reason', 'already_large', 'recursive'])
def test_truncation_repair_requires_exact_settled_evidence(fault):
    plan, request, attempt, response = evidence()
    if fault == 'different_response': response['id'] = 'other'
    if fault == 'different_model': response['model'] = 'other'
    if fault == 'pending': attempt['status'] = 'submitted'
    if fault == 'completed': response['status'] = 'completed'
    if fault == 'unknown_reason': response['incomplete_details']['reason'] = 'unknown'
    if fault == 'already_large': response['max_output_tokens'] = 32768
    if fault == 'recursive': request['task']['runtime_context']['coverage_output_repair'] = {}
    assert truncated_coverage(plan, request, attempt, response) is (fault is None)


def test_coverage_capacity_is_priced_without_mutating_archived_route():
    old = director_route(config_fixture())
    new = coverage_route(old)
    assert old.max_output_tokens == 8192
    assert new.max_output_tokens == 32768
    assert new.tariff.maximum_charge(new.maximum_quantities()) > old.tariff.maximum_charge(old.maximum_quantities())
    assert new.context_window_tokens == old.context_window_tokens


@pytest.mark.asyncio
async def test_worker_uses_one_distinct_repair_and_retains_original_response(monkeypatch):
    plan, request, attempt, response = evidence()
    runtime = SimpleNamespace(context={'plan': plan}, identity={'project_id': 'project', 'user_id': 'owner'},
        read=AsyncMock(return_value=response), _pending=AsyncMock(return_value={'status': 'needs_input'}))
    paid_owner = SimpleNamespace(_restore=AsyncMock(return_value=(SimpleNamespace(
        assembled=SimpleNamespace(task_json=json.dumps({'OWNER_REQUEST': request}))), None)))
    next_step = AsyncMock(return_value={'status': 'complete'})
    monkeypatch.setattr(owner, 'prepare_claimed_production', next_step)
    paid = {'status': 'needs_input', 'reason': 'paid_response_validation_failed', 'attempt': attempt}
    original = deepcopy(paid)
    assert await owner._finish_owner(runtime, paid_owner, paid, 'coverage', 'authoring_coverage_sequential_v1') == {'status': 'complete'}
    assert next_step.await_args.kwargs['coverage_output_repair']['original_response_reference'] == attempt['response_manifest']
    assert paid == original
    next_step.reset_mock()
    assert await owner._finish_owner(runtime, paid_owner, paid, 'coverage', 'authoring_coverage_output_v1') == {'status': 'needs_input'}
    next_step.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('authorized', [True, False])
async def test_display_requires_matching_owned_budget_and_raw_response(authorized):
    from web.coverage_output_recovery import saved_coverage_output
    plan, request, attempt, response = evidence()
    stamp = {'coverage_revision': 'current'}
    attempt.update(category='agent', revision_stamp=stamp, artifact_id='output', input_manifest={'artifact_id': 'paid'})
    runs = SimpleNamespace(client=SimpleNamespace(select_rows=AsyncMock(return_value=[attempt])),
        budget=SimpleNamespace(snapshot=AsyncMock(return_value={'state': 'authorized' if authorized else 'closed',
            'revision_stamp': stamp, 'plan': plan})), _json=AsyncMock(side_effect=[
                {'input_reference': {'artifact_id': 'input'}}, {'task_json': json.dumps({'OWNER_REQUEST': request})}, response]))
    result = await saved_coverage_output(runs, project_id='project', user_id='owner',
        run={'run_id': 'run', 'status': 'pending_preparation', 'context': {'revision_stamp': stamp}},
        job={'job_key': 'production_prepare', 'status': 'error'},
        result={'run_id': 'run', 'stage': 'prepare', 'target_id': 'authoring_coverage_sequential_v1'},
        detail={'format': 'ms.director_pending/v1', 'target_id': 'authoring_coverage_sequential_v1', 'reason': 'needs_input',
            'provider_reason': 'paid_response_validation_failed', 'attempt_id': 'attempt', 'output_reference': {'artifact_id': 'output'}})
    assert (result is not None) is authorized
