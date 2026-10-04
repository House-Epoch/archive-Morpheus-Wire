"""Selected-original signing and delayed submission, with no real Storage calls."""
import base64
import hashlib
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing import higgsfield_video_inputs as inputs
from pipeline.directing.media import AttachedImage
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.artifacts import Artifact

ORIGIN = 'https://project.supabase.co'


def signed_url(artifact, *, issued=None, object_key=None):
    issued = int(time.time()) if issued is None else issued
    path = artifact.bucket + '/' + (object_key or artifact.object_key)
    claims = {'url': path, 'iat': issued, 'exp': issued + 86400}
    encoded = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=')
    # Mock authenticated SDK-issued URL. Decoding this claim is not a
    # signature proof; authority comes from the trusted Storage issuer call.
    return ORIGIN + '/storage/v1/object/sign/' + path + '?token=header.' + encoded + '.signature'


def image(project='project', role='opening_anchor'):
    content = b'full original bytes'
    identity = str(uuid4())
    artifact = Artifact(identity, project, 'assets', project + '/ms/production/frame/' + identity,
        hashlib.sha256(content).hexdigest(), 'image/png', len(content), 'frame')
    return AttachedImage(artifact, ('decision-1',), (role,), 480, 270, content)


@pytest.mark.asyncio
async def test_exact_selected_originals_sign_even_when_reasoning_omits_them(monkeypatch):
    first, last, survey = image(), image(role='closing_anchor'), image()
    originals = (first, last)
    by_id = {item.artifact.artifact_id: item.artifact for item in originals}
    sdk = AsyncMock(side_effect=lambda bucket, path, **_: signed_url(next(
        art for art in by_id.values() if art.object_key == path)))
    cloud = SimpleNamespace(authorize=AsyncMock(), describe=AsyncMock(
        side_effect=lambda **kw: by_id[kw['artifact_id']]),
        client=SimpleNamespace(settings=SimpleNamespace(url=ORIGIN), create_signed_url=sdk))
    # The original prepared reasoning transport omits all represented pixels.
    prepared = SimpleNamespace(attachments=(survey, last, first), transport_attachments=lambda: ())
    decision = {'selection': {'request_profile_id': 'higgsfield_seedance25_i2v_480p_v1'},
        'envelope': {'result': {'references': [
            {'artifact_id': first.artifact.artifact_id, 'role': 'opening_anchor'},
            {'artifact_id': last.artifact.artifact_id, 'role': 'closing_anchor'}]}}}
    monkeypatch.setattr(inputs, 'validate_video_direction', AsyncMock(return_value=decision))
    monkeypatch.setattr(inputs, 'verify_higgsfield_source_origin', AsyncMock())
    compile_call = AsyncMock(return_value={'compiled': True})
    monkeypatch.setattr(inputs, 'compile_video_direction', compile_call)
    result = await inputs.compile_signed_higgsfield_video(cloud=cloud, prepared=prepared,
        decision=decision, project_id='project', user_id=str(uuid4()))
    assert result == {'compiled': True}
    assert [call.args[1] for call in sdk.await_args_list] == [item.artifact.object_key for item in originals]
    assert set(compile_call.await_args.kwargs['reference_urls']) == set(by_id)
    assert compile_call.await_args.args == (prepared, decision)


@pytest.mark.asyncio
async def test_invalid_decision_is_rejected_before_any_signing(monkeypatch):
    monkeypatch.setattr(inputs, 'validate_video_direction', AsyncMock(side_effect=DirectorInputError('bad binding')))
    cloud = SimpleNamespace(authorize=AsyncMock())
    with pytest.raises(DirectorInputError, match='bad binding'):
        await inputs.compile_signed_higgsfield_video(cloud=cloud, prepared=SimpleNamespace(),
            decision={}, project_id='project', user_id=str(uuid4()))
    cloud.authorize.assert_not_awaited()


@pytest.mark.parametrize('change', ['expired', 'origin', 'path', 'durable_object'])
def test_parked_original_urls_are_not_renewed_or_rebound(change):
    original = image().artifact
    now = int(time.time())
    ref = {**original.reference(), 'uri': signed_url(original)}
    if change == 'expired':
        ref['uri'] = signed_url(original, issued=now-85000)
    elif change == 'origin':
        ref['uri'] = ref['uri'].replace(ORIGIN, 'https://evil.example')
    elif change == 'path':
        ref['uri'] = signed_url(original, object_key='other/object')
    else:
        ref['durable_uri'] = 'supabase://assets/other/object'
    before = json.dumps(ref)
    with pytest.raises(DirectorInputError):
        inputs.require_higgsfield_input_lifetime({'references': [ref]}, origin=ORIGIN, now=now)
    assert json.dumps(ref) == before


def test_original_urls_remain_valid_before_delayed_first_post():
    original = image().artifact
    inputs.require_higgsfield_input_lifetime({'references': [{**original.reference(),
        'uri': signed_url(original)}]}, origin=ORIGIN)


@pytest.mark.asyncio
async def test_canonical_storage_origin_rejects_private_or_mixed_dns():
    for addresses in [['127.0.0.1'], ['1.1.1.1', '10.1.2.3']]:
        with pytest.raises(DirectorInputError, match='public addresses'):
            await inputs.verify_higgsfield_source_origin(ORIGIN, _resolver=lambda *_: addresses)
    await inputs.verify_higgsfield_source_origin(ORIGIN, _resolver=lambda *_: ['1.1.1.1'])


@pytest.mark.asyncio
async def test_real_higgsfield_compiler_maps_subset_reordered_inputs_to_exact_moments(monkeypatch):
    """Compile actual signed renderer inputs without calling Storage or a provider."""
    from copy import deepcopy
    from pipeline.directing.contract_version import DIRECTOR_V2
    from pipeline.directing.decision import validate_video_direction
    from pipeline.directing.higgsfield_video_inputs import compile_signed_higgsfield_video
    from pipeline.directing.media import ImageSelection
    from pipeline.directing.prompts import SEMANTICS_RELEASE
    from pipeline.directing.video_routes import (
        HIGGSFIELD_SEEDANCE_REFERENCE_PROFILE,
        _HIGGSFIELD_REFERENCE_SCHEMA_SHA256,
        video_operation_options,
    )
    from pipeline.production.board import digest
    from pipeline.production.clips import ProductionClips
    from pipeline.production.video_decisions import available_moments, moment_reference_candidates
    from pipeline.directing.video_media import prepare_video_director
    from tests.test_ms_director_media import pixels
    from tests.test_ms_video_media import setup as media_setup

    db, cloud, _board, snapshot, first_artifact, _catalog_ref, options, put = await media_setup(monkeypatch)
    second_artifact = await put(pixels('blue'), 'frame', 'image/png')
    context_artifact = await put(pixels('green'), 'frame', 'image/png')
    decisions = ['moment-decision-1', 'moment-decision-2', 'moment-context-3']
    artifacts = [first_artifact, second_artifact, context_artifact]
    moments = []
    for index, (decision_id, artifact) in enumerate(zip(decisions, artifacts, strict=True), start=1):
        media_id, moment_id = str(uuid4()), str(uuid4())
        moments.append({'id': moment_id, 'position': index,
            'decision_reference': {'decision_id': decision_id},
            'chronology_context': {'scene_id': 'scene_01', 'chr_id': f'chr_{index:04d}'},
            'generated_media_id': media_id,
            'generated_media': {'id': media_id, 'record': {'artifact': artifact.reference()}}})
    moment_snapshot = {'project_id': 'test-project', 'run_id': snapshot['run_id'],
        'revision_stamp': deepcopy(snapshot['revision_stamp']), 'finished': {'frame_budget': 3},
        'moments': moments}
    monkeypatch.setattr('pipeline.production.board.ProductionBoard.director_moment_snapshot',
        AsyncMock(side_effect=lambda **_: deepcopy(moment_snapshot)))
    available = available_moments(moment_snapshot)

    task = options['task']
    from tests.test_ms_director_media import fixture
    intent = fixture('clip-intent')
    intent.update(schema_version='2.0.0', director_contract_version=DIRECTOR_V2,
        negative_constraints=['no wardrobe drift'],
        duration_authority={'mode': 'director_selectable', 'fixed_ms': None,
            'minimum_ms': 3000, 'maximum_ms': 6000, 'locked_dialogue_ms': 0})
    intent['allowed_changes'].append('target_duration_ms')
    intent['base_design']['director_contract_version'] = DIRECTOR_V2
    for binding in intent['base_design']['references']:
        binding.update(schema_version='2.0.0', artifact_id=first_artifact.artifact_id, preserve=['wardrobe'],
            exclude_inheritance=['prior_pose'])
    task['TARGET_CLIP'] = {'intent': intent, 'intent_sha256': digest(intent), 'pinned_references': None}
    candidates = moment_reference_candidates(available)
    evidence = {HIGGSFIELD_SEEDANCE_REFERENCE_PROFILE: {
        'account_access': True, 'budget_authorized': True, 'transport_canary_passed': True,
        'schema_sha256': _HIGGSFIELD_REFERENCE_SCHEMA_SHA256,
        'tariff_revision': 'fixture-tariff', 'capability_revision': 'fixture-capability'}}
    task['CALL'].update(prompt_release=SEMANTICS_RELEASE, director_contract_version=DIRECTOR_V2,
        selected_moment_video_contract='morpheus.selected_moment_video/v1',
        available_video_moments=available, reference_candidates=candidates,
        reference_binding_ids=[row['binding_id'] for row in candidates])
    task['CALL']['context_manifest'].update(target_id=intent['clip_id'],
        look_snapshot_id=intent['look_snapshot_id'], complete=True, unresolved_required_ids=[])
    task['PROJECT']['production_run_id'] = snapshot['run_id']
    task['EXECUTION']['operation_options'] = video_operation_options(evidence=evidence)
    lane = await put({'format': 'morpheus.clip_lane/v2', 'director_contract_version': DIRECTOR_V2,
        'clip_intents': [intent]}, 'intent')
    db.clip_snapshot['lane']['intent_reference'] = lane.reference()
    db.clip_snapshot['slots'] = [{'clip_id': intent['clip_id'], 'generated_media_id': None}]
    monkeypatch.setattr(ProductionClips, 'snapshot', AsyncMock(side_effect=lambda **_: deepcopy(db.clip_snapshot)))

    selections = [
        ImageSelection(artifact.reference(), (decision_id,), ('opening_anchor', 'action_beat'))
        for artifact, decision_id in zip(artifacts, decisions, strict=True)
    ]
    prepared = await prepare_video_director(**{**options, 'task': task, 'selections': selections,
        'required_visual_artifact_ids': [artifact.artifact_id for artifact in artifacts]})
    call = json.loads(prepared.assembled.task_json)['CALL']
    by_decision = {row['decision_id']: row for row in available}
    # The Director selected all three chronological moments. Only two clean
    # inputs were authored, in the reverse order, so the third acts as context.
    rendered_ids = [decisions[1], decisions[0]]
    result = {'schema_version': '2.0.0', 'director_contract_version': DIRECTOR_V2,
        'decision_id': call['decision_id'], 'context_manifest_id': call['context_manifest']['context_manifest_id'],
        'revision': deepcopy(call['context_manifest']['revision']), 'look_snapshot_id': intent['look_snapshot_id'],
        'clip_id': intent['clip_id'], 'chr_ids': intent['chr_ids'],
        'previous_clip_artifact_id': None, 'previous_observation_id': None,
        'operation': 'reference_to_video', 'selected_frame_ids': decisions,
        'references': [
            {'schema_version': '2.0.0', 'binding_id': candidates[decisions.index(identity)]['binding_id'],
                'artifact_id': by_decision[identity]['artifact_reference']['artifact_id'],
                'variant_id': None, 'role': 'action_beat',
                'reason': f'Render this exact selected moment {identity}.',
                'preserve': ['wardrobe'], 'allow_change': [], 'exclude_inheritance': ['prior_pose']}
            for identity in rendered_ids],
        'target_duration_ms': 4000, 'duration_reason': 'Hold the moment sequence for four seconds.',
        'start_condition': 'Begin on the first authored reference.', 'end_condition': 'Resolve on the final authored reference.',
        'camera_motion': 'A restrained forward drift.', 'performance': 'Keep the pose consistent.',
        'transition': 'cut', 'preserve': [], 'change': [], 'dialogue_timing': [],
        'negative_constraints': ['no wardrobe drift'],
        'decision_summary': 'Use the two authored references while considering the selected context moment.'}
    decision = {'format': 'ms.video-tools/3.0.0', 'director_contract_version': DIRECTOR_V2,
        'selection': {'route_id': 'higgsfield.seedance-2.5.reference_to_video.480p.v1',
            'request_profile_id': HIGGSFIELD_SEEDANCE_REFERENCE_PROFILE,
            'visual_input_mode': 'reference_set', 'board_artifact_id': None,
            'visual_guidance': 'A measured transition through the selected generated moments.'},
        'envelope': {'schema_version': '2.0.0', 'director_contract_version': DIRECTOR_V2,
            'context_id': call['context_manifest']['context_manifest_id'], 'agent_role': 'video_director',
            'status': 'ready', 'result': result, 'missing_ids': [], 'errors': [],
            'decision_summary': 'Use two selected moments in authored order.'}}
    assert await validate_video_direction(prepared, decision) is decision

    signing_order = []

    async def create_signed_url(bucket, object_key, *, expires_in):
        signing_order.append(object_key)
        artifact = next(item for item in artifacts if item.object_key == object_key)
        return signed_url(artifact)

    cloud.client.settings.url = ORIGIN
    cloud.client.create_signed_url = create_signed_url
    monkeypatch.setattr(inputs, 'verify_higgsfield_source_origin', AsyncMock())
    compiled = await compile_signed_higgsfield_video(cloud=cloud, prepared=prepared, decision=decision,
        project_id='test-project', user_id=db.user)

    expected_artifacts = [by_decision[identity]['artifact_reference']['artifact_id'] for identity in rendered_ids]
    expected_keys = [by_decision[identity]['artifact_reference']['durable_uri'].split('/', 3)[-1]
        for identity in rendered_ids]
    assert compiled['selected_frame_ids'] == decisions
    assert [row['artifact_id'] for row in compiled['references']] == expected_artifacts
    assert [row['entity_id'] for row in compiled['references']] == rendered_ids
    assert signing_order == expected_keys
    assert all(row['uri'].startswith(ORIGIN + '/storage/v1/object/sign/')
        for row in compiled['references'])


@pytest.mark.asyncio
async def test_authoring_recovery_passes_explicit_suitekey_without_provider_calls(monkeypatch):
    from pathlib import Path
    from pipeline.directing import runtime

    run_id, user_id = str(uuid4()), str(uuid4())
    monkeypatch.setenv('MORPHEUSWIRE_MS_DIRECTOR_CONTEXT', json.dumps({
        'mode': 'ms.director', 'operation': 'clips', 'run_id': run_id,
        'job_id': 'job-test', 'fence_token': 'fence-test', 'fence_version': 1}))
    monkeypatch.setenv('MORPHEUSWIRE_CURRENT_USER_ID', user_id)
    monkeypatch.setenv('XAI_API_KEY', '')
    monkeypatch.setenv('REPLICATE_API_TOKEN', '')
    monkeypatch.setenv('HF_KEY', 'hf-suitekey-test-placeholder')

    constructed = []

    class VideoSuite:
        def __init__(self, **kwargs):
            constructed.append(kwargs)

        async def aclose(self):
            pass

    class NoopTransport:
        async def aclose(self):
            pass

    recovered = []

    async def recover_paid_requests(persistence, **kwargs):
        recovered.append(kwargs)
        return {'results': [], 'next_cursor': None}

    monkeypatch.setattr('pipeline.directing.video_transport.VideoTransportSuite', VideoSuite)
    monkeypatch.setattr('pipeline.directing.image_transport.ReplicateImageTransport',
        lambda **kwargs: NoopTransport())
    monkeypatch.setattr('pipeline.production.recovery.recover_paid_requests', recover_paid_requests)
    result, binding, identity = await runtime._recover_before_authoring(object(),
        project_dir=Path('test-project'))

    assert result['results'] == []
    assert binding['run_id'] == run_id and identity['user_id'] == user_id
    assert len(constructed) == 1
    assert constructed[0]['higgsfield_api_key'] == 'hf-suitekey-test-placeholder'
    assert len(recovered) == 1
    assert recovered[0]['video_transport'] is not None
