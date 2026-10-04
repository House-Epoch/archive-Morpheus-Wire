"""No-spend worker proof boundaries for generated media observation."""
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4, uuid5
import json
from pathlib import Path

import pytest

from pipeline.directing import runtime as runtime_module
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.runtime import DirectorRuntime
from pipeline.directing.media import prepare_image_director
from pipeline.directing.observer import prepare_observer, restore_observer, STATE_RELEASE
from pipeline.directing.video_samples import VideoEvidenceLimits
from pipeline.production.board import canonical
from pipeline.production.autonomous_av import observe_clip
from workers.director_result import reconcile_director_usage
from workers import director_result as worker_result
from pipeline.production.runs import ProductionRunError
from tests.test_ms_director_media import LIMITS, args, pixels, setup_inputs


def worker(*, observation=None, existing=False):
    runtime = DirectorRuntime.__new__(DirectorRuntime)
    runtime.identity = {'project_id': 'project-test', 'user_id': str(uuid4()), 'run_id': str(uuid4())}
    runtime.context = {'run_id': runtime.identity['run_id'], 'usage_job_id': str(uuid4())}
    runtime.fence = {'job_id': str(uuid4()), 'fence_token': str(uuid4()), 'fence_version': 1}
    runtime.limits = object()
    runtime.cloud = object()
    runtime._attempt_exists = AsyncMock(return_value=existing)
    runtime._ensure_postpaid_affordability = AsyncMock()
    runtime._settle_postpaid_operation = AsyncMock()
    runtime.put = AsyncMock(return_value={'artifact_id': 'observer-input'})
    runtime._pending = AsyncMock(return_value={'status': 'awaiting_provider'})
    runtime.reasoning_reservation_options = lambda _: {'repair': False, 'purpose': 'normal'}
    runtime.observer = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock())
    runtime.client = SimpleNamespace(rpc=AsyncMock(), select_rows=AsyncMock())
    output = observation or {'observation_id': 'obs', 'recommendation': 'accept',
                             'differences': [], 'uncertainties': [], 'evidence': []}
    runtime.read = AsyncMock(side_effect=lambda ref, role: {
        'observation': output,
        'manifest': {'format': 'morpheus.paid_observer/v1',
                     'input_reference': {'artifact_id': 'observer-input'}}
        if ref.get('artifact_id') == 'paid-request' else {'format': 'morpheus.observer_input/v1'},
    }[role])
    return runtime


@pytest.mark.asyncio
async def test_selected_moment_observer_preparation_and_cold_restore_use_actual_decision():
    db, cloud, _, prior, receipt, task = await setup_inputs()
    original = await prepare_image_director(**args(db, cloud, prior, receipt, task))
    record = original.record()
    source_task = json.loads(record['task_json'])
    source_task['TARGET_FRAME'] = {'turn_id': 'turn_00001'}
    record['task_json'] = json.dumps(source_task, sort_keys=True, separators=(',', ':'))
    input_artifact = await cloud.put(project_id='test-project', user_id=db.user,
        content=canonical(record), media_type='application/json', role='manifest')
    output = await cloud.put(project_id='test-project', user_id=db.user,
        content=pixels('blue'), media_type='image/png', role='frame')
    moment = {'decision_id': 'decision-1', 'prompt': 'The chosen blue shot',
              'chronology_context': {'event': 'evt-1'}}
    observed = await prepare_observer(cloud=cloud, project_id='test-project', user_id=db.user,
        director_input_reference=input_artifact.reference(), artifact_reference=output.reference(),
        observation_id='observation-1', limits=VideoEvidenceLimits(LIMITS), selected_moment=moment)
    target = json.loads(observed.assembled.task_json)['TARGET']
    assert target['intent_id'] == 'decision-1'
    assert target['selected_moment'] == moment
    assert observed.assembled.prompt_release == STATE_RELEASE
    saved = await cloud.put(project_id='test-project', user_id=db.user,
        content=canonical(observed.record()), media_type='application/json', role='manifest')
    restored = await restore_observer(cloud=cloud, project_id='test-project', user_id=db.user,
        input_reference=saved.reference(), limits=VideoEvidenceLimits(LIMITS))
    assert restored.record() == observed.record()


@pytest.mark.asyncio
async def test_selected_frame_observer_uses_one_stable_paid_identity_then_restores_without_reserving(monkeypatch):
    prepared = SimpleNamespace(record=lambda: {'format': 'morpheus.observer_input/v1'})
    prepare = AsyncMock(return_value=prepared)
    monkeypatch.setattr(runtime_module, 'prepare_observer', prepare)
    monkeypatch.setattr(runtime_module, 'director_route', lambda _: object())
    runtime = worker()
    runtime.config = {}
    media_id = str(uuid4())
    expected_id = str(uuid5(UUID(media_id), 'generated-media-observer/v1'))
    runtime.observer.execute.return_value = {
        'status': 'observation_ready',
        'attempt': {'input_manifest': {'artifact_id': 'paid-request'}},
        'output_reference': {'artifact_id': 'observed-output'},
    }
    moment = {'decision_id': 'decision-1', 'prompt': 'Exact chosen shot',
              'chronology_context': {'event': 'evt-1'}}
    args = dict(stage='frames', target='decision-1', media_id=media_id,
        director_input_reference={'artifact_id': 'director-input'},
        artifact_reference={'artifact_id': 'rendered'}, completed=0, total=1,
        selected_moment=moment)
    first = await runtime._observe_generated(**args)
    assert first['status'] == 'accepted'
    assert first['observer_attempt_id'] == expected_id
    assert first['proof']['observer_attempt_id'] == expected_id
    assert prepare.await_args.kwargs['selected_moment'] == moment
    assert runtime.observer.reserve.await_count == 1
    assert runtime.observer.execute.await_args.kwargs['attempt_id'] == expected_id
    assert runtime._settle_postpaid_operation.await_count == 1

    # A crash after paid observation but before commit restores the exact
    # attempt and output; it cannot reserve or bill another observer.
    runtime._attempt_exists.return_value = True
    second = await runtime._observe_generated(**args)
    assert second['proof'] == first['proof']
    assert runtime.observer.reserve.await_count == 1
    assert runtime.observer.execute.await_count == 2
    assert runtime._settle_postpaid_operation.await_count == 2  # same idempotent settlement key


@pytest.mark.asyncio
@pytest.mark.parametrize('output,status', [
    ({'status': 'awaiting_same_response', 'attempt': {'id': 'old'}}, 'pending'),
    ({'status': 'observation_ready', 'attempt': {'input_manifest': {'artifact_id': 'paid-request'}},
      'output_reference': {'artifact_id': 'observed-output'}}, 'rejected'),
])
async def test_missing_or_blocking_observation_cannot_create_acceptance_proof(monkeypatch, output, status):
    runtime = worker(observation={'observation_id': 'obs', 'recommendation': 'reject',
        'differences': [{'severity': 'blocking'}], 'uncertainties': [], 'evidence': []}, existing=True)
    runtime.observer.execute.return_value = output
    result = await runtime._observe_generated(stage='frames', target='decision-1',
        media_id=str(uuid4()), director_input_reference={'artifact_id': 'director-input'},
        artifact_reference={'artifact_id': 'rendered'}, completed=0, total=1,
        selected_moment={'decision_id': 'decision-1', 'prompt': 'shot', 'chronology_context': {}})
    assert result['status'] == status
    assert 'proof' not in result
    if status == 'rejected':
        assert result['result']['status'] == 'needs_input'
        assert result['result']['reason_code'] == 'observed_generated_media_rejected'
        assert result['result']['runtime_classification']['class'] == 'observer_rejection'
        assert result['result']['requires_user_input'] is True
        assert result['result']['diagnostic_reference'] == {'artifact_id': 'observer-input'}
        diagnostic = runtime.put.await_args.args[0]
        assert diagnostic['format'] == 'ms.observed_generated_rejection/v1'
        assert diagnostic['observer_attempt_id'] == runtime.observer.execute.await_args.kwargs['attempt_id']
    runtime.observer.reserve.assert_not_awaited()
    runtime.client.rpc.assert_not_awaited()


@pytest.mark.asyncio
async def test_frame_commit_requires_selected_moment_and_passes_exact_fence():
    runtime = worker()
    with pytest.raises(DirectorInputError, match='selected moment'):
        await runtime._commit_observed(stage='frames', target='decision',
            generated_media_id=str(uuid4()), revision={}, predecessor_id=None,
            record={}, proof={})
    runtime.client.rpc.return_value = {'replayed': False}
    moment_id = str(uuid4())
    await runtime._commit_observed(stage='frames', target='decision',
        moment_id=moment_id, generated_media_id=str(uuid4()), revision={'board_revision': 'old'},
        predecessor_id=None, record={'observation': {'artifact_id': 'exact'}}, proof={'observer_attempt_id': 'paid'})
    name, payload = runtime.client.rpc.await_args.args
    assert name == 'morpheuswire_commit_observed_generated_media'
    assert payload['p_moment_id'] == moment_id
    assert payload['p_job_id'] == runtime.fence['job_id']
    assert payload['p_record']['observation']['artifact_id'] == 'exact'


@pytest.mark.asyncio
async def test_nonblocking_still_review_parks_with_durable_diagnostic():
    runtime = worker(observation={'observation_id': 'obs', 'recommendation': 'review',
        'differences': [], 'uncertainties': [{'description': 'unseen detail'}], 'evidence': []},
        existing=True)
    runtime.observer.execute.return_value = {
        'status': 'observation_ready',
        'attempt': {'input_manifest': {'artifact_id': 'paid-request'}},
        'output_reference': {'artifact_id': 'observed-output'},
    }
    result = await runtime._observe_generated(stage='frames', target='decision-1',
        media_id=str(uuid4()), director_input_reference={'artifact_id': 'director-input'},
        artifact_reference={'artifact_id': 'rendered'}, completed=0, total=1,
        selected_moment={'decision_id': 'decision-1', 'prompt': 'shot', 'chronology_context': {}})
    assert result['status'] == 'rejected' and 'proof' not in result
    assert result['result']['status'] == 'needs_input'
    assert result['result']['reason_code'] == 'observed_generated_media_review_required'
    assert result['result']['diagnostic_reference'] == {'artifact_id': 'observer-input'}


@pytest.mark.asyncio
async def test_unobserved_prior_pointer_stops_before_any_new_provider_work():
    runtime = worker()
    runtime.client.rpc.return_value = {'total': 1, 'accepted': 0}
    with pytest.raises(DirectorInputError, match='accepted observer proof'):
        await runtime._require_observed_progress('frames', 1)
    runtime.client.rpc.assert_awaited_once()
    runtime.observer.execute.assert_not_awaited()


def test_clip_record_builder_forwards_observation_acceptance_and_predecessor():
    record = runtime_module._mechanical_generated_record({
        'operation': 'image_to_video',
        'input_reference': {'artifact_id': 'input'},
        'direction_reference': {'artifact_id': 'direction'},
        'artifact_reference': {'artifact_id': 'clip'},
        'video_samples_reference': {'artifact_id': 'samples'},
    }, target_id='clip-2', intent_sha256='a'*64,
        provider_receipt={'media_attempt_id': 'paid-video',
                          'observer_attempt_id': 'paid-observer'},
        predecessor_id='first-clip',
        observation_reference={'artifact_id': 'observed'},
        machine_acceptance={'decision': 'accept', 'actor': 'machine'})
    assert record['predecessor_id'] == 'first-clip'
    assert record['observation'] == {'artifact_id': 'observed'}
    assert record['machine_acceptance'] == {'decision': 'accept', 'actor': 'machine'}
    assert record['video_samples_reference'] == {'artifact_id': 'samples'}


@pytest.mark.asyncio
@pytest.mark.parametrize('accepted', [True, False])
async def test_frame_turn_orders_existing_render_observer_and_commit(monkeypatch, accepted):
    runtime = worker()
    decision_id, director_id = (str(uuid4()) for _ in range(2))
    state = {'revision_stamp': {'board_revision': 'before'}, 'moments': [{
        'id': str(uuid4()), 'position': 1, 'turn_attempt_id': director_id,
        'generated_media_id': None, 'chronology_context': {'event': 'evt-1'},
        'decision_reference': {'decision_id': decision_id, 'reference': {'artifact_id': 'direction'},
            'input_reference': {'artifact_id': 'input'}, 'prompt': 'the shot'},
    }]}
    runtime.context['revision_stamp'] = state['revision_stamp']
    runtime.project_dir = Path('.')
    runtime.config = {'image': {'tariff': 'unused'}}
    runtime.board = SimpleNamespace(director_moment_snapshot=AsyncMock(return_value=state))
    runtime.directors = {'frames': SimpleNamespace(restore_input=AsyncMock(return_value=object()))}
    runtime._frame_budget = lambda: 1
    runtime._require_observed_progress = AsyncMock()
    runtime._attempt_exists = AsyncMock(return_value=True)
    runtime.read = AsyncMock(return_value={'result': {}})
    runtime.put = AsyncMock(return_value={'artifact_id': 'render-request'})
    events = []
    async def rendered(**kwargs):
        assert kwargs['attempt_id'] == str(uuid5(UUID(decision_id), 'frame-render/v1'))
        events.append('render')
        return {'status': 'delivered', 'output_reference': {'artifact_id': 'frame'}}
    runtime.renderers = {'frames': SimpleNamespace(execute=rendered, reserve=AsyncMock())}
    async def observed(**_):
        events.append('observe')
        if not accepted:
            return {'status': 'rejected', 'result': runtime.result('needs_input',
                stage='frames', completed=0, total=1,
                reason_code='observed_generated_media_rejected')}
        return {'status': 'accepted', 'observer_attempt_id': str(uuid4()),
            'observation_reference': {'artifact_id': 'observation'},
            'proof': {'observer_attempt_id': str(uuid4())}}
    async def committed(**_):
        events.append('commit')
    runtime._observe_generated = observed
    runtime._commit_observed = committed
    runtime._settle_postpaid_operation = AsyncMock(return_value={'settled': True})
    monkeypatch.setattr(runtime_module, 'preflight_still_observer_capacity', lambda *_args, **_kw: None)
    monkeypatch.setattr(runtime_module, 'compile_image_direction',
        AsyncMock(return_value={'operation': 'generate'}))
    monkeypatch.setattr(runtime_module, 'tariff', lambda _: object())
    outcome = await runtime._execute_frame_turn()
    assert events == (['render', 'observe', 'commit'] if accepted else ['render', 'observe'])
    assert outcome['status'] == ('generated' if accepted else 'needs_input')
    assert runtime._settle_postpaid_operation.await_count == (1 if accepted else 0)
    runtime.renderers['frames'].reserve.assert_not_awaited()


@pytest.mark.asyncio
async def test_last_clip_commit_crash_resumes_complete_without_provider_repost(monkeypatch):
    from pipeline.production import video_decisions
    runtime = worker()
    runtime.context.update(revision_stamp={'board_revision': 'accepted'},
                           refs={'clip_lane': {'artifact_id': 'lane'}})
    runtime.board = SimpleNamespace(director_moment_snapshot=AsyncMock(return_value={
        'revision_stamp': {'board_revision': 'accepted'}, 'finished': {'frame_budget': 1},
        'moments': [{'generated_media_id': 'frame-accepted'}]}))
    runtime.clips = SimpleNamespace(snapshot=AsyncMock(return_value={
        'lane': {'intent_reference': {'artifact_id': 'lane'}},
        'revision_stamp': {'board_revision': 'accepted'},
        'slots': [{'clip_id': 'clip-1', 'generated_media_id': 'clip-accepted'}]}))
    runtime.read = AsyncMock(return_value={'clip_intents': [{'clip_id': 'clip-1'}]})
    runtime._require_observed_progress = AsyncMock()
    runtime._attempt_exists = AsyncMock(side_effect=AssertionError('provider must not be queried'))
    runtime._prepare_target = AsyncMock(side_effect=AssertionError('no new director'))
    runtime.put = AsyncMock(side_effect=AssertionError('no new request'))
    monkeypatch.setattr(video_decisions, 'available_moments', lambda _: [])
    result = await runtime.execute_lane('clips')
    assert result['status'] == 'complete' and (result['completed'], result['total']) == (1, 1)
    assert [call.args for call in runtime._require_observed_progress.await_args_list] == [
        ('frames', 1), ('clips', 1)]
    runtime._attempt_exists.assert_not_awaited()
    runtime._prepare_target.assert_not_awaited()


@pytest.mark.asyncio
async def test_new_full_av_reservation_checks_wallet_after_paid_renderer(monkeypatch):
    from pipeline.production import autonomous_av
    run = str(uuid4())
    image = {'artifact_id': str(uuid4()), 'sha256': 'a' * 64,
             'media_type': 'image/png', 'durable_uri': 'supabase://assets/original-frame'}
    artifact_ref, input_ref, request_ref = ({'artifact_id': str(uuid4())} for _ in range(3))
    revision = {'board_revision': 'before'}
    media_id = str(uuid4())
    async def rows(table, **_):
        if table == 'morpheuswire_production_attempts':
            return [{'id': media_id, 'target_id': 'clip', 'status': 'complete',
                     'outcome': 'delivered', 'input_manifest': request_ref,
                     'revision_stamp': revision, 'actual_micro_usd': 42,
                     'provider_request_id': 'original-paid-render'}]
        if table == 'morpheuswire_production_video_decisions':
            return [{'id': str(uuid4()), 'input_reference': input_ref,
                     'decision_reference': {}}]
        if table == 'morpheuswire_av_commitments':
            return []
        raise AssertionError(table)
    service = SimpleNamespace(reserve=AsyncMock(),execute=AsyncMock())
    runtime = SimpleNamespace(
        identity={'run_id': run, 'project_id': 'project', 'user_id': 'owner'},
        fence={'job_id': str(uuid4()), 'fence_token': str(uuid4()), 'fence_version': 1},
        context={'plan': {'contract_repair_call_cap': 0}, 'usage_job_id': str(uuid4())},
        config={'recorded_at': '2026-10-03T00:00:00Z'}, av_observer=service,
        _attempt_exists=AsyncMock(return_value=False),
        _ensure_postpaid_affordability=AsyncMock(side_effect=DirectorInputError('exhausted')),
        read=AsyncMock(side_effect=[
            {'task_json': json.dumps({'CALL': {
                'selected_moment_video_contract': 'morpheus.selected_moment_video/v1',
                'available_video_moments': [{'decision_id': 'frame', 'artifact_reference': image}]
             }}), 'attachments': []},
            {'references': [image], 'selected_frame_ids': ['frame'], 'timing': {}}]),
        put=AsyncMock(return_value={'artifact_id': str(uuid4())}),
        client=SimpleNamespace(select_rows=AsyncMock(side_effect=rows)),
        runs=SimpleNamespace(get=AsyncMock(return_value={'status': 'ready', 'context': {
            'format': 'ms.director_runtime/v1', 'mode': 'ms.director'}}),
            budget=SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': revision}))),
        cloud=object(),
    )
    monkeypatch.setattr(autonomous_av, 'prepare_av_inputs', AsyncMock(return_value={
        'evidence_reference': {'artifact_id': str(uuid4())}}))
    with pytest.raises(DirectorInputError, match='exhausted'):
        await observe_clip(runtime, artifact_reference=artifact_ref,
            input_reference=input_ref, request_reference=request_ref)
    autonomous_av.prepare_av_inputs.assert_awaited_once()
    assert autonomous_av.prepare_av_inputs.await_args.kwargs['image_references'] == [image]
    authorization = runtime.put.await_args.args[0]
    assert authorization['format'] == 'ms.generated_media_av_authorization/v1'
    assert authorization['media_attempt_id'] == media_id
    assert authorization['source_reference'] == artifact_ref
    assert authorization['request_reference'] == request_ref
    runtime._ensure_postpaid_affordability.assert_awaited_once()
    service.reserve.assert_not_awaited()
    service.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_last_clip_commit_crash_reconciles_usage_without_media_repost_or_recharge(monkeypatch):
    """A terminal replay sweeps the existing attempt's postpaid usage ID."""
    settled = set()
    charges = []
    async def settle(user_id, pipeline_job_id, *, usage_job_id):
        assert (user_id, pipeline_job_id) == ('owner', 'project:video_generation')
        delta = 0 if usage_job_id in settled else 7
        settled.add(usage_job_id)
        charges.append(delta)
        return {'charged_credits': delta, 'actual_base_cost_usd': 0.42,
                'cost_route': {'basis': 'provider_reported'},
                'reason': 'no_delta' if delta == 0 else 'charged'}
    monkeypatch.setattr('core.economy_settlement.settle_postpaid_usage_job', settle)
    db = SimpleNamespace(select_rows=AsyncMock(return_value=[{'usage_job_id': 'clip-usage'}]),
                         rpc=AsyncMock(return_value={'recorded': True}))
    for _ in range(2):
        ids = await reconcile_director_usage(db, binding={'run_id': 'run'}, user_id='owner',
            project_id='project', job_key='video_generation', current_usage_id='clip-usage')
        assert ids == {'clip-usage'}
    assert charges == [7, 0]
    assert db.select_rows.await_count == 2
    assert all(call.args[0] == 'morpheuswire_append_progressive_run_event'
               for call in db.rpc.await_args_list)


@pytest.mark.asyncio
async def test_terminal_media_result_requires_current_accepted_observer_proof(monkeypatch):
    run = str(uuid4())
    service = SimpleNamespace(get=AsyncMock(return_value={'context': {'prerequisites': []}}),
        budget=SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': {}})))
    monkeypatch.setattr(worker_result, 'ProductionRuns', lambda _: service)
    monkeypatch.setattr(worker_result, 'durable_progress',
        AsyncMock(return_value={'done': 1, 'expected': 2}))
    db = SimpleNamespace(rpc=AsyncMock(return_value={'total': 1, 'accepted': 0}))
    value = {'status': 'generated', 'completed': 1, 'total': 2}
    binding = {'run_id': run, 'operation': 'clips'}
    with pytest.raises(ProductionRunError, match='accepted observer proof'):
        await worker_result.verify_director_result(db, project_id='project',
            user_id='owner', binding=binding, value=value)
    assert db.rpc.await_args.args == ('morpheuswire_observed_generated_progress', {
        'p_run_id': run, 'p_owner_user_id': 'owner', 'p_stage': 'clips'})
    db.rpc.return_value = {'total': 1, 'accepted': 1}
    counts = await worker_result.verify_director_result(db, project_id='project',
        user_id='owner', binding=binding, value=value)
    assert counts == {'done': 1, 'expected': 2}
