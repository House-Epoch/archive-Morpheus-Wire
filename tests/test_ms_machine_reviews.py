"""Real cloud-byte/SDK restoration, synthetic Storage and no provider transport."""
import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing import runtime as runtime_module
from pipeline.directing.media import prepare_image_director
from pipeline.directing.observer import prepare_observer
from pipeline.directing.paid import request_for
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_samples import VideoEvidenceLimits
from pipeline.production.board import FrameAcceptanceError, canonical
from pipeline.production.machine_reviews import MachineTakeReviews, frame_verdict
from tests.test_ms_director_media import LIMITS, args, fixture, pixels, setup_inputs
from tests.test_ms_director_runtime import setup_runtime
from tests.test_ms_frame_acceptance import setup_acceptance
from tests.test_ms_paid_director import route


def difference(observation, severity='warning'):
    return {'subject_id': 'prop_key', 'property': 'hand', 'expected': 'right',
        'observed': 'partly occluded', 'confidence': 0.6,
        'evidence_ids': [observation['evidence'][0]['evidence_id']], 'severity': severity}


async def saved_observer():
    db, cloud, _, prior, old_observation, task = await setup_inputs(size=(32, 24))
    task['CALL']['execution_mode'] = 'production'
    director = await prepare_image_director(**args(db, cloud, prior, old_observation, task))

    async def put(value, role='manifest'):
        return (await cloud.put(project_id='test-project', user_id=db.user,
            content=canonical(value), media_type='application/json', role=role)).reference()

    input_reference = await put(director.record())
    image = await cloud.put(project_id='test-project', user_id=db.user, content=pixels('green', (32, 24)),
        media_type='image/png', role='frame')
    limits = VideoEvidenceLimits(LIMITS)
    prepared = await prepare_observer(cloud=cloud, project_id='test-project', user_id=db.user,
        director_input_reference=input_reference, artifact_reference=image.reference(),
        observation_id='observed-target', limits=limits)
    observer_input = await put(prepared.record())
    request = request_for(prepared, observer_input, route())
    observation = fixture('observation')
    observation.update(observation_id='observed-target', artifact_id=image.artifact_id,
        intent_id='frame_0002', context_manifest_id=task['CALL']['context_manifest']['context_manifest_id'],
        recommendation='review', uncertainties=['The decorative grain is unclear.'])
    observation['evidence'][0]['artifact_id'] = image.artifact_id
    observation['evidence'].append({**deepcopy(observation['evidence'][0]),
        'evidence_id': 'source-comparison', 'artifact_id': prior.artifact_id, 'timestamp_ms': None})
    observation['differences'] = [difference(observation)]
    observation_reference = await put(observation, 'observation')
    identity = {'project_id': 'test-project', 'user_id': db.user, 'run_id': str(uuid4())}
    attempt = {'id': str(uuid4()), 'run_id': identity['run_id'], 'category': 'agent',
        'status': 'complete', 'outcome': 'delivered', 'artifact_id': observation_reference['artifact_id'],
        'input_manifest': await put(request.record), 'request_digest': request.record['request_digest'],
        'revision_stamp': request.record['revision_stamp'], 'target_id': request.record['target_id'],
        'tariff_snapshot': route().tariff.reservation_snapshot(route().maximum_quantities())}
    candidate = {'format': 'ms.director_review/v1', 'stage': 'frames', 'target_id': 'frame_0002',
        'revision_stamp': request.record['revision_stamp'], 'artifact_reference': image.reference(),
        'observation_reference': observation_reference, 'acceptance': {
            'frame_id': 'frame_0002', 'expected_revision_stamp': request.record['revision_stamp'],
            'observer_attempt_id': attempt['id'], 'input_reference': input_reference,
            'artifact_reference': image.reference(), 'observation_reference': observation_reference}}
    selection = db.select_rows

    async def select_rows(table, *, filters, columns=None):
        if table == 'morpheuswire_production_attempts':
            assert filters['run_id'] == 'eq.' + identity['run_id']
            assert filters['id'] == 'eq.' + attempt['id']
            return [deepcopy(attempt)]
        return await selection(table, filters=filters, columns=columns)

    db.select_rows = select_rows

    async def rpc(name, params):
        assert name == 'morpheuswire_record_machine_take_verdict'
        return {'id': params['p_verdict_id'], 'verdict': json.loads(params['p_verdict_canonical']),
            'verdict_reference': params['p_verdict_reference']}

    db.rpc = AsyncMock(side_effect=rpc)
    options = {**identity, 'candidate_reference': await put(candidate), 'job_id': str(uuid4()),
        'fence_token': str(uuid4()), 'fence_version': 1}
    return db, cloud, limits, put, options, candidate, observation, attempt


@pytest.mark.asyncio
async def test_cold_machine_review_reuses_exact_paid_source_citations_and_retains_nonblocking_details():
    db, cloud, limits, _, options, _, observation, _ = await saved_observer()
    first = await MachineTakeReviews(db, limits=limits, namespace=cloud.namespace).frame(**options)
    second = await MachineTakeReviews(db, limits=limits, namespace=cloud.namespace).frame(**options)
    assert second == first
    assert first['verdict']['decision'] == 'accept'
    assert first['verdict']['reviewer_user_id'] is None and first['verdict']['actor'] == 'machine'
    assert first['verdict']['retained_differences'] == observation['differences']
    assert first['verdict']['retained_uncertainties'] == observation['uncertainties']
    assert {call.args[0] for call in db.rpc.await_args_list} == {'morpheuswire_record_machine_take_verdict'}


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['unsettled', 'wrong_output', 'unseen_citation', 'wrong_input'])
async def test_invalid_paid_observation_cannot_record_machine_authority(failure):
    db, cloud, limits, put, options, candidate, observation, attempt = await saved_observer()
    if failure == 'unsettled':
        attempt['status'] = 'submitted'
    elif failure == 'wrong_output':
        attempt['artifact_id'] = 'another-observation'
    elif failure == 'wrong_input':
        candidate['acceptance']['input_reference'] = {'artifact_id': 'another-direction'}
    else:
        observation['evidence'][1]['artifact_id'] = 'unseen-source'
        ref = await put(observation, 'observation')
        candidate['observation_reference'] = candidate['acceptance']['observation_reference'] = ref
        attempt['artifact_id'] = ref['artifact_id']
    options['candidate_reference'] = await put(candidate)
    with pytest.raises(DirectorInputError):
        await MachineTakeReviews(db, limits=limits, namespace=cloud.namespace).frame(**options)
    db.rpc.assert_not_awaited()


@pytest.mark.asyncio
async def test_automatic_board_accepts_retained_warnings_but_never_blocking_or_unbound_verdict():
    _, board, options, put, _, observation, state, *_ = await setup_acceptance()
    state['lane']['review_policy'] = 'automatic_clear'
    observation.update(recommendation='review', uncertainties=['A nonessential surface is occluded.'])
    observation['differences'] = [difference(observation)]
    options.update(review_mode='automatic', observation_reference=await put(observation))
    candidate = {'format': 'ms.director_review/v1', 'stage': 'frames', 'target_id': options['frame_id'],
        'revision_stamp': options['expected_revision_stamp'], 'artifact_reference': options['artifact_reference'],
        'observation_reference': options['observation_reference'], 'acceptance': deepcopy(options)}
    verdict = frame_verdict(**{key: options[key] for key in ('project_id', 'user_id', 'run_id')},
        candidate_reference=await put(candidate, 'manifest'), candidate=candidate, observation=observation)
    options['machine_verdict_reference'] = await put(verdict)
    result = await board.commit(**options)
    assert result['p_record']['review']['reviewer_user_id'] is None
    assert result['p_record']['review']['machine_verdict_reference'] == options['machine_verdict_reference']
    verdict['observer_attempt_id'] = str(uuid4())
    options['machine_verdict_reference'] = await put(verdict)
    with pytest.raises(FrameAcceptanceError, match='Machine verdict'):
        await board.commit(**options)
    observation['differences'][0]['severity'] = 'blocking'
    options['observation_reference'] = await put(observation)
    with pytest.raises(FrameAcceptanceError, match='Blocking differences'):
        await board.commit(**options)


@pytest.mark.asyncio
@pytest.mark.parametrize('decision', ['accept', 'repair'])
async def test_saved_pending_frame_automatic_path_has_no_paid_dispatch_and_stable_repair_identity(decision):
    runtime, row, _, state = setup_runtime()
    runtime.context['review_policy'] = 'automatic_clear'
    runtime.put = AsyncMock(return_value={'artifact_id': 'blocked-diagnostic'})
    verdict_id = str(uuid4())
    runtime.machine_reviews = type('Reviews', (), {'frame': AsyncMock(return_value={
        'id': verdict_id, 'verdict': {'decision': decision, 'reason': 'Exact saved machine evidence'},
        'verdict_reference': {'artifact_id': 'machine-verdict'}})})()
    runtime.director = AsyncMock()
    runtime.observer = AsyncMock()
    runtime.media = AsyncMock()
    original = runtime.id('frame-1', 'render', state['revision_stamp'])
    assert await runtime._review('frames', state) is None
    if decision == 'accept':
        assert runtime.board.commit.await_args.kwargs['review_mode'] == 'automatic'
        assert runtime.board.commit.await_args.kwargs['machine_verdict_reference'] == {'artifact_id': 'machine-verdict'}
        assert runtime.repair is None
    else:
        replacement = runtime.id('frame-1', 'render', state['revision_stamp'])
        assert replacement != original and runtime.repair['actor'] == 'machine'
        assert await runtime._review('frames', state) is None
        assert runtime.id('frame-1', 'render', state['revision_stamp']) == replacement
        runtime.board.commit.assert_not_awaited()
        runtime.context['plan'] = {
            'budget_revision': 'legacy-1', 'tariff_revision': 'tariff-1', 'repair_hold_micro_usd': 0,
        }
        assert (await runtime._review('frames', state))['status'] == 'needs_input'
    assert row['decision'] == 'pending' and row['reviewer_user_id'] is None
    assert not runtime.director.mock_calls and not runtime.observer.mock_calls and not runtime.media.mock_calls
    runtime._ensure_observer_affordability.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('decision', ['accept', 'repair'])
async def test_fresh_scene_opening_generates_observes_then_records_machine_decision(monkeypatch, tmp_path, decision):
    """Real lane sequencing; transports and database decisions are synthetic."""
    runtime, _, _, _ = setup_runtime()
    stamp = {'board_revision': 'board-1'}
    state = {'lane': {'coverage_reference': {'artifact_id': 'coverage'}}, 'revision_stamp': stamp,
        'slots': [{'frame_id': 'frame-1', 'scene_id': 'first-scene', 'accepted_take_id': None}]}
    runtime.context.update(refs={'coverage': {'artifact_id': 'coverage'}},
        usage_job_id=str(uuid4()), review_policy='automatic_clear')
    runtime.config = {'image': {'tariff': {}}}
    runtime.board = SimpleNamespace(snapshot=AsyncMock(return_value=state), commit=AsyncMock())
    runtime.runs.reviews.return_value = []
    runtime.runs.publish_review = AsyncMock()
    runtime._prepare_target = AsyncMock(return_value=SimpleNamespace(record=lambda: {'input': 'full context'}))
    runtime._attempt_exists = AsyncMock(return_value=False)
    runtime.client = SimpleNamespace(select_rows=AsyncMock(return_value=[]))
    saved = {'coverage': {'frame_intents': [{'frame_id': 'frame-1'}]},
        'direction': {'result': {'operation': 'generate'}},
        'observation': {'recommendation': 'review', 'differences': ['retained'], 'uncertainties': ['retained']}}

    async def put(value):
        key = str(uuid4())
        saved[key] = deepcopy(value)
        return {'artifact_id': key}

    async def read(reference, role):
        return deepcopy(saved[reference['artifact_id']])

    runtime.put, runtime.read = put, read
    runtime.cloud, runtime.limits, runtime.project_dir = object(), object(), tmp_path
    director = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value={
        'status': 'direction_ready', 'output_reference': {'artifact_id': 'direction'}}))
    renderer = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value={
        'status': 'delivered', 'output_reference': {'artifact_id': 'paid-image'}}))
    runtime.directors, runtime.renderers = {'frames': director}, {'frames': renderer}
    runtime.observer = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value={
        'status': 'observation_ready', 'output_reference': {'artifact_id': 'observation'}}))
    runtime.machine_reviews = SimpleNamespace(frame=AsyncMock(return_value={
        'id': str(uuid4()), 'verdict_reference': {'artifact_id': 'verdict'},
        'verdict': {'decision': decision, 'reason': 'Exact saved findings'}}))
    monkeypatch.setattr('pipeline.directing.visual_capacity.check_runtime_look_capacity', AsyncMock())
    monkeypatch.setattr(runtime_module, 'preflight_still_observer_capacity', lambda _, **__: None)
    monkeypatch.setattr(runtime_module, 'compile_image_direction', AsyncMock(return_value={'request_digest': 'a'*64}))
    monkeypatch.setattr(runtime_module, 'director_route', lambda _: object())
    monkeypatch.setattr(runtime_module, 'tariff', lambda _: object())
    monkeypatch.setattr(runtime_module, 'prepare_observer', AsyncMock(return_value=SimpleNamespace(record=lambda: {'observer': 'full'})))
    result = await runtime.execute_lane('frames')
    assert result['status'] == ('accepted' if decision == 'accept' else 'repair_ready')
    assert result['completed'] == (1 if decision == 'accept' else 0)
    for service in (director, renderer, runtime.observer):
        service.reserve.assert_awaited_once()
        service.execute.assert_awaited_once()
    candidate_ref = runtime.runs.publish_review.await_args.kwargs['candidate_reference']
    assert runtime.machine_reviews.frame.await_args.kwargs['candidate_reference'] == candidate_ref
    candidate = saved[candidate_ref['artifact_id']]
    assert candidate['observation_reference'] == {'artifact_id': 'observation'}
    assert candidate['artifact_reference'] == {'artifact_id': 'paid-image'}
    assert candidate['acceptance']['predecessor_take_id'] is None
    if decision == 'accept':
        assert runtime.board.commit.await_args.kwargs['review_mode'] == 'automatic'
    else:
        runtime.board.commit.assert_not_awaited()
        assert runtime.repair['candidate'] == candidate


@pytest.mark.asyncio
async def test_historical_frame_director_restores_saved_input_before_new_rolling_context(monkeypatch):
    from tests.test_ms_still_observer_capacity import lane_runtime, prepared_context

    _, _, _, prepared, limits = await prepared_context(1)
    runtime = lane_runtime(prepared, limits)
    runtime.context['review_policy'] = 'automatic_clear'
    del runtime._restore_frame_director_input
    runtime.attempt_id = AsyncMock(return_value='director')
    runtime._attempt_exists = AsyncMock(return_value=True)
    runtime._attempt_is_reserved = AsyncMock(return_value=False)
    runtime._stored_request = AsyncMock(return_value={'input_reference': {'artifact_id': 'historical-input'}})
    runtime.directors['frames'].restore_input = AsyncMock(return_value=prepared)
    assert (await runtime.execute_lane('frames'))['status'] == 'awaiting_provider'
    runtime._prepare_target.assert_not_awaited()
    runtime.directors['frames'].restore_input.assert_awaited_once_with(
        project_id=runtime.identity['project_id'], user_id=runtime.identity['user_id'],
        input_reference={'artifact_id': 'historical-input'})
    runtime.directors['frames'].reserve.assert_not_awaited()
    runtime._ensure_observer_affordability.assert_not_awaited()


@pytest.mark.asyncio
async def test_runtime_sends_exact_rolling_board_all_originals_and_full_source_to_context_builder(monkeypatch):
    from tests.test_ms_rolling_frame_board import history

    source_runtime, state, target, cloud, _, first, second = await history(monkeypatch)
    runtime, _, _, _ = setup_runtime()
    runtime.identity = source_runtime.identity
    runtime.board, runtime.cloud = source_runtime.board, cloud
    runtime.put, runtime.read = source_runtime.put, source_runtime.read
    runtime.limits = VideoEvidenceLimits(LIMITS)
    runtime.context = {**runtime.identity, 'review_policy': 'automatic_clear', 'plan': {},
        'refs': dict(source_runtime.context['refs'])}

    async def put(value, role):
        return (await cloud.put(project_id=runtime.identity['project_id'], user_id=runtime.identity['user_id'],
            content=canonical(value), media_type='application/json', role=role)).reference()

    full_text = 'Every original source event, dialogue and state remains available.\nNo source line is removed.'
    graph = {'all_events': ['event_one', 'event_two'], 'authored_facts': ['cast_tag', 'state_tag']}
    runtime.context['refs'].update(source=await put({'text': full_text, 'grid': ['line1','line2'], 'source_sha256': 'a'*64}, 'source'),
        graph=await put(graph, 'graph'), looks={target['scene_id']: await put(fixture('look-snapshot'), 'look')})
    runtime._catalog_inputs = AsyncMock(return_value=[])
    runtime._image_options = list
    projected = AsyncMock(return_value={'result': {'context_manifest': {'complete': True}, 'story_slice': {'text': full_text}}})
    monkeypatch.setattr(runtime_module, 'contract_call', projected)
    prepare = AsyncMock(return_value=object())
    monkeypatch.setattr(runtime_module, 'prepare_image_director', prepare)
    assert await runtime._prepare_target('frames', target, state, 2) is prepare.return_value
    args = prepare.await_args.kwargs
    task = args['task']
    assert task['BOARDS']['rolling_scene']['panel_order'] == ['frame_0002','frame_0003']
    assert task['BOARDS']['context_reference']
    assert {row.reference['artifact_id'] for row in args['selections'][:2]} == {first.artifact_id, second.artifact_id}
    assert len(args['selections']) == 3 and args['selections'][-1].allowed_reference_roles == ()
    assert len(args['observation_references']) == 2  # Immediate predecessor is not duplicated.
    context = projected.await_args.args[0]['context']
    assert context['source_text'] == full_text and context['projected_graph'] == graph
    assert len(context['runtime_context']['observations']) == 2
    assert set(context['runtime_context']['prior_accepted_artifact_ids']) == {first.artifact_id, second.artifact_id}
    assert task['STORY_SLICE']['text'] == full_text
