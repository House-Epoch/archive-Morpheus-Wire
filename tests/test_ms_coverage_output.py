import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.directing.executor_config import director_route
from pipeline.directing import intent_authoring as owner
from pipeline.production.spend_envelope import build_spend_authorization
from pipeline.production.coverage_output import (
    coverage_route,
    owner_output_route,
    truncated_coverage,
    truncated_owner_output,
)
from tests.test_ms_cloud_artifacts import StorageDouble
from tests.test_ms_director_media import fixture
from tests.test_ms_executor_config import config_fixture
from tests.test_ms_story_owner import LIMITS


def evidence(phase='coverage'):
    plan = {'format': 'ms.spend_authorization/v1'}
    runtime = {'spend_authorization': plan}
    if phase == 'coverage':
        runtime['coverage_policy'] = 'ms.sequential_coverage/v1'
    request = {'phase': phase, 'task': {'runtime_context': runtime}}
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


@pytest.mark.parametrize('phase', ['clip_planning', 'clip_performance'])
@pytest.mark.parametrize('fault', [None, 'coverage_policy', 'different_plan', 'different_response',
    'different_model', 'pending', 'completed', 'unknown_reason', 'already_large', 'recursive'])
def test_clip_truncation_repair_uses_exact_evidence_without_coverage_policy(phase, fault):
    plan, request, attempt, response = evidence(phase)
    if fault == 'coverage_policy':
        request['task']['runtime_context']['coverage_policy'] = 'not-sequential'
    if fault == 'different_plan':
        request['task']['runtime_context']['spend_authorization'] = {
            'format': 'ms.spend_authorization/v1', 'budget_revision': 'other'}
    if fault == 'different_response':
        response['id'] = 'other'
    if fault == 'different_model':
        response['model'] = 'other'
    if fault == 'pending':
        attempt['status'] = 'submitted'
    if fault == 'completed':
        response['status'] = 'completed'
    if fault == 'unknown_reason':
        response['incomplete_details']['reason'] = 'unknown'
    if fault == 'already_large':
        response['max_output_tokens'] = 32768
    if fault == 'recursive':
        request['task']['runtime_context']['coverage_output_repair'] = {}
    assert truncated_owner_output(plan, request, attempt, response) is (fault in {None, 'coverage_policy'})
    assert truncated_coverage(plan, request, attempt, response) is False


def test_coverage_capacity_is_priced_without_mutating_archived_route():
    old = director_route(config_fixture())
    new = coverage_route(old)
    assert old.max_output_tokens == 8192
    assert new.max_output_tokens == 32768
    assert new.tariff.maximum_charge(new.maximum_quantities()) > old.tariff.maximum_charge(old.maximum_quantities())
    assert new.context_window_tokens == old.context_window_tokens
    assert owner_output_route(old) == new


@pytest.mark.asyncio
@pytest.mark.parametrize('phase', ['clip_planning', 'clip_performance'])
async def test_clip_owner_prepare_reserves_elevated_route_without_mutating_archived_route(monkeypatch, phase):
    authorized = fixture('context')['revision']
    current = {**authorized, 'board_revision': 'accepted_board_2'}
    plan = build_spend_authorization(budget_revision=authorized['budget_revision'],
        tariff_revision='test-prices', scene_ids=['scene_01'], authorized_micro_usd=100_000_000)
    frame = fixture('frame-intent')
    policy = {'format': 'ms.authoring_authorization/v1', 'project_id': 'test-project',
        'owner_user_id': 'user', 'revision_stamp': authorized, 'approval': 'approved',
        'scope': 'full-feature', 'frame_policy': deepcopy(owner.FRAME_POLICY),
        'clip_policy': deepcopy(owner.CLIP_POLICY), 'approved_omission_chr_ids': [],
        'permitted_treatments_by_chr': {}, 'reason': 'Authorized production.'}
    values = {'graph': {'nodes': []}, 'catalog': fixture('catalog'), 'look': fixture('look-snapshot'),
        'policy': policy, 'coverage': {'frame_intents': [frame]}, 'clip_plan': {'format': 'morpheus.clip_plan/v1'}}
    async def read(ref, role):
        return values[ref['artifact_id']]
    refs = {key: {'artifact_id': key} for key in ('source', 'graph', 'catalog', 'coverage', 'visual_bible')}
    if phase == 'clip_performance':
        refs['clip_plan'] = {'artifact_id': 'clip_plan'}
    refs.update(looks={'scene_01': {'artifact_id': 'look'}},
        authoring_authorization={'artifact_id': 'policy'}, executor_config={'artifact_id': 'executor'})
    runtime = SimpleNamespace(context={'refs': refs, 'revision_stamp': current,
        'authorized_revision_stamp': authorized, 'plan': plan, 'run_id': 'run',
        'usage_job_id': 'usage-job'}, identity={'project_id': 'test-project', 'user_id': 'user', 'run_id': 'run'},
        fence={'job_id': 'job'}, client=StorageDouble(), directors={'frames': SimpleNamespace(transport=object())},
        limits=SimpleNamespace(images=LIMITS), _attempt_exists=AsyncMock(return_value=False),
        id=lambda *args: 'assigned', attempt_id=AsyncMock(return_value='attempt'), read=read,
        put=AsyncMock(return_value={'artifact_id': 'owner-input'}),
        board=SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': current,
            'slots': [{'frame_id': frame['frame_id'], 'accepted_take_id': 'take_1',
                'acceptance': {'record': {'artifact': {'artifact_id': 'accepted_frame'}}}}]})),
        cloud=object(), config={**config_fixture(), 'videos': [],
            'capability_revision': current['capability_revision'], 'tariff_revision': 'test-prices'},
        reasoning_reservation_options=lambda *args, **kwargs: {})
    paid_owner = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value={'status': 'awaiting_same_response'}))
    monkeypatch.setattr(owner, 'PaidStoryOwner', lambda *args, **kwargs: paid_owner)
    monkeypatch.setattr(owner, 'prepare_story_owner', AsyncMock(return_value=SimpleNamespace(
        record=lambda: {'format': 'test-owner-input'})))
    monkeypatch.setattr(owner, '_finish_owner', AsyncMock(return_value={'status': 'awaiting_provider'}))
    archived = director_route(runtime.config)
    assert (await owner.prepare_claimed_production(runtime))['status'] == 'awaiting_provider'
    reserved = paid_owner.reserve.await_args.kwargs['route']
    assert archived.max_output_tokens == 8192
    assert reserved.max_output_tokens == 32768


@pytest.mark.asyncio
@pytest.mark.parametrize('phase,target,reason', [
    ('coverage', 'authoring_coverage_sequential_v1', 'paid_response_validation_failed'),
    ('coverage', 'authoring_coverage_sequential_v1', 'storyatom_invalid_shape'),
    ('clip_planning', 'authoring_clip_planning', 'storyatom_invalid_shape'),
    ('clip_performance', 'authoring_clip_performance', 'storyatom_invalid_shape'),
    ('clip_performance', 'authoring_clip_performance', 'paid_response_validation_failed'),
])
async def test_worker_uses_one_distinct_repair_and_retains_original_response(monkeypatch, phase, target, reason):
    plan, request, attempt, response = evidence(phase)
    runtime = SimpleNamespace(context={'plan': plan}, identity={'project_id': 'project', 'user_id': 'owner'},
        read=AsyncMock(return_value=response), _pending=AsyncMock(return_value={'status': 'needs_input'}))
    paid_owner = SimpleNamespace(_restore=AsyncMock(return_value=(SimpleNamespace(
        assembled=SimpleNamespace(task_json=json.dumps({'OWNER_REQUEST': request}))), None)))
    next_step = AsyncMock(return_value={'status': 'complete'})
    monkeypatch.setattr(owner, 'prepare_claimed_production', next_step)
    paid = {'status': 'needs_input', 'reason': reason, 'attempt': attempt}
    original = deepcopy(paid)
    assert await owner._finish_owner(runtime, paid_owner, paid, phase, target) == {'status': 'complete'}
    assert next_step.await_args.kwargs['coverage_output_repair']['original_response_reference'] == attempt['response_manifest']
    assert paid == original
    next_step.reset_mock()
    repair_target = f'authoring_{phase}_output_v1'
    assert await owner._finish_owner(runtime, paid_owner, paid, phase, repair_target) == {'status': 'needs_input'}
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
