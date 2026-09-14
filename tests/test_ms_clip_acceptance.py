"""Synthetic cloud byte/SDK boundaries; no paid quality or live DB claims."""
from copy import deepcopy
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing.video_media import prepare_video_director
from pipeline.directing.video_routes import (
    compile_video_request,
    video_operation_options,
)
from pipeline.production.clips import ClipAcceptance, ClipAcceptanceError
from tests.test_ms_director_media import fixture, pixels
from tests.test_ms_video_media import LIMITS, setup


async def setup_acceptance(monkeypatch):
    db, cloud, _, frames, frame, _, inputs, put = await setup(monkeypatch)
    frame_take = str(uuid4())
    frames['slots'][0]['accepted_take_id'] = frame_take
    frames['slots'][0]['acceptance']['id'] = frame_take
    task = inputs['task']
    intent = task['TARGET_CLIP']['intent']
    context = task['CALL']['context_manifest']
    profile_id = 'xai_i2v_480p_native_v2'
    task['EXECUTION']['operation_options'] = video_operation_options(evidence={profile_id: {
        'account_access': True, 'budget_authorized': True, 'transport_canary_passed': True,
        'tariff_revision': 'test_tariff', 'capability_revision': context['revision']['capability_revision']}})
    task['CALL']['reference_binding_ids'] = ['opening']
    prepared = await prepare_video_director(**inputs)
    input_artifact = await put(prepared.record(), 'manifest')
    lane_artifact = await put({'format': 'morpheus.clip_lane/v1', 'clip_intents': [intent]}, 'intent')
    direction = fixture('video-direction')
    direction.update(decision_id=task['CALL']['decision_id'], revision=context['revision'],
        context_manifest_id=context['context_manifest_id'])
    direction['references'] = deepcopy(intent['base_design']['references'])
    decision = {'format': 'ms.video-tools/2.0.0', 'selection': {
        'route_id': 'xai.image_to_video.v2', 'request_profile_id': profile_id,
        'visual_input_mode': 'single_frame', 'board_artifact_id': None,
        'visual_guidance': 'Use the accepted opening still as the visual composition source.'},
        'envelope': {'schema_version': '1.0.0', 'agent_role': 'video_director',
            'context_id': context['context_manifest_id'], 'status': 'ready', 'result': direction,
            'missing_ids': [], 'errors': [], 'decision_summary': direction['decision_summary']}}
    direction_artifact = await put(decision, 'observation')
    request = compile_video_request(request_profile_id=profile_id, prompt='Recognition registers.',
        references=[{'artifact_id': frame.artifact_id, 'role': 'opening_anchor', 'sha256': frame.sha256,
            'media_type': 'image/png', 'uri': 'https://storage.example/frame.png'}],
        selected_frame_ids=direction['selected_frame_ids'], target_duration_ms=5000,
        expected_artifact_ids=[frame.artifact_id], branch_revision=context['revision'], visual_input_mode='single_frame')
    request_artifact = await put(request, 'manifest')
    video = await put(b'Synthetic clip byte identity; decoder intercepted.', 'clip', 'video/mp4')
    sample = await put(pixels('green'), 'video_sample', 'image/png')
    measured = {'duration_ms': 5000, 'width': 64, 'height': 48, 'has_audio_stream': True}
    monkeypatch.setattr('pipeline.production.clips._decode', lambda *args: (deepcopy(measured), []))
    evidence = {'format': 'morpheus.video_samples/v1', 'source': video.reference(), 'clip_id': intent['clip_id'],
        'measured_media': measured, 'samples': [{'timestamp_ms': 1000, 'artifact': sample.reference()}],
        'audio_inspected': False, 'limitations': ['Samples do not prove intervening action or audio.']}
    evidence_artifact = await put(evidence, 'manifest')
    observation = fixture('observation')
    observation.update(artifact_id=video.artifact_id, intent_id=intent['clip_id'],
        context_manifest_id=context['context_manifest_id'], modality='sampled_video',
        uncertainties=['Discrete samples do not establish the complete performance or audio.'])
    observation['evidence'][0].update(artifact_id=video.artifact_id, timestamp_ms=1000)
    observation_artifact = await put(observation, 'observation')
    director_attempt, observer_attempt = str(uuid4()), str(uuid4())
    director_request = await put({'input_reference': input_artifact.reference()}, 'manifest')
    observer_request = await put({'observation_evidence_reference': evidence_artifact.reference()}, 'manifest')
    attempts = {director_attempt: {'input_manifest': director_request.reference()},
        observer_attempt: {'input_manifest': observer_request.reference()}}
    history = {}
    db.media_contract_proofs = {}
    original_select = db.select_rows
    async def select_rows(table, *, filters, columns=None):
        if table == 'morpheuswire_media_contract_checks':
            row = db.media_contract_proofs.get(filters['attempt_id'][3:])
            return [row] if row else []
        if table == 'morpheuswire_production_clip_acceptances':
            row = history.get(filters['id'][3:]); return [row] if row else []
        if table == 'morpheuswire_production_attempts':
            row = attempts.get(filters['id'][3:]); return [row] if row else []
        return await original_select(table, filters=filters, columns=columns)
    db.select_rows = select_rows
    state = {'run_id': frames['run_id'], 'project_id': 'test-project', 'revision_stamp': context['revision'],
        'lane': {'intent_reference': lane_artifact.reference()}, 'slots': [{'clip_id': intent['clip_id'], 'accepted_take_id': None}]}
    async def rpc(name, params):
        return deepcopy(state) if name == 'morpheuswire_production_clip_snapshot' else deepcopy(params)
    db.rpc = AsyncMock(side_effect=rpc)
    service = ClipAcceptance(db, namespace=cloud.namespace, limits=LIMITS)
    options = dict(project_id='test-project', user_id=db.user, run_id=frames['run_id'], acceptance_id=str(uuid4()),
        clip_id=intent['clip_id'], expected_revision_stamp=context['revision'], board_revision='next_board',
        predecessor_take_id=None, input_reference=input_artifact.reference(), direction_reference=direction_artifact.reference(),
        request_reference=request_artifact.reference(), artifact_reference=video.reference(),
        observation_reference=observation_artifact.reference(), observation_evidence_reference=evidence_artifact.reference(),
        director_attempt_id=director_attempt, video_attempt_id=str(uuid4()), observer_attempt_id=observer_attempt,
        delivered_start_ms=0, delivered_end_ms=5000, review_mode='human', review_reason='Synthetic explicit user review',
        job_id=str(uuid4()), fence_token=str(uuid4()), fence_version=1)
    diagnostic = await put({'format': 'ms.media_contract_diagnostic/v1', 'request_digest': request['request_digest'],
        'output_reference': video.reference(), 'contract_warnings': []}, 'observation')
    db.media_contract_proofs[options['video_attempt_id']] = {'attempt_id': options['video_attempt_id'],
        'run_id': frames['run_id'], 'request_digest': request['request_digest'], 'output_reference': video.reference(),
        'diagnostic_reference': diagnostic.reference(), 'contract_warnings': []}
    return db, service, options, put, observation, evidence, attempts, history, frames, state


@pytest.mark.asyncio
async def test_clip_acceptance_binds_exact_cloud_inputs_frame_takes_and_delivery(monkeypatch):
    db, service, options, *_ = await setup_acceptance(monkeypatch)
    result = await service.commit(**options)
    record = result['p_record']
    assert record['artifact'] == options['artifact_reference']
    assert record['request'] == options['request_reference']
    assert record['observation_evidence'] == options['observation_evidence_reference']
    assert record['review']['reviewer_user_id'] == db.user
    assert record['delivery'] == {'start_ms': 0, 'end_ms': 5000}
    assert record['frame_takes'][0]['frame_id'] == 'frame_0002'
    assert record['observation_coverage']['audio_inspected'] is False


@pytest.mark.asyncio
async def test_automatic_clear_commits_measured_samples_without_paid_observer_or_machine_gate(monkeypatch):
    db, service, options, put, observation, _, _, _, _, state = await setup_acceptance(monkeypatch)
    with pytest.raises(ClipAcceptanceError, match='automatic_clear policy'):
        await service.commit(**{**options, 'review_mode': 'automatic'})
    state['lane']['review_policy'] = 'automatic_clear'
    db.clip_snapshot['lane']['review_policy'] = 'automatic_clear'
    result = await service.commit(**{**options, 'review_mode': 'automatic',
        'review_reason': 'Authorized automatic clear clip.', 'observer_attempt_id': None})
    record = result['p_record']
    assert record['observer_attempt_id'] is None
    assert 'observer_request' not in record
    assert 'full_av_observation' not in record['observation_coverage']
    assert record['delivery'] == {'start_ms': 0, 'end_ms': 5000}
    observation['modality'] = 'video'
    ref = await put(observation, 'observation')
    with pytest.raises(ClipAcceptanceError, match='complete temporal or audio'):
        await service.commit(**{**options, 'observation_reference': ref.reference()})


@pytest.mark.asyncio
async def test_observer_attempt_cannot_borrow_another_input_manifest(monkeypatch):
    _, service, options, put, _, _, attempts, *_ = await setup_acceptance(monkeypatch)
    wrong = await put({'observation_evidence_reference': options['input_reference']}, 'manifest')
    attempts[options['observer_attempt_id']]['input_manifest'] = wrong.reference()
    with pytest.raises(ClipAcceptanceError, match='observer attempt observed different'):
        await service.commit(**options)


@pytest.mark.asyncio
async def test_delivery_mapping_cannot_hide_trim_or_extend_source(monkeypatch):
    _, service, options, *_ = await setup_acceptance(monkeypatch)
    with pytest.raises(ClipAcceptanceError, match='compiled timeline'):
        await service.commit(**{**options, 'delivered_start_ms': 1000})


@pytest.mark.asyncio
async def test_acceptance_replay_uses_immutable_history_after_board_advanced(monkeypatch):
    _, service, options, _, _, _, _, history, frames, _ = await setup_acceptance(monkeypatch)
    first = await service.commit(**options)
    history[options['acceptance_id']] = {'record': first['p_record']}
    frames['revision_stamp']['board_revision'] = 'already_advanced'
    assert await service.commit(**options) == first
    with pytest.raises(ClipAcceptanceError, match='different evidence'):
        await service.commit(**{**options, 'review_reason': 'changed review'})


@pytest.mark.asyncio
async def test_human_video_approval_cannot_bypass_exact_media_contract_warning(monkeypatch):
    db, service, options, put, *_ = await setup_acceptance(monkeypatch)
    proof = db.media_contract_proofs[options['video_attempt_id']]
    warnings = [{'code': 'provider_output_contract_mismatch'}]
    diagnostic = await put({'format': 'ms.media_contract_diagnostic/v1', 'request_digest': proof['request_digest'],
        'output_reference': proof['output_reference'], 'contract_warnings': warnings}, 'observation')
    proof.update(diagnostic_reference=diagnostic.reference(), contract_warnings=warnings)
    with pytest.raises(ClipAcceptanceError, match='contract warnings'):
        await service.commit(**options)
    assert all(call.args[0] != 'morpheuswire_commit_clip_acceptance' for call in db.rpc.await_args_list)


@pytest.mark.asyncio
async def test_native_video_frame_rounding_delivers_full_measured_output_within_exact_allowance(monkeypatch):
    _, service, options, put, _, evidence, attempts, *_ = await setup_acceptance(monkeypatch)
    request = await service._json(options['project_id'], options['user_id'], options['request_reference'], 'manifest')
    assert request['timing']['target_duration_ms'] == 5000
    assert request['payload']['duration'] == 5
    evidence['measured_media']['duration_ms'] = 5042
    source = await put(evidence, 'manifest')
    observer_input = await put({'observation_evidence_reference': source.reference()}, 'manifest')
    attempts[options['observer_attempt_id']]['input_manifest'] = observer_input.reference()
    options.update(observation_evidence_reference=source.reference(), delivered_end_ms=5042)
    accepted = (await service.commit(**options))['p_record']
    assert accepted['delivery'] == {'start_ms': 0, 'end_ms': 5042}
    assert accepted['timing']['target_duration_ms'] == 5000
    assert accepted['timing']['generated_duration_ms'] == 5042
    assert accepted['timing']['returned_duration_ms'] == 5042
    with pytest.raises(ClipAcceptanceError, match='explicit request timeline'):
        await service.commit(**{**options, 'delivered_end_ms': 5000})
    evidence['measured_media']['duration_ms'] = 5043
    with pytest.raises(ClipAcceptanceError, match='output timing policy'):
        await service.commit(**{**options, 'delivered_end_ms': 5043})
