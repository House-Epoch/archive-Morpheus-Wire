"""Worker sequencing and actual owner review boundaries; no provider spend."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing import runtime as runtime_module
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.runtime import DirectorRuntime


def test_clip_continuity_attaches_the_exact_preceding_still_without_anchor_authority():
    accepted = {key: {'acceptance': {'record': {'artifact': {'artifact_id': 'image-'+key}}}}
                for key in ('first', 'second', 'third')}
    intent = {'opening_frame_id': 'second', 'base_design': {'references': [
        {'role': 'previous_frame', 'artifact_id': 'image-first'}]}}
    selections = runtime_module._clip_predecessor_inputs(intent, accepted, ['second'])
    assert len(selections) == 1
    assert selections[0].reference == accepted['first']['acceptance']['record']['artifact']
    assert selections[0].source_ids == ('first',)
    assert selections[0].allowed_reference_roles == ('previous_frame',)
    intent['base_design']['references'][0]['artifact_id'] = 'image-third'
    with pytest.raises(DirectorInputError, match='exact preceding'):
        runtime_module._clip_predecessor_inputs(intent, accepted, ['second'])
    intent['opening_frame_id'] = 'first'
    with pytest.raises(DirectorInputError, match='exact preceding'):
        runtime_module._clip_predecessor_inputs(intent, accepted, ['first'])


def test_clip_anchors_do_not_fan_out_every_required_or_eligible_frame():
    accepted = {name: {'acceptance': {'record': {'artifact': {'artifact_id': 'image-'+name}}}}
                for name in ('opening', 'action', 'eligible-only')}
    intent = {'required_frame_ids': ['opening', 'action'], 'eligible_frame_ids': ['eligible-only'],
        'opening_frame_id': 'opening', 'base_design': {'references': [
            {'role': 'opening_anchor', 'artifact_id': 'image-opening'},
            {'role': 'action_beat', 'artifact_id': 'image-action'}]}}
    selections = runtime_module._clip_anchor_selections(intent, accepted)
    assert [row.reference['artifact_id'] for row in selections] == ['image-opening', 'image-action']
    assert selections[0].allowed_reference_roles == ('opening_anchor',)
    assert selections[1].allowed_reference_roles == ('action_beat',)
    del accepted['eligible-only']
    with pytest.raises(DirectorInputError, match='accepted authored frame: eligible-only'):
        runtime_module._clip_anchor_selections(intent, accepted)


def setup_runtime(decision='pending'):
    runtime = DirectorRuntime.__new__(DirectorRuntime)
    runtime.identity = {'project_id': 'project-test', 'user_id': str(uuid4()), 'run_id': str(uuid4())}
    runtime.context = {**runtime.identity, 'plan': {'repair_hold_micro_usd': 100_000}}
    runtime.fence = {'job_id': str(uuid4()), 'fence_token': str(uuid4()), 'fence_version': 3}
    runtime.repair = None
    # These sequencing fixtures isolate paid services. The allocation RPC and
    # its real lane call sites have separate affordability/SQL regressions.
    runtime._ensure_observer_affordability = AsyncMock()
    stamp = {'board_revision': 'board-1'}
    candidate = {'format': 'ms.director_review/v1', 'stage': 'frames', 'target_id': 'frame-1',
        'revision_stamp': stamp, 'acceptance': {'frame_id': 'frame-1', 'acceptance_id': str(uuid4())}}
    row = {'id': str(uuid4()), 'stage': 'frames', 'target_id': 'frame-1', 'revision_stamp': stamp,
        'decision': decision, 'candidate_reference': {'artifact_id': 'candidate'},
        'reviewer_user_id': runtime.identity['user_id'] if decision != 'pending' else None,
        'reason': 'Wrong key location.' if decision == 'rejected' else 'Reviewed the actual take.'}
    class Runs:
        reviews = AsyncMock(return_value=[row])
    class Board:
        commit = AsyncMock()
    runtime.runs, runtime.board, runtime.clips = Runs(), Board(), Board()
    runtime.read = AsyncMock(return_value=candidate)
    state = {'revision_stamp': stamp, 'slots': [{'frame_id': 'frame-1', 'accepted_take_id': None},
                                               {'frame_id': 'frame-2', 'accepted_take_id': None}]}
    return runtime, row, candidate, state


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
async def test_pending_review_never_advances_or_manufactures_human_approval():
    runtime, row, _, state = setup_runtime()
    assert await runtime._review('frames', state) is None
    runtime.board.commit.assert_awaited_once()
    kwargs = runtime.board.commit.await_args.kwargs
    assert kwargs['review_mode'] == 'automatic'
    assert kwargs.get('reviewer_user_id') is None
    assert row['decision'] == 'pending'


@pytest.mark.asyncio
async def test_saved_pending_frame_automatic_review_commits_without_machine_review():
    runtime, row, _, state = setup_runtime()
    runtime.context['review_policy'] = 'automatic_clear'
    runtime.machine_reviews = SimpleNamespace(frame=AsyncMock())

    assert await runtime._review('frames', state) is None
    runtime.machine_reviews.frame.assert_not_awaited()
    runtime.board.commit.assert_awaited_once_with(
        **runtime.identity, **runtime.fence, **runtime.read.return_value['acceptance'],
        review_mode='automatic',
        review_reason='Paid frame take committed sequentially under the authorized automatic production policy.')
    assert row['decision'] == 'pending'


@pytest.mark.asyncio
async def test_only_exact_authenticated_review_commits_under_current_worker_fence():
    runtime, row, candidate, state = setup_runtime('approved')
    assert await runtime._review('frames', state) is None
    kwargs = runtime.board.commit.await_args.kwargs
    assert kwargs['review_mode'] == 'human' and kwargs['user_id'] == runtime.identity['user_id']
    assert kwargs['fence_token'] == runtime.fence['fence_token']
    candidate['acceptance']['review_mode'] = 'human'
    with pytest.raises(DirectorInputError, match='cannot set identity'):
        await runtime._review('frames', state)
    candidate['acceptance'].pop('review_mode')
    row['reviewer_user_id'] = str(uuid4())
    with pytest.raises(DirectorInputError, match='actual authenticated owner'):
        await runtime._review('frames', state)


@pytest.mark.asyncio
async def test_rejected_take_uses_distinct_stable_repair_identity_and_cannot_advance():
    runtime, row, _, state = setup_runtime('rejected')
    original = runtime.id('frame-1', 'render', state['revision_stamp'])
    assert await runtime._review('frames', state) is None
    repaired = runtime.id('frame-1', 'render', state['revision_stamp'])
    assert original != repaired
    assert await runtime._review('frames', state) is None
    assert runtime.id('frame-1', 'render', state['revision_stamp']) == repaired
    runtime.board.commit.assert_not_awaited()
    # Later pending review supersedes a rejected predecessor only for the same
    # exact target/revision, while both paid artifacts remain durable.
    later = {**deepcopy(row), 'id': str(uuid4()), 'decision': 'pending'}
    runtime.runs.reviews.return_value.append(later)
    assert await runtime._review('frames', state) is None
    runtime.board.commit.assert_awaited()
    runtime.context['plan'] = {k: v for k, v in runtime.context['plan'].items() if k != 'format'}
    runtime.context['plan']['repair_hold_micro_usd'] = 0
    runtime.runs.reviews.return_value = [row]
    runtime.board.commit.reset_mock()
    assert (await runtime._review('frames', state))['status'] == 'needs_input'
    runtime.board.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_current_spend_auth_human_rejected_frame_does_not_require_repair_hold():
    runtime, row, _, state = setup_runtime('rejected')
    runtime.context['plan'] = {'format': 'ms.spend_authorization/v1', 'max_attempts': 4}
    runtime.context['plan'].pop('repair_hold_micro_usd', None)
    assert await runtime._review('frames', state) is None
    assert runtime.repair['purpose'] == 'semantic_replan'


@pytest.mark.asyncio
@pytest.mark.parametrize('stage,slot_key', [('frames', 'frame_id'), ('clips', 'clip_id')])
@pytest.mark.parametrize('director_v2', [False, True])
async def test_current_spend_auth_machine_take_repair_ignores_missing_repair_hold(monkeypatch, stage, slot_key, director_v2):
    runtime, row, candidate, state = setup_runtime()
    row['stage'] = stage
    candidate['stage'] = stage
    state['slots'] = [{slot_key: 'frame-1', 'accepted_take_id': None}]
    if director_v2:
        from pipeline.directing.contract_version import DIRECTOR_V2
        runtime.context['director_contract_version'] = DIRECTOR_V2
    runtime.context['review_policy'] = 'automatic_clear'
    runtime.context['plan'] = {'format': 'ms.spend_authorization/v1', 'max_attempts': 4}
    runtime.put = AsyncMock(return_value={'artifact_id': 'blocked-diagnostic'})
    verdict_id = str(uuid4())
    runtime.machine_reviews = type('Reviews', (), {
        'frame': AsyncMock(return_value={
            'id': verdict_id, 'verdict': {'decision': 'repair', 'reason': 'Exact saved machine evidence'},
            'verdict_reference': {'artifact_id': 'machine-verdict'}}),
        'clip': AsyncMock(return_value={
            'id': verdict_id, 'verdict': {'decision': 'repair', 'reason': 'Exact saved machine evidence'},
            'verdict_reference': {'artifact_id': 'machine-verdict'}}),
    })()
    if stage == 'clips':
        candidate['acceptance'] = {'observation_evidence_reference': {'artifact_id': 'obs'}}
        runtime.read = AsyncMock(side_effect=[candidate, {'av_observation': True}])
        async def recover(_runtime, review_row, cand):
            return review_row, cand
        monkeypatch.setattr('pipeline.directing.clip_candidate_lineage.recover', recover)
    assert await runtime._review(stage, state) is None
    if stage == 'frames':
        runtime.machine_reviews.frame.assert_not_awaited()
        assert runtime.repair is None
        runtime.board.commit.assert_awaited_once_with(
            **runtime.identity, **runtime.fence, **candidate['acceptance'],
            review_mode='automatic',
            review_reason='Paid frame take committed sequentially under the authorized automatic production policy.')
        return
    assert runtime.repair['purpose'] == ('semantic_replan' if director_v2 else 'contract_repair')
    assert runtime.repair['repair_classification'] == 'semantic_replan'
    runtime.board.commit.assert_not_awaited()
    runtime.clips.commit.assert_not_awaited()
    assert 'repair_hold_micro_usd' not in runtime.context['plan']



@pytest.mark.asyncio
@pytest.mark.parametrize('prepared_status', ['complete', 'awaiting_provider'])
async def test_video_approval_authors_missing_clip_lane_before_rendering(monkeypatch, tmp_path, prepared_status):
    from tests.test_ms_video_media import LIMITS
    context = {'operation': 'clips', 'project_id': 'project-test', 'user_id': str(uuid4()),
               'usage_job_id': str(uuid4()), 'refs': {'executor_config': {}}, 'revision_stamp': {}, 'plan': {}}
    events = []
    fake_runtime = SimpleNamespace(context=context)
    async def prepare(runtime):
        assert runtime is fake_runtime
        events.append('author-clips')
        if prepared_status == 'complete':
            context['refs']['clip_lane'] = {'artifact_id': 'durable-authored-lane'}
        return {'format': 'ms.director_runtime_result/v1', 'status': prepared_status, 'stage': 'prepare'}
    async def render(stage):
        assert stage == 'clips' and context['refs']['clip_lane']['artifact_id'] == 'durable-authored-lane'
        events.append('render-clips')
        return {'status': 'complete', 'stage': 'clips'}
    fake_runtime.execute_lane = render
    class Transport:
        def __init__(self, **kwargs):
            pass
        async def aclose(self):
            pass
    monkeypatch.setattr(runtime_module, 'load_executor_config', AsyncMock(return_value={}))
    monkeypatch.setattr(runtime_module, 'media_limits', lambda _: LIMITS)
    monkeypatch.setattr(runtime_module, 'DirectorRuntime', lambda *args, **kwargs: fake_runtime)
    monkeypatch.setattr(runtime_module, 'XaiResponsesTransport', Transport)
    monkeypatch.setattr('pipeline.directing.image_transport.ReplicateImageTransport', Transport)
    monkeypatch.setattr('pipeline.directing.video_transport.VideoTransportSuite', Transport)
    monkeypatch.setattr('pipeline.directing.av_transport.ReplicateAVTransport', Transport)
    monkeypatch.setattr('pipeline.production.autonomous_av.ProductionAVObservation', lambda *args, **kwargs: None)
    monkeypatch.setattr('pipeline.production.media_execution.PaidMediaExecution', lambda *args, **kwargs: None)
    monkeypatch.setattr('pipeline.directing.intent_authoring.prepare_claimed_production', prepare)
    result = await runtime_module._execute_claimed(None, context=context, project_dir=tmp_path)
    assert result['stage'] == 'clips' and result['status'] == prepared_status
    assert events == (['author-clips', 'render-clips'] if prepared_status == 'complete' else ['author-clips'])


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
async def test_impossible_locked_video_prompt_stops_before_any_paid_reservation(monkeypatch):
    from pipeline.directing.video_routes import VideoProfileError

    runtime, _, _, _ = setup_runtime()
    state = {'lane': {'intent_reference': {}}, 'revision_stamp': {'board_revision': 'board-1'},
             'slots': [{'clip_id': 'clip-1', 'accepted_take_id': None}]}
    runtime.context['refs'] = {'clip_lane': {}}
    runtime.clips = SimpleNamespace(snapshot=AsyncMock(return_value=state))
    runtime._review = AsyncMock(return_value=None)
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
@pytest.mark.parametrize('owner_status', ['repair_ready', 'awaiting_provider'])
async def test_automatic_capacity_repair_is_worker_owned(monkeypatch, owner_status):
    from pipeline.directing.video_routes import VideoProfileError
    from pipeline.directing import clip_capacity_repair
    runtime, _, _, _ = setup_runtime()
    state = {'lane': {}, 'revision_stamp': {'board_revision': 'board-1'},
        'slots': [{'clip_id': 'clip-1', 'accepted_take_id': None}]}
    state['lane'] = {'intent_reference': {}}
    runtime.context.update(review_policy='automatic_clear', refs={'clip_lane': {}})
    runtime.clips = SimpleNamespace(snapshot=AsyncMock(return_value=state))
    runtime._review = AsyncMock(return_value=None)
    runtime.read = AsyncMock(return_value={'clip_intents': [{'clip_id': 'clip-1'}]})
    runtime._prepare_target = AsyncMock(return_value=object())
    runtime.put = AsyncMock(side_effect=AssertionError('No renderer input before capacity repair'))
    runtime.attempt_id = AsyncMock(return_value='unreserved-director-id')
    runtime._attempt_exists = AsyncMock(return_value=False)
    def impossible(_): raise VideoProfileError('Immutable renderer floor exceeds capacity')
    monkeypatch.setattr(runtime_module, 'preflight_video_renderer', impossible)
    repair = AsyncMock(return_value={'status': owner_status, 'stage': 'clips'})
    monkeypatch.setattr(clip_capacity_repair, 'repair_capacity', repair)
    runtime.execute_lane = AsyncMock(return_value={'status': 'complete', 'stage': 'clips'})
    result = await DirectorRuntime.execute_lane(runtime, 'clips')
    repair.assert_awaited_once()
    if owner_status == 'repair_ready':
        runtime.execute_lane.assert_awaited_once_with('clips')
        assert result['status'] == 'complete'
    else:
        runtime.execute_lane.assert_not_awaited()
        assert result['status'] == 'awaiting_provider'
    runtime.put.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('measured_ms,reservation_code', [(4000,None),(4042,None),(4043,None),
    (4000,'55P03'),(4000,'40001'),(4000,'XX000')])
async def test_clip_review_uses_full_cloud_measured_delivery_and_rejects_excess(monkeypatch, tmp_path, measured_ms,reservation_code):
    from persistence.client import SupabaseRequestError
    from pipeline.directing.video_routes import VideoProfileError
    from tests.test_ms_video_routes import compiled

    runtime, _, _, _ = setup_runtime()
    request = compiled(target_duration_ms=4000)
    state = {'lane': {'intent_reference': {}}, 'revision_stamp': {'board_revision': 'board-1'},
        'slots': [{'clip_id': 'clip-1', 'scene_id': 'scene-1', 'accepted_take_id': None}]}
    runtime.context.update(refs={'clip_lane': {}}, usage_job_id=str(uuid4()), review_policy='human_every_frame')
    runtime.config = {'videos': [{'request_profile_id': request['request_profile_id'], 'tariff': {}}]}
    runtime.clips = SimpleNamespace(snapshot=AsyncMock(return_value=state), commit=AsyncMock())
    runtime.runs.publish_review = AsyncMock()
    runtime._review = AsyncMock(return_value=None)
    runtime._prepare_target = AsyncMock(return_value=SimpleNamespace(record=lambda: {'input': 'exact'}))
    runtime._attempt_exists = AsyncMock(return_value=False)
    runtime.client = SimpleNamespace(select_rows=AsyncMock(return_value=[]))
    decision = {'envelope': {'result': {'target_duration_ms': 4000, 'operation': 'image_to_video'}}}
    runtime.read = AsyncMock(side_effect=[{'clip_intents': [{'clip_id': 'clip-1'}]}, decision, {}])
    stored = []
    async def put(value):
        stored.append(deepcopy(value))
        return {'artifact_id': str(uuid4())}
    runtime.put = put
    runtime.cloud, runtime.limits, runtime.project_dir = object(), object(), tmp_path
    director = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value={
        'status': 'direction_ready', 'attempt': {'id': '11111111-1111-4111-8111-111111111111'},
        'output_reference': {'artifact_id': 'direction'}}))
    renderer = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value={
        'status': 'delivered', 'output_reference': {'artifact_id': 'paid-video'}}))
    if reservation_code:
        renderer.reserve.side_effect=SupabaseRequestError('private database details',database_code=reservation_code)
    runtime.directors, runtime.renderers = {'clips': director}, {'clips': renderer}
    runtime.observer = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value={
        'status': 'observation_ready', 'output_reference': {'artifact_id': 'observation'}}))
    monkeypatch.setattr(runtime_module, 'preflight_video_renderer', lambda _: None)
    monkeypatch.setattr(runtime_module, 'preflight_video_observer_capacity', lambda _, **__: None)
    monkeypatch.setattr(runtime_module, 'compile_video_direction', AsyncMock(return_value=request))
    monkeypatch.setattr(runtime_module, 'director_route', lambda _: object())
    monkeypatch.setattr(runtime_module, 'tariff', lambda _: object())
    monkeypatch.setattr(runtime_module, 'derive_video_samples', AsyncMock(return_value={
        'manifest': {'artifact_id': 'samples'}, 'evidence': {'measured_media': {'duration_ms': measured_ms}}}))
    prepare = AsyncMock(return_value=SimpleNamespace(record=lambda: {'observer': 'exact'}))
    monkeypatch.setattr(runtime_module, 'prepare_observer', prepare)
    if reservation_code:
        if reservation_code in {'55P03','40001'}:
            result = await runtime.execute_lane('clips')
            assert result['status']=='awaiting_reservation'
            assert stored[-1]['reason']=='database_transaction_retry'
            from tests.test_ms_reservation_retry import verify_emitted_reservation_retry
            await verify_emitted_reservation_retry(monkeypatch, runtime, result, stored, state)
            assert 'private database details' not in str(stored)
        else:
            with pytest.raises(SupabaseRequestError):await runtime.execute_lane('clips')
        renderer.execute.assert_not_awaited()
        runtime.runs.publish_review.assert_not_awaited()
        assert renderer.reserve.await_args.kwargs['usage_job_id']==runtime.context['usage_job_id']
        assert renderer.reserve.await_args.kwargs['job_id']==runtime.fence['job_id']
        return
    if measured_ms > 4042:
        with pytest.raises(VideoProfileError, match='output timing policy'):
            await runtime.execute_lane('clips')
        prepare.assert_not_awaited()
        runtime.runs.publish_review.assert_not_awaited()
    else:
        assert (await runtime.execute_lane('clips'))['status'] == 'pending_review'
        candidate = stored[-1]
        assert candidate['acceptance']['delivered_start_ms'] == 0
        assert candidate['acceptance']['delivered_end_ms'] == measured_ms
        assert candidate['acceptance']['director_attempt_id'] == '11111111-1111-4111-8111-111111111111'
        assert request['payload']['duration'] == 4
        assert renderer.reserve.await_args.kwargs['maximum_quantities']['generated_ms'] == 4042
    runtime.clips.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_automatic_clear_clip_skips_observer_and_machine_review_and_commits_delivery(monkeypatch, tmp_path):
    import json
    from tests.test_ms_video_routes import compiled
    request = compiled(target_duration_ms=4000)
    runtime, _, _, _ = setup_runtime()
    state = {'lane': {'intent_reference': {}, 'review_policy': 'automatic_clear'},
        'revision_stamp': {'board_revision': 'board-1'},
        'slots': [{'clip_id': 'clip-1', 'scene_id': 'scene-1', 'accepted_take_id': None}]}
    runtime.context.update(refs={'clip_lane': {}}, usage_job_id=str(uuid4()),
        review_policy='automatic_clear', plan={'contract_repair_call_cap': 1})
    runtime.config = {'videos': [{'request_profile_id': request['request_profile_id'], 'tariff': {}}]}
    runtime.clips = SimpleNamespace(snapshot=AsyncMock(return_value=state), commit=AsyncMock())
    runtime.runs.publish_review = AsyncMock()
    runtime._review = AsyncMock(return_value=None)
    task = {'CALL': {'context_manifest': {'context_manifest_id': 'context-1'}},
        'TARGET_CLIP': {'intent': {}}}
    prepared = SimpleNamespace(record=lambda: {'format': 'morpheus.video_director_input/v2',
        'task_json': json.dumps(task)})
    runtime._prepare_target = AsyncMock(return_value=prepared)
    runtime._attempt_exists = AsyncMock(return_value=False)
    runtime._attempt_is_reserved = AsyncMock(return_value=False)
    runtime.client = SimpleNamespace(select_rows=AsyncMock(return_value=[]), rpc=AsyncMock())
    decision = {'envelope': {'result': {'target_duration_ms': 4000, 'operation': 'image_to_video'}}}
    calls = 0
    async def read(_, role):
        nonlocal calls
        calls += 1
        if role == 'intent':
            return {'clip_intents': [{'clip_id': 'clip-1'}]}
        if role == 'observation':
            return decision
        return prepared.record()
    runtime.read = read
    stored = []
    async def put(value, role='manifest'):
        stored.append((value, role))
        return {'artifact_id': 'stored-' + str(len(stored))}
    runtime.put = put
    runtime.cloud, runtime.limits, runtime.project_dir = object(), object(), tmp_path
    director = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value={
        'status': 'direction_ready', 'attempt': {'id': '11111111-1111-4111-8111-111111111111'},
        'output_reference': {'artifact_id': 'direction'}}))
    renderer = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value={
        'status': 'delivered', 'output_reference': {'artifact_id': 'paid-video'}}))
    runtime.directors, runtime.renderers = {'clips': director}, {'clips': renderer}
    runtime.observer = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock())
    runtime.machine_reviews = SimpleNamespace(clip=AsyncMock())
    monkeypatch.setattr(runtime_module, 'preflight_video_renderer', lambda _: None)
    monkeypatch.setattr(runtime_module, 'director_route', lambda _: object())
    observer_preflight = AsyncMock()
    monkeypatch.setattr(runtime_module, 'preflight_video_observer_capacity', observer_preflight)
    monkeypatch.setattr(runtime_module, 'tariff', lambda _: object())
    monkeypatch.setattr(runtime_module, 'derive_video_samples', AsyncMock(return_value={
        'manifest': {'artifact_id': 'samples'}, 'evidence': {'measured_media': {'duration_ms': 4000}}}))
    monkeypatch.setattr('pipeline.directing.video_direction_repair.compile_with_repairs', AsyncMock(return_value={
        'status': 'compiled', 'prepared': prepared,
        'directed': director.execute.return_value, 'decision': decision, 'compiled': request}))
    result = await runtime.execute_lane('clips')
    assert result['status'] == 'accepted'
    kwargs = runtime.clips.commit.await_args.kwargs
    assert kwargs['review_mode'] == 'automatic' and kwargs['observer_attempt_id'] is None
    assert kwargs['delivered_start_ms'] == 0 and kwargs['delivered_end_ms'] == 4000
    runtime.observer.reserve.assert_not_awaited()
    runtime.observer.execute.assert_not_awaited()
    runtime.machine_reviews.clip.assert_not_awaited()
    runtime.runs.publish_review.assert_not_awaited()
    runtime._ensure_observer_affordability.assert_awaited()
    observer_preflight.assert_not_awaited()
    runtime.client.rpc.assert_not_awaited()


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
    runtime.board.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_automatic_clear_frame_earmarks_no_observer_and_commits_its_clear_observation(monkeypatch, tmp_path):
    """The thin frames lane must not buy observation capacity it never spends.

    The commitment it used to mint is a hold plus one agent call that no frame
    settle path released, so a long lane walked into production_spending_limit.
    """
    import json

    runtime, _, _, _ = setup_runtime()
    state = {'lane': {'coverage_reference': {}, 'review_policy': 'automatic_clear'},
        'revision_stamp': {'board_revision': 'board-1'},
        'slots': [{'frame_id': 'frame-1', 'scene_id': 'scene-1', 'accepted_take_id': None}]}
    runtime.context.update(refs={'coverage': {}}, usage_job_id=str(uuid4()), review_policy='automatic_clear')
    runtime.config = {'image': {'tariff': {}}}
    runtime.board = SimpleNamespace(snapshot=AsyncMock(return_value=state), commit=AsyncMock())
    runtime.runs.publish_review = AsyncMock()
    runtime._review = AsyncMock(return_value=None)
    task = {'CALL': {'context_manifest': {'context_manifest_id': 'context-1'}}, 'TARGET_FRAME': {'intent': {}}}
    prepared = SimpleNamespace(record=lambda: {'format': 'morpheus.director_input/v1',
        'task_json': json.dumps(task)}, attachments=[])
    runtime._prepare_target = AsyncMock(return_value=prepared)
    runtime._attempt_exists = AsyncMock(return_value=False)
    runtime._attempt_is_reserved = AsyncMock(return_value=False)
    runtime.client = SimpleNamespace(select_rows=AsyncMock(return_value=[]), rpc=AsyncMock())
    decision = {'result': {'operation': 'generate'}}

    async def read(_, role):
        if role == 'intent':
            return {'frame_intents': [{'frame_id': 'frame-1', 'scene_id': 'scene-1'}]}
        if role == 'observation':
            return decision
        return prepared.record()
    runtime.read = read
    stored = []

    async def put(value, role='manifest'):
        stored.append(value)
        return {'artifact_id': 'stored-' + str(len(stored))}
    runtime.put = put
    runtime.cloud, runtime.limits, runtime.project_dir = object(), object(), tmp_path
    director = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value={
        'status': 'direction_ready', 'attempt': {'id': '11111111-1111-4111-8111-111111111111'},
        'output_reference': {'artifact_id': 'direction'}}))
    renderer = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value={
        'status': 'delivered', 'output_reference': {'artifact_id': 'paid-frame'}}))
    runtime.directors, runtime.renderers = {'frames': director}, {'frames': renderer}
    runtime.observer = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock())
    monkeypatch.setattr(runtime_module, 'director_route', lambda _: object())
    monkeypatch.setattr(runtime_module, 'tariff', lambda _: object())
    monkeypatch.setattr(runtime_module, 'preflight_still_observer_capacity', lambda *_, **__: None)
    monkeypatch.setattr(runtime_module, 'compile_image_direction',
        AsyncMock(return_value={'request_digest': 'd' * 64}))
    monkeypatch.setattr('pipeline.directing.visual_capacity.check_runtime_look_capacity', AsyncMock())

    result = await runtime.execute_lane('frames')

    assert result['status'] == 'accepted'
    runtime._ensure_observer_affordability.assert_not_awaited()
    runtime.observer.reserve.assert_not_awaited()
    runtime.observer.execute.assert_not_awaited()
    kwargs = runtime.board.commit.await_args.kwargs
    assert kwargs['review_mode'] == 'automatic' and kwargs['observer_attempt_id'] is None
    assert kwargs['image_attempt_id'] and kwargs['director_attempt_id']
    observation = next(value for value in stored if value.get('modality') == 'still')
    assert observation['recommendation'] == 'accept' and observation['differences'] == []


@pytest.mark.asyncio
async def test_a_reviewed_frames_lane_still_earmarks_its_observation(monkeypatch, tmp_path):
    """Only the thin lane skips: every policy that dispatches an observer keeps
    the mandatory allocation the reservation trigger still requires."""
    import json

    runtime, _, _, _ = setup_runtime()
    state = {'lane': {'coverage_reference': {}, 'review_policy': 'human_every_frame'},
        'revision_stamp': {'board_revision': 'board-1'},
        'slots': [{'frame_id': 'frame-1', 'scene_id': 'scene-1', 'accepted_take_id': None}]}
    runtime.context.update(refs={'coverage': {}}, usage_job_id=str(uuid4()), review_policy='human_every_frame')
    runtime.config = {'image': {'tariff': {}}}
    runtime.board = SimpleNamespace(snapshot=AsyncMock(return_value=state), commit=AsyncMock())
    runtime.runs.publish_review = AsyncMock()
    runtime._review = AsyncMock(return_value=None)
    prepared = SimpleNamespace(record=lambda: {'format': 'morpheus.director_input/v1',
        'task_json': json.dumps({'CALL': {}})}, attachments=[])
    runtime._prepare_target = AsyncMock(return_value=prepared)
    runtime._attempt_exists = AsyncMock(return_value=False)
    runtime._attempt_is_reserved = AsyncMock(return_value=False)
    runtime.client = SimpleNamespace(select_rows=AsyncMock(return_value=[]), rpc=AsyncMock())
    director = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value={
        'status': 'needs_input', 'reason': 'stop-before-render'}))
    runtime.directors, runtime.renderers = {'frames': director}, {'frames': SimpleNamespace()}
    runtime.read = AsyncMock(return_value={'frame_intents': [{'frame_id': 'frame-1', 'scene_id': 'scene-1'}]})
    runtime.put = AsyncMock(return_value={'artifact_id': 'stored'})
    runtime.cloud, runtime.limits, runtime.project_dir = object(), object(), tmp_path
    monkeypatch.setattr(runtime_module, 'director_route', lambda _: object())
    monkeypatch.setattr(runtime_module, 'preflight_still_observer_capacity', lambda *_, **__: None)
    monkeypatch.setattr('pipeline.directing.visual_capacity.check_runtime_look_capacity', AsyncMock())

    assert (await runtime.execute_lane('frames'))['status'] == 'needs_input'
    runtime._ensure_observer_affordability.assert_awaited_once()
