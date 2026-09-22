"""Cloud-boundary regressions; doubles do not establish live provider quality."""
import asyncio
import base64
import json
import shutil
import subprocess
from copy import deepcopy
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing.media import DirectorMediaLimits, ImageSelection
from pipeline.directing.paid import request_for
from pipeline.directing.director_cache import image_parts
from pipeline.directing.prompts import VIDEO_SPEC, DirectorInputError
from pipeline.directing.video_compile import compile_video_direction
from pipeline.directing.video_media import (
    prepare_video_director,
    restore_video_director,
)
from pipeline.directing.video_routes import VideoProfileError
from pipeline.directing.video_samples import (
    VideoEvidenceLimits,
    derive_video_samples,
    video_observer_sample_timestamps,
)
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import ProductionBoard, canonical, digest
from pipeline.production.clips import ClipAcceptance
from pipeline.production.visual_board import build_visual_board
from tests.test_ms_cloud_artifacts import StorageDouble
from tests.test_ms_director_media import fixture, pixels
from tests.test_ms_paid_director import route
from tests.test_ms_video_director_release import video_task

LIMITS = VideoEvidenceLimits(DirectorMediaLimits(12, 2_000_000, 8_000_000, 2_000_000))


async def setup(monkeypatch):
    db = StorageDouble()
    cloud = CloudArtifacts(db, namespace='test-video')

    async def put(value, role, mime='application/json'):
        return await cloud.put(project_id='test-project', user_id=db.user, content=value if isinstance(value, bytes) else canonical(value),
                               media_type=mime, role=role)

    frame = await put(pixels('red', (64, 48)), 'frame', 'image/png')
    intent = fixture('frame-intent')
    frame_direction = fixture('frame-direction')
    frame_direction['intent_sha256'] = digest(intent)
    direction_ref = await put({'agent_role': 'image_director', 'status': 'ready', 'result': frame_direction}, 'observation')
    coverage = fixture('coverage-plan')
    coverage['frame_intents'] = [intent]
    coverage_ref = await put(coverage, 'intent')
    catalog = fixture('catalog')
    catalog['project_id'] = 'test-project'
    for entry in catalog['entries']:
        for variant in entry['variants']:
            for asset in variant['assets']:
                asset['artifact'] = frame.reference()
    catalog_ref = await put(catalog, 'catalog')
    context = fixture('context')
    snapshot = {'project_id': 'test-project', 'run_id': str(uuid4()), 'revision_stamp': deepcopy(context['revision']),
        'lane': {'coverage_reference': coverage_ref.reference()},
        'slots': [{'frame_id': intent['frame_id'], 'accepted_take_id': 'take-1',
                   'acceptance': {'id': 'take-1', 'record': {'artifact': frame.reference(), 'direction': direction_ref.reference()}}}]}
    monkeypatch.setattr(ProductionBoard, 'snapshot', AsyncMock(side_effect=lambda **_: deepcopy(snapshot)))
    board = ProductionBoard(db, namespace=cloud.namespace, limits=LIMITS.images)
    task = video_task()
    clip_intent = fixture('clip-intent')
    clip_intent['base_design']['references'][0]['artifact_id'] = frame.artifact_id
    context.update(target_id=clip_intent['clip_id'], context_manifest_id='context_clip_1',
                   prior_accepted_artifact_ids=[], observation_ids=[], required_ids=[clip_intent['clip_id']],
                   loaded_ids=[clip_intent['clip_id']])
    task['CALL']['context_manifest'] = context
    task['PROJECT'] = {'project_id': 'test-project', 'production_run_id': snapshot['run_id']}
    look = await put(fixture('look-snapshot'), 'look')
    task['LOOK'] = {'reference': look.reference()}
    task['CATALOG'] = {'reference': catalog_ref.reference()}
    task['TARGET_CLIP'] = {'intent': clip_intent, 'intent_sha256': digest(clip_intent)}
    clip_lane = await put({'format': 'morpheus.clip_lane/v1', 'clip_intents': [clip_intent]}, 'intent')
    db.clip_snapshot = {'project_id': 'test-project', 'run_id': snapshot['run_id'],
        'revision_stamp': deepcopy(snapshot['revision_stamp']), 'lane': {'intent_reference': clip_lane.reference()},
        'slots': [{'clip_id': clip_intent['clip_id'], 'accepted_take_id': None, 'acceptance': None}]}
    monkeypatch.setattr(ClipAcceptance, 'snapshot', AsyncMock(side_effect=lambda **_: deepcopy(db.clip_snapshot)))
    options = {'cloud': cloud, 'project_id': 'test-project', 'user_id': db.user, 'task': task,
        'selections': [ImageSelection(frame.reference(), (intent['frame_id'],), ('opening_anchor', 'action_beat'))],
        'required_visual_artifact_ids': [frame.artifact_id], 'limits': LIMITS}
    return db, cloud, board, snapshot, frame, catalog_ref, options, put


@pytest.mark.asyncio
@pytest.mark.parametrize('columns', [None, 1])
async def test_board_uses_exact_accepted_pixels_and_keeps_full_roll_call(monkeypatch, columns):
    db, cloud, board, snapshot, frame, catalog, _, _ = await setup(monkeypatch)
    options = dict(board=board, project_id='test-project', user_id=db.user, run_id=snapshot['run_id'],  # noqa: C408 - readable named test configuration
        expected_revision=snapshot['revision_stamp'], frame_ids=['frame_0002'], catalog_reference=catalog.reference(),
        purpose='provider_guidance', columns=columns, cell_width=160, cell_height=90)
    first = await build_visual_board(**options)
    again = await build_visual_board(**options)
    assert first == again
    cell = first['board']['cells'][0]
    assert cell['source_artifact_id'] == frame.artifact_id and cell['source_sha256'] == frame.sha256
    assert cell['frame_id'] == 'frame_0002' and cell['acceptance_id'] == 'take-1'
    assert cell['chr_ids'] == ['chr_0002'] and 'cast_mara' in cell['entity_ids']
    _, raw = await cloud.read(project_id='test-project', user_id=db.user, artifact_id=first['provenance']['artifact_id'])
    assert len(json.loads(raw)['roll_call']) == len(fixture('catalog')['entries'])
    with pytest.raises(DirectorInputError, match='geometry is not usable'):
        await build_visual_board(**(options | {'columns': 2}))
    snapshot['slots'][0]['accepted_take_id'] = None
    with pytest.raises(DirectorInputError, match='accepted authored frame'):
        await build_visual_board(**options)


@pytest.mark.asyncio
async def test_video_preparation_attaches_clean_pixels_and_restores_from_cloud(monkeypatch):
    db, cloud, _, _, frame, _, options, put = await setup(monkeypatch)
    prepared = await prepare_video_director(**options)
    task = json.loads(prepared.assembled.task_json)
    assert task['MEDIA']['artifacts'][0]['accepted'] is True
    actual = image_parts(prepared.messages()[1]['content'])[0]['image_url']['url']
    assert base64.b64decode(actual.split(',', 1)[1]) == pixels('red', (64, 48))
    assert frame.artifact_id in prepared.required_visual_artifact_ids
    ref = await put(prepared.record(), 'manifest')
    restored = await restore_video_director(cloud=CloudArtifacts(db, namespace=cloud.namespace), project_id='test-project',
        user_id=db.user, input_reference=ref.reference(), limits=LIMITS)
    assert restored.record() == prepared.record()
    assert 'data:image' not in json.dumps(prepared.record())


@pytest.mark.asyncio
async def test_video_restore_keeps_recorded_instruction_when_only_prompt_markdown_drifted(monkeypatch):
    db, cloud, _, _, _, _, options, put = await setup(monkeypatch)
    prepared = await prepare_video_director(**options)
    record = prepared.record()
    record.update(instruction='Recorded instruction from the reserved prompt release.',
        instruction_sha256='1' * 64, input_digest='2' * 64)
    ref = await put(record, 'manifest')
    restored = await restore_video_director(cloud=CloudArtifacts(db, namespace=cloud.namespace),
        project_id='test-project', user_id=db.user, input_reference=ref.reference(), limits=LIMITS)
    assert restored.record() == record


@pytest.mark.asyncio
async def test_unaccepted_or_changed_frame_blocks_before_director_spend(monkeypatch):
    _, _, _, snapshot, _, _, options, _ = await setup(monkeypatch)
    snapshot['slots'][0]['accepted_take_id'] = None
    with pytest.raises(DirectorInputError, match='current accepted take'):
        await prepare_video_director(**options)
    snapshot['revision_stamp']['board_revision'] = 'new-board'
    with pytest.raises(DirectorInputError, match='production revision'):
        await prepare_video_director(**options)


@pytest.mark.asyncio
async def test_selected_board_requires_actual_pixels_and_current_cell_provenance(monkeypatch):
    db, _, board, snapshot, _, catalog, options, _ = await setup(monkeypatch)
    derived = await build_visual_board(board=board, project_id='test-project', user_id=db.user,
        run_id=snapshot['run_id'], expected_revision=snapshot['revision_stamp'], frame_ids=['frame_0002'],
        catalog_reference=catalog.reference(), purpose='provider_guidance', columns=1)
    options['board_provenance_references'] = [derived['provenance']]
    with pytest.raises(DirectorInputError, match='Board pixels are missing'):
        await prepare_video_director(**options)
    ref = {key: derived['board'][key] for key in ('artifact_id', 'sha256', 'media_type', 'durable_uri')}
    options['selections'].append(ImageSelection(ref, ('frame_0002',), ('storyboard',)))
    prepared = await prepare_video_director(**options)
    assert len(prepared.attachments) == 2
    assert json.loads(prepared.assembled.task_json)['BOARDS']['manifests'] == [derived['board']]


@pytest.mark.asyncio
@pytest.mark.parametrize('director_v2', [False, True])
async def test_temporal_samples_and_observation_are_paired_without_audio_claim(monkeypatch, director_v2):
    db, _, _, _, _, _, options, put = await setup(monkeypatch)
    clip = await put(b'only a byte identity test, decoder tested separately', 'clip', 'video/mp4')
    sample = await put(pixels('blue', (64, 48)), 'video_sample', 'image/png')
    record = {'format': 'morpheus.video_samples/v1', 'source': clip.reference(), 'clip_id': 'prior_clip',
        'representation': 'temporal_samples', 'audio_inspected': False, 'limitations': ['Samples cannot prove spoken audio'],
        'measured_media': {'duration_ms': 3000}, 'samples': [{'timestamp_ms': 2900, 'artifact': sample.reference()}]}
    sample_manifest = await put(record, 'manifest')
    observation = fixture('observation')
    observation.update(artifact_id=clip.artifact_id, intent_id='prior_clip', modality='sampled_video')
    observation['evidence'][0].update(artifact_id=clip.artifact_id, timestamp_ms=2900)
    if director_v2:
        from pipeline.directing.contract_version import DIRECTOR_V2
        from pipeline.directing.observed_state import FORMAT
        from pipeline.directing.prompts import SEMANTICS_RELEASE
        from pipeline.directing.reference_bindings import scheduler_bindings
        from pipeline.storyatom.contracts import contract_call
        task = options['task']
        intent = task['TARGET_CLIP']['intent']
        duration = intent['base_design']['target_duration_ms']
        intent.update(schema_version='2.0.0', director_contract_version=DIRECTOR_V2,
            negative_constraints=[], duration_authority={'mode': 'fixed', 'fixed_ms': duration,
                'minimum_ms': duration, 'maximum_ms': duration, 'locked_dialogue_ms': 0})
        intent['base_design']['director_contract_version'] = DIRECTOR_V2
        for binding in intent['base_design']['references']:
            binding['schema_version'] = '2.0.0'
        task['TARGET_CLIP']['intent_sha256'] = digest(intent)
        lane = await put({'format': 'morpheus.clip_lane/v2', 'director_contract_version': DIRECTOR_V2,
                          'clip_intents': [intent]}, 'intent')
        db.clip_snapshot['lane']['intent_reference'] = lane.reference()
        candidates = scheduler_bindings(options['selections'])
        task['CALL'].update(prompt_release=SEMANTICS_RELEASE, director_contract_version=DIRECTOR_V2,
            reference_candidates=candidates, reference_binding_ids=[row['binding_id'] for row in candidates])
        task['EXECUTION']['director_response_schema'] = (await contract_call(
            {'operation': 'schema', 'type': 'VideoToolDecisionV2'}))['result']
        observation['observed_state'] = {'format': FORMAT, 'kind': 'clip_ending',
            'characters': {}, 'props': {'key': {'location': {'value': None, 'certainty': 'uncertain',
                'evidence_artifact_ids': [clip.artifact_id]}}}, 'camera': {}, 'lighting': {}, 'continuity': {},
            'uncertainties': ['The key is hidden.'], 'do_not_assume': ['The character touched the key.'],
            'ending_evidence_artifact_ids': [clip.artifact_id]}
    obs = await put(observation, 'observation')
    db.clip_snapshot['slots'].insert(0, {'clip_id': 'prior_clip', 'accepted_take_id': 'accepted-prior',
        'acceptance': {'id': 'accepted-prior', 'record': {'artifact': clip.reference(), 'observation': obs.reference()}}})
    options['task']['CONTINUITY'] = {'previous_clip_artifact_id': clip.artifact_id,
                                   'previous_observation_id': observation['observation_id']}
    context = options['task']['CALL']['context_manifest']
    context.update(prior_accepted_artifact_ids=[clip.artifact_id], observation_ids=[observation['observation_id']])
    context['required_ids'] += [clip.artifact_id, observation['observation_id']]
    context['loaded_ids'] = context['required_ids'][:]
    options.update(video_sample_references=[sample_manifest.reference()], observation_references=[obs.reference()])
    if director_v2:
        options['task']['CONTINUITY']['accepted_predecessor_state'] = {
            'artifact': clip.reference(), 'observation_reference': obs.reference(),
            'state': deepcopy(observation['observed_state'])}
    prepared = await prepare_video_director(**options)
    media = json.loads(prepared.assembled.task_json)['MEDIA']['artifacts'][-1]
    assert media['representation'] == 'temporal_samples' and media['audio_inspected'] is False
    assert media['samples'][0]['timestamp_ms'] == 2900
    assert len(prepared.attachments) == 2
    if director_v2:
        ref = await put(prepared.record(), 'manifest')
        del prepared
        restored = await restore_video_director(cloud=CloudArtifacts(db, namespace='test-video'),
            project_id='test-project', user_id=db.user, input_reference=ref.reference(), limits=LIMITS)
        state = json.loads(restored.assembled.task_json)['CONTINUITY']['accepted_predecessor_state']['state']
        assert state == observation['observed_state']
        assert state['props']['key']['location']['value'] is None
        assert state['do_not_assume'] == ['The character touched the key.']
        options['task']['CONTINUITY']['accepted_predecessor_state']['state']['props']['key']['location'].update(
            value='on the desk', certainty='observed')
        with pytest.raises(DirectorInputError, match='exact accepted observation'):
            await prepare_video_director(**options)
    options['video_sample_references'] = []
    with pytest.raises(DirectorInputError):
        await prepare_video_director(**options)


@pytest.mark.asyncio
async def test_paid_video_request_keeps_its_v2_identity_and_selection_context(monkeypatch):
    _, _, _, _, _, _, options, _ = await setup(monkeypatch)
    options['task']['CALL']['execution_mode'] = 'production'
    prepared = await prepare_video_director(**options)
    request = request_for(prepared, {'artifact_id': 'input-test'}, route())
    assert request.record['format'] == 'morpheus.paid_video_director/v2'
    assert request.record['target_id'] == 'clip_0001:director'
    assert request.payload['input'][0]['content'] == prepared.assembled.instruction
    assert request.payload['stream'] and request.payload['truncation'] == 'disabled'


@pytest.mark.asyncio
async def test_invalid_video_decode_cannot_create_sample_evidence(monkeypatch):
    db, cloud, _, _, _, _, _, put = await setup(monkeypatch)
    clip = await put(b'not-mp4', 'clip', 'video/mp4')
    with pytest.raises(DirectorInputError, match='decoding failed'):
        await derive_video_samples(cloud=cloud, project_id='test-project', user_id=db.user,
            reference=clip.reference(), clip_id='clip_1', timestamps_ms=[0], limits=LIMITS)
    assert not any(row['metadata']['role'] == 'video_sample' for row in db.rows.values())


@pytest.mark.asyncio
async def test_real_mp4_is_decoded_and_samples_rehydrate_without_source_scratch(monkeypatch, tmp_path):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('ffmpeg and ffprobe required for actual decode regression')
    db, cloud, _, _, _, _, _, put = await setup(monkeypatch)
    source = tmp_path/'source.mp4'
    await asyncio.to_thread(subprocess.run, ['ffmpeg', '-v', 'error', '-nostdin', '-f', 'lavfi', '-i', 'testsrc2=size=64x48:rate=4',
        '-f', 'lavfi', '-i', 'sine=frequency=400:sample_rate=8000', '-t', '1', '-c:v', 'libx264',
        '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(source)], check=True, capture_output=True, timeout=30)
    clip = await put(source.read_bytes(), 'clip', 'video/mp4')
    source.unlink()
    derived = await derive_video_samples(cloud=cloud, project_id='test-project', user_id=db.user,
        reference=clip.reference(), clip_id='clip_1', timestamps_ms=[0, 500], limits=LIMITS)
    assert derived['evidence']['measured_media']['duration_ms'] == 1000
    assert derived['evidence']['measured_media']['has_audio_stream'] is True
    assert derived['evidence']['audio_inspected'] is False
    restored = CloudArtifacts(db, namespace=cloud.namespace)
    for sample in derived['evidence']['samples']:
        artifact, raw = await restored.read(project_id='test-project', user_id=db.user,
            artifact_id=sample['artifact']['artifact_id'])
        assert artifact.role == 'video_sample' and raw.startswith(b'\x89PNG\r\n\x1a\n')
    assert not source.exists()


@pytest.mark.asyncio
async def test_measured_sample_plan_stays_inside_a_shorter_delivered_clip(monkeypatch, tmp_path):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('ffmpeg and ffprobe required for actual decode regression')
    db, cloud, _, _, _, _, _, put = await setup(monkeypatch)
    source = tmp_path/'short.mp4'
    await asyncio.to_thread(subprocess.run, ['ffmpeg', '-v', 'error', '-nostdin', '-f', 'lavfi',
        '-i', 'testsrc2=size=64x48:rate=8', '-t', '1', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
        str(source)], check=True, capture_output=True, timeout=30)
    clip = await put(source.read_bytes(), 'clip', 'video/mp4')
    with pytest.raises(DirectorInputError, match='outside measured source duration'):
        await derive_video_samples(cloud=cloud, project_id='test-project', user_id=db.user,
            reference=clip.reference(), clip_id='clip_1',
            timestamps_ms=video_observer_sample_timestamps(5000), limits=LIMITS)
    derived = await derive_video_samples(cloud=cloud, project_id='test-project', user_id=db.user,
        reference=clip.reference(), clip_id='clip_1', timestamps_ms=(), limits=LIMITS,
        plan_from_measured_duration=True)
    duration = derived['evidence']['measured_media']['duration_ms']
    stamps = [row['timestamp_ms'] for row in derived['evidence']['samples']]
    assert stamps == list(video_observer_sample_timestamps(duration))
    assert all(0 <= stamp < duration for stamp in stamps)
    assert 'resolved_timestamps_ms' not in derived['evidence']['measured_media']


async def compiler_input(monkeypatch):
    _, _, _, _, frame, _, options, _ = await setup(monkeypatch)
    prepared = await prepare_video_director(**options)
    decision = json.loads((VIDEO_SPEC/'example-ready.json').read_text(encoding='utf-8'))
    decision['selection'].update(route_id='xai.image_to_video.v2', request_profile_id='xai_i2v_480p_native_v2')
    decision['envelope']['result']['references'][0]['artifact_id'] = frame.artifact_id
    monkeypatch.setattr('pipeline.directing.video_compile.validate_video_direction', AsyncMock(side_effect=lambda _prepared, value: value))
    return prepared, decision


@pytest.mark.asyncio
async def test_compiler_preserves_visual_guidance_look_and_actual_opening_bytes(monkeypatch):
    prepared, decision = await compiler_input(monkeypatch)
    result = await compile_video_direction(prepared, decision)
    body = json.loads(result['payload']['prompt'])
    assert body['visual_guidance'] == decision['selection']['visual_guidance']
    assert body['visual_inputs_in_order'][0]['provider_input_path'] == 'image'
    assert body['approved_look'] == fixture('look-snapshot')['values']
    assert body['authored_intent']['required_progression'] == fixture('clip-intent')['required_progression']
    assert base64.b64decode(result['payload']['image']['url'].split(',', 1)[1]) == pixels('red', (64, 48))
    assert 'reference_images' not in result['payload']


@pytest.mark.asyncio
async def test_compiler_refuses_dialogue_id_without_exact_authored_words_and_speaker(monkeypatch):
    prepared, decision = await compiler_input(monkeypatch)
    decision['envelope']['result']['dialogue_timing'] = [{'utterance_id': 'dlg_1', 'start_ms': 0,
                                                        'end_ms': 1000, 'delivery': 'spoken'}]
    with pytest.raises(DirectorInputError, match='exact dialogue text and speaker'):
        await compile_video_direction(prepared, decision)


@pytest.mark.asyncio
async def test_compiler_never_clips_oversized_visual_guidance(monkeypatch):
    prepared, decision = await compiler_input(monkeypatch)
    decision['selection']['visual_guidance'] = 'retain every character. '*300
    with pytest.raises(VideoProfileError, match='no content was dropped'):
        await compile_video_direction(prepared, decision)
