"""Worker sequencing and actual owner review boundaries; no provider spend."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing import runtime as runtime_module
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.runtime import DirectorRuntime


def test_director_operation_cost_merges_already_settled_media_without_second_debit():
    summary = runtime_module._director_operation_cost(
        {'settled': True, 'reason': 'charged', 'charged_credits': 7,
         'actual_base_cost_usd': 0.42, 'usage_job_id': 'usage-1',
         'cost_route': {'basis': 'provider_reported'}},
        {'reason': 'already_settled', 'settled_credits': 11,
         'actual_cost_usd': 0.25, 'cost_basis': 'provider_invoice'},
        media_attempt_id='media-1')
    assert summary['credit_fee'] == 18
    assert summary['provider_actual_cost_usd'] == pytest.approx(0.67)
    assert {row['component'] for row in summary['settlements']} == {'director_tokens', 'media'}
    assert summary['settlements'][1]['already_settled'] is True


@pytest.mark.asyncio
async def test_postpaid_boundary_stops_before_paid_call_when_balance_is_exhausted(monkeypatch):
    runtime = DirectorRuntime.__new__(DirectorRuntime)
    runtime.identity = {'user_id': 'user-1'}
    monkeypatch.setenv('MORPHEUSWIRE_DIRECTOR_POSTPAID', '1')
    monkeypatch.setattr('core.economy.economy_enabled', lambda: True)
    monkeypatch.setattr('persistence.get_economy_persistence', lambda: SimpleNamespace(
        get_wallet=AsyncMock(return_value={'balance_credits': 0})))
    with pytest.raises(DirectorInputError, match='exhausted'):
        await runtime._ensure_postpaid_affordability()


@pytest.mark.asyncio
async def test_postpaid_boundary_allows_one_paid_operation_overshoot_and_stops_when_exhausted(monkeypatch):
    runtime = DirectorRuntime.__new__(DirectorRuntime)
    runtime.identity = {'user_id': 'user-1'}
    monkeypatch.setenv('MORPHEUSWIRE_DIRECTOR_POSTPAID', '1')
    monkeypatch.setattr('core.economy.economy_enabled', lambda: True)
    wallet = {'balance_credits': 1}
    monkeypatch.setattr('persistence.get_economy_persistence', lambda: SimpleNamespace(
        get_wallet=AsyncMock(side_effect=lambda _user: wallet)))
    await runtime._ensure_postpaid_affordability()
    wallet['balance_credits'] = 0
    with pytest.raises(DirectorInputError, match='exhausted'):
        await runtime._ensure_postpaid_affordability()


@pytest.mark.asyncio
async def test_postpaid_settlement_failure_propagates_after_completion(monkeypatch):
    runtime = DirectorRuntime.__new__(DirectorRuntime)
    runtime.identity = {'user_id': 'user-1', 'project_id': 'project-1'}
    runtime.context = {'operation': 'frames', 'usage_job_id': 'usage-1', 'run_id': 'run-1'}
    monkeypatch.setenv('MORPHEUSWIRE_DIRECTOR_POSTPAID', '1')
    async def fail(*_args, **_kwargs):
        raise RuntimeError('insufficient_credits')
    monkeypatch.setattr('core.economy_settlement.settle_postpaid_usage_job', fail)
    with pytest.raises(RuntimeError, match='insufficient_credits'):
        await runtime._settle_postpaid_operation()


@pytest.mark.asyncio
async def test_postpaid_settlement_appends_idempotent_progressive_cost_event(monkeypatch):
    runtime = DirectorRuntime.__new__(DirectorRuntime)
    runtime.identity = {'user_id': 'user-1', 'project_id': 'project-1', 'run_id': 'run-1'}
    runtime.context = {'operation': 'frames', 'usage_job_id': 'usage-1', 'run_id': 'run-1'}
    runtime.client = SimpleNamespace(rpc=AsyncMock(return_value={'event_id': 'event-1'}))
    monkeypatch.setenv('MORPHEUSWIRE_DIRECTOR_POSTPAID', '1')
    monkeypatch.setattr('core.economy_settlement.settle_postpaid_usage_job', AsyncMock(return_value={
        'reason': 'charged', 'charged_credits': 7, 'total_credits': 7,
        'actual_base_cost_usd': 0.42, 'cost_route': {'basis': 'provider_reported'}}))
    await runtime._settle_postpaid_operation(
        media_settlement={'reason': 'settled', 'settled_credits': 11, 'actual_cost_usd': 0.25,
                          'cost_basis': 'provider_invoice'},
        media_attempt_id='media-1', operation_attempt_id='attempt-1', target_id='frame-1')
    args = runtime.client.rpc.await_args.args
    assert args[0] == 'morpheuswire_append_progressive_run_event'
    assert args[1]['p_event_id'] == 'director_cost_settled:usage-1:attempt-1'
    assert args[1]['p_metadata']['settlement']['creditFee'] == 18
    assert args[1]['p_metadata']['settlement']['providerActualCostUsd'] == pytest.approx(0.67)


def test_clip_continuity_attaches_the_exact_preceding_still_without_anchor_authority():
    generated = {key: {'generated_media_id': 'media-'+key,
                       'generated_media': {'id': 'media-'+key, 'artifact': {'artifact_id': 'image-'+key}}}
                for key in ('first', 'second', 'third')}
    intent = {'opening_frame_id': 'second', 'base_design': {'references': [
        {'role': 'previous_frame', 'artifact_id': 'image-first'}]}}
    selections = runtime_module._clip_predecessor_inputs(intent, generated, ['second'])
    assert len(selections) == 1
    assert selections[0].reference == generated['first']['generated_media']['artifact']
    assert selections[0].source_ids == ('first',)
    assert selections[0].allowed_reference_roles == ('previous_frame',)
    intent['base_design']['references'][0]['artifact_id'] = 'image-third'
    with pytest.raises(DirectorInputError, match='exact preceding'):
        runtime_module._clip_predecessor_inputs(intent, generated, ['second'])
    intent['opening_frame_id'] = 'first'
    with pytest.raises(DirectorInputError, match='exact preceding'):
        runtime_module._clip_predecessor_inputs(intent, generated, ['first'])


def test_clip_anchors_do_not_fan_out_every_required_or_eligible_frame():
    generated = {name: {'generated_media_id': 'media-'+name,
                        'generated_media': {'id': 'media-'+name, 'artifact': {'artifact_id': 'image-'+name}}}
                for name in ('opening', 'action', 'eligible-only')}
    intent = {'required_frame_ids': ['opening', 'action'], 'eligible_frame_ids': ['eligible-only'],
        'opening_frame_id': 'opening', 'base_design': {'references': [
            {'role': 'opening_anchor', 'artifact_id': 'image-opening'},
            {'role': 'action_beat', 'artifact_id': 'image-action'}]}}
    selections = runtime_module._clip_anchor_selections(intent, generated)
    assert [row.reference['artifact_id'] for row in selections] == ['image-opening', 'image-action']
    assert selections[0].allowed_reference_roles == ('opening_anchor',)
    assert selections[1].allowed_reference_roles == ('action_beat',)
    del generated['eligible-only']
    with pytest.raises(DirectorInputError, match='generated authored frame: eligible-only'):
        runtime_module._clip_anchor_selections(intent, generated)


def setup_runtime():
    runtime = DirectorRuntime.__new__(DirectorRuntime)
    runtime.identity = {'project_id': 'project-test', 'user_id': str(uuid4()), 'run_id': str(uuid4())}
    runtime.context = {**runtime.identity, 'plan': {'repair_hold_micro_usd': 100_000}}
    runtime.fence = {'job_id': str(uuid4()), 'fence_token': str(uuid4()), 'fence_version': 3}
    runtime.repair = None
    # These sequencing fixtures isolate paid services. The allocation RPC and
    # its real lane call sites have separate affordability/SQL regressions.
    stamp = {'board_revision': 'board-1'}
    runtime.runs = SimpleNamespace()
    runtime.board = SimpleNamespace(commit_generated=AsyncMock())
    runtime.clips = SimpleNamespace(commit_generated=AsyncMock())
    runtime.read = AsyncMock()
    state = {'revision_stamp': stamp, 'slots': [{'frame_id': 'frame-1', 'generated_media_id': None},
                                               {'frame_id': 'frame-2', 'generated_media_id': None}]}
    return runtime, None, None, state


@pytest.mark.asyncio
async def test_direct_video_runtime_reaches_moment_preparation_before_any_paid_call():
    runtime, _, _, _ = setup_runtime()
    runtime.context.update(refs={'clip_lane': {'artifact_id': 'clip-lane'}},
        revision_stamp={'board_revision': 'board-1'})
    runtime.board.director_moment_snapshot = AsyncMock(return_value={
        'revision_stamp': {'board_revision': 'board-1'}, 'finished': None, 'moments': []})
    runtime.clips.snapshot = AsyncMock(return_value={'lane': {'intent_reference': {'artifact_id': 'clip-lane'}},
        'revision_stamp': {'board_revision': 'board-1'}, 'slots': [
            {'clip_id': 'clip-1', 'generated_media_id': None}]})
    runtime.read = AsyncMock(return_value={'clip_intents': [{'clip_id': 'clip-1'}]})
    runtime.attempt_id = AsyncMock(return_value='unreserved-director-id')
    runtime._attempt_exists = AsyncMock(return_value=False)
    runtime._prepare_target = AsyncMock()
    runtime.put = AsyncMock(side_effect=AssertionError('video provider work must not run'))

    with pytest.raises(DirectorInputError, match='finished Frame Director sequence'):
        await runtime.execute_lane('clips')

    runtime.board.director_moment_snapshot.assert_awaited_once()
    runtime.clips.snapshot.assert_not_awaited()
    runtime._prepare_target.assert_not_awaited()
    runtime.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_runtime_still_capabilities_validate_against_installed_story_atom():
    from pipeline.storyatom.contracts import contract_call

    runtime, _, _, _ = setup_runtime()
    runtime.config = {'capability_revision': 'capability-test', 'tariff_revision': 'tariff-test',
        'recorded_at': '2026-09-05T00:00:00Z'}
    options = runtime._image_options()
    assert {row['capability']['operation'] for row in options} == {'generate', 'edit', 'reuse'}
    for option in options:
        await contract_call({'operation': 'validate', 'type': 'ProviderCapability', 'value': option['capability']})


@pytest.mark.asyncio
async def test_renderer_prompt_overflow_diagnostic_retains_exact_rewrite_limit(monkeypatch, tmp_path):
    import json

    from pipeline.directing.video_routes import VideoProfileError
    from pipeline.production.runs import ProductionRuns
    from tests.test_ms_cloud_artifacts import StorageDouble

    db = StorageDouble()
    identity = {'project_id': 'test-project', 'user_id': db.user, 'run_id': str(uuid4())}
    recovery = {'format': 'ms.paid_recovery/v1', 'results': []}
    context = {**identity, 'revision_stamp': {'board_revision': 'board-1'}}
    monkeypatch.setattr(runtime_module, '_recover_before_authoring',
                        AsyncMock(return_value=(recovery, {'operation': 'clips'}, identity)))
    monkeypatch.setattr(runtime_module, 'load_claimed_run', AsyncMock(return_value=context))
    diagnostic = 'Prompt has 5120 Unicode characters; profile permits 4096. Authorized rewrite required; no content was dropped.'
    monkeypatch.setattr(runtime_module, '_execute_claimed', AsyncMock(side_effect=VideoProfileError(diagnostic)))
    result = await runtime_module.run_claimed(db, project_dir=tmp_path / 'test-project')
    assert result['status'] == 'needs_input'
    _, raw = await ProductionRuns(db).cloud.read(
        project_id='test-project', user_id=db.user, artifact_id=result['diagnostic_reference']['artifact_id'])
    assert json.loads(raw)['message'] == diagnostic


@pytest.mark.asyncio
@pytest.mark.parametrize('status', [400, 'DO_NOT_LOG_THIS_CREDENTIAL_VALUE'])
async def test_http_failure_preserves_safe_location_without_response_or_locals(monkeypatch, tmp_path, status):
    import json
    from pathlib import Path

    from persistence.client import SupabaseRequestError
    from pipeline.production.runs import ProductionRuns
    from tests.test_ms_cloud_artifacts import StorageDouble

    db = StorageDouble()
    identity = {'project_id': 'test-project', 'user_id': db.user, 'run_id': str(uuid4())}
    context = {**identity, 'revision_stamp': {'board_revision': 'board-1'}}
    monkeypatch.setattr(runtime_module, '_recover_before_authoring', AsyncMock(return_value=(
        {'format': 'ms.paid_recovery/v1', 'results': []}, {'operation': 'prepare'}, identity)))
    monkeypatch.setattr(runtime_module, 'load_claimed_run', AsyncMock(return_value=context))

    async def fail(*args, **kwargs):
        secret = 'DO_NOT_LOG_THIS_CREDENTIAL_VALUE'
        raise SupabaseRequestError('HTTP body and Authorization: Bearer ' + secret, status_code=status)

    monkeypatch.setattr(runtime_module, '_execute_claimed', fail)
    result = await runtime_module.run_claimed(db, project_dir=tmp_path / 'test-project')
    _, raw = await ProductionRuns(db).cloud.read(project_id='test-project', user_id=db.user,
        artifact_id=result['diagnostic_reference']['artifact_id'])
    assert b'DO_NOT_LOG_THIS_CREDENTIAL_VALUE' not in raw and b'Authorization' not in raw
    diagnostic = json.loads(raw)
    assert diagnostic['error_type'] == 'SupabaseRequestError'
    assert 'Morpheus operator must resolve the cloud-state error' in diagnostic['message']
    details = diagnostic['failure_details']
    assert details['http_status'] == (400 if status == 400 else None)
    assert any(site['function'] == 'fail' for site in details['call_sites'])
    assert all(set(site) == {'path', 'function', 'line'} and not Path(site['path']).is_absolute()
        for site in details['call_sites'])


@pytest.mark.asyncio
@pytest.mark.parametrize('exact_condition', [True, False])
async def test_run_repair_allowance_has_safe_actionable_durable_diagnostic(monkeypatch, tmp_path, exact_condition):
    import json

    import httpx

    from persistence.client import SupabaseRequestError
    from pipeline.production.runs import ProductionRuns
    from tests.test_ms_cloud_artifacts import StorageDouble

    db = StorageDouble()
    identity = {'project_id': 'test-project', 'user_id': db.user, 'run_id': str(uuid4())}
    context = {**identity, 'revision_stamp': {'board_revision': 'board-1'}}
    monkeypatch.setattr(runtime_module, '_recover_before_authoring', AsyncMock(return_value=(
        {'format': 'ms.paid_recovery/v1', 'results': []}, {'operation': 'prepare'}, identity)))
    monkeypatch.setattr(runtime_module, 'load_claimed_run', AsyncMock(return_value=context))
    secret = 'DO_NOT_LOG_THIS_CREDENTIAL_VALUE'
    message = 'production_run_purpose_limit' if exact_condition else 'production_run_purpose_limit_unrelated'

    async def fail(*args, **kwargs):
        response = httpx.Response(400, request=httpx.Request('POST', 'https://test.invalid/rpc/reserve'),
                                  json={'code': 'P0001', 'message': message, 'details': secret})
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as cause:
            raise SupabaseRequestError(secret, status_code=400) from cause

    monkeypatch.setattr(runtime_module, '_execute_claimed', fail)
    result = await runtime_module.run_claimed(db, project_dir=tmp_path / 'test-project')
    assert result['status'] == 'needs_input'
    _, raw = await ProductionRuns(db).cloud.read(project_id='test-project', user_id=db.user,
                                               artifact_id=result['diagnostic_reference']['artifact_id'])
    assert secret.encode() not in raw
    diagnostic = json.loads(raw)
    assert diagnostic['error_type'] == 'SupabaseRequestError'
    assert diagnostic['failure_details']['http_status'] == 400
    if exact_condition:
        assert 'approved response-repair or creative-replan call allowance' in diagnostic['message']
        assert 'No new request was submitted' in diagnostic['message']
    else:
        assert 'operator must resolve the cloud-state error' in diagnostic['message']


@pytest.mark.asyncio
async def test_explicit_stop_before_submission_has_one_durable_replacement_identity():
    runtime, _, _, state = setup_runtime()
    base = runtime.id('frame-1', 'director', state['revision_stamp'])
    rows = {}

    async def select(table, *, filters):
        assert table == 'morpheuswire_production_attempts'
        assert filters['run_id'] == 'eq.' + runtime.context['run_id']
        row = rows.get(filters['id'][3:])
        return [row] if row else []

    runtime.client = SimpleNamespace(select_rows=select)
    assert await runtime.attempt_id('frame-1', 'director', state['revision_stamp']) == base
    stopped = {'status': 'canceled', 'cancel_requested': True, 'provider_request_id': None,
               'receipt': None, 'response_manifest': None, 'job_id': None,
               'stopped_before_submission': {'format': 'ms.owner_stop_before_submission/v1',
                   'reason': 'owner_stop', 'job_id': str(uuid4()), 'fence_token': str(uuid4()),
                   'fence_version': 1, 'stopped_at': '2026-09-05T19:00:00Z'}}
    rows[base] = deepcopy(stopped)
    next_id = await runtime.attempt_id('frame-1', 'director', state['revision_stamp'])
    assert next_id != base
    assert await runtime.attempt_id('frame-1', 'director', state['revision_stamp']) == next_id
    rows[next_id] = {'status': 'complete', 'provider_request_id': 'paid-original'}
    assert await runtime.attempt_id('frame-1', 'director', state['revision_stamp']) == next_id
    rows[next_id] = deepcopy(stopped)
    third = await runtime.attempt_id('frame-1', 'director', state['revision_stamp'])
    assert third not in {base, next_id}
    assert len(rows) == 2  # Selection never mutates cloud history or submits.
    rows[base]['provider_request_id'] = 'possibly-paid'
    with pytest.raises(DirectorInputError, match='submission never began'):
        await runtime.attempt_id('frame-1', 'director', state['revision_stamp'])


@pytest.mark.asyncio
@pytest.mark.parametrize('status', ['reserved', 'submitting', 'reconcile_required', 'submitted', 'complete', 'canceled'])
async def test_ordinary_or_uncertain_attempt_never_acquires_an_implicit_retry(status):
    runtime, _, _, state = setup_runtime()
    base = runtime.id('frame-1', 'director', state['revision_stamp'])
    runtime.client = SimpleNamespace(select_rows=AsyncMock(return_value=[{'status': status}]))
    assert await runtime.attempt_id('frame-1', 'director', state['revision_stamp']) == base


@pytest.mark.asyncio
@pytest.mark.skip(reason='Legacy slot-based Video Director runtime is retired; selected-moment coverage is exercised separately.')
async def test_impossible_locked_video_prompt_stops_before_any_paid_reservation(monkeypatch):
    from pipeline.directing.video_routes import VideoProfileError

    runtime, _, _, _ = setup_runtime()
    state = {'lane': {'intent_reference': {}}, 'revision_stamp': {'board_revision': 'board-1'},
             'slots': [{'clip_id': 'clip-1', 'generated_media_id': None}]}
    runtime.context['refs'] = {'clip_lane': {}}
    runtime.clips = SimpleNamespace(snapshot=AsyncMock(return_value=state))
    runtime.read = AsyncMock(return_value={'clip_intents': [{'clip_id': 'clip-1'}]})
    runtime._prepare_target = AsyncMock(return_value=object())
    runtime.put = AsyncMock(side_effect=AssertionError('No paid director input should be dispatched'))
    runtime.attempt_id = AsyncMock(return_value='unreserved-director-id')
    runtime._attempt_exists = AsyncMock(return_value=False)
    def impossible(prepared):
        raise VideoProfileError('Required immutable renderer content exceeds every eligible profile')
    monkeypatch.setattr(runtime_module, 'preflight_video_renderer', impossible)
    with pytest.raises(VideoProfileError, match='immutable renderer content'):
        await runtime.execute_lane('clips')
    runtime.put.assert_not_awaited()
    runtime._attempt_exists.assert_awaited_once_with('unreserved-director-id')


@pytest.mark.asyncio
@pytest.mark.skip(reason='Legacy slot-based Video Director runtime is retired; selected-moment coverage is exercised separately.')
async def test_impossible_video_profile_stops_before_paid_dispatch(monkeypatch):
    from pipeline.directing.video_routes import VideoProfileError
    runtime, _, _, _ = setup_runtime()
    state = {'lane': {}, 'revision_stamp': {'board_revision': 'board-1'},
        'slots': [{'clip_id': 'clip-1', 'generated_media_id': None}]}
    state['lane'] = {'intent_reference': {}}
    runtime.context.update(refs={'clip_lane': {}})
    runtime.clips = SimpleNamespace(snapshot=AsyncMock(return_value=state))
    runtime.read = AsyncMock(return_value={'clip_intents': [{'clip_id': 'clip-1'}]})
    runtime._prepare_target = AsyncMock(return_value=object())
    runtime.put = AsyncMock(side_effect=AssertionError('No renderer input after impossible capacity'))
    runtime.attempt_id = AsyncMock(return_value='unreserved-director-id')
    runtime._attempt_exists = AsyncMock(return_value=False)
    def impossible(_): raise VideoProfileError('Immutable renderer floor exceeds capacity')
    monkeypatch.setattr(runtime_module, 'preflight_video_renderer', impossible)
    with pytest.raises(VideoProfileError, match='Immutable renderer floor'):
        await DirectorRuntime.execute_lane(runtime, 'clips')
    runtime.put.assert_not_awaited()


def test_generated_media_record_has_provenance_without_acceptance_fields():
    candidate = {
        'input_reference': {'artifact_id': 'input'},
        'direction_reference': {'artifact_id': 'direction'},
        'artifact_reference': {'artifact_id': 'frame'},
    }
    record = runtime_module._mechanical_generated_record(
        candidate, target_id='frame-1', intent_sha256='a' * 64,
        provider_receipt={'director_attempt_id': 'director-1', 'media_attempt_id': 'render-1'})
    assert record['format'] == 'morpheus.generated_media/v1'
    assert record['artifact']['artifact_id'] == 'frame'
    assert record['provider_receipt']['media_attempt_id'] == 'render-1'
    assert not {'acceptance_id', 'review_mode', 'review_reason', 'decision'} & set(record)
    assert 'observation' not in record


@pytest.mark.asyncio
@pytest.mark.parametrize('paid,classification', [
    ({'status': 'needs_input', 'reason': 'paid_response_validation_failed'}, 'contract_repair'),
    ({'status': 'awaiting_same_response', 'transport_failure_type': 'ReadTimeout'}, 'provider_execution_repair'),
    ({'status': 'provider_failed'}, 'provider_execution_repair'),
    ({'status': 'needs_input', 'reason': 'provider_response_unavailable'}, 'provider_execution_repair'),
    ({'status': 'operator_reconciliation', 'reason': 'provider_recovery_window_exhausted'}, 'provider_execution_repair'),
    ({'status': 'needs_input', 'reason': 'capability_block'}, 'capability_block'),
    ({'status': 'awaiting_same_response'}, None),
])
async def test_pending_taxonomy_reports_cause_without_authorizing_retry(paid, classification):
    runtime, _, _, _ = setup_runtime()
    runtime.put = AsyncMock(return_value={'artifact_id': 'diagnostic'})
    result = await runtime._pending(paid, 'frames', 'frame-1', 0, 2)
    assert result.get('repair_classification') == classification
    assert runtime.put.await_args.args[0].get('repair_classification') == classification
    assert runtime.repair is None
    runtime.board.commit_generated.assert_not_awaited()
