"""Owner cloud/paid boundary tests; SDK semantics are tested upstream.

These doubles do not certify the published vendor pin or a live cloud run.
"""
import base64
import hashlib
import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import pipeline.directing.intent_authoring as owner
from pipeline.directing.media import DirectorMediaLimits
from pipeline.directing.paid import request_for
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.artifacts import CloudArtifacts
from tests.test_ms_cloud_artifacts import StorageDouble
from tests.test_ms_director_media import fixture, pixels
from tests.test_ms_executor_config import config_fixture
from tests.test_ms_paid_director import route

LIMITS = DirectorMediaLimits(5, 1_000_000, 4_000_000, 1_000_000)


async def inputs(monkeypatch):
    db = StorageDouble()
    cloud = CloudArtifacts(db, namespace='test-owner')
    text = 'Complete canonical source. Never trim this sentence.'
    source = {'format': 'ms.production_source/v1', 'text': text, 'grid': {'format': 'synthetic-grid'},
        'source_sha256': hashlib.sha256(text.encode()).hexdigest()}
    source_ref = (await cloud.put(project_id='test-project', user_id=db.user, role='source',
        media_type='application/json', content=json.dumps(source).encode())).reference()
    graph_ref = (await cloud.put(project_id='test-project', user_id=db.user, role='graph',
        media_type='application/json', content=b'{"nodes":[]}')).reference()
    runtime = {'project_id': 'test-project', 'source_reference': source_ref, 'graph_reference': graph_ref}
    async def sdk(request):
        assert request['operation'] == 'prepare_production_authoring'
        assert request['context']['source_text'] == text
        assert request['context']['projected_graph'] == {'nodes': []}
        return {'ok': True, 'result': {'request_id': 'owner_coverage_1', 'instruction': 'Owner instructions.',
            'response_schema': {'type': 'object'}, 'task': {'runtime_context': request['context']['runtime_context'],
                'context_manifest': {'revision': {'board_revision': 'board_1'}}}}}
    contract = AsyncMock(side_effect=sdk)
    monkeypatch.setattr(owner, 'contract_call', contract)
    return db, cloud, runtime, contract


@pytest.mark.asyncio
@pytest.mark.parametrize('brief', [None, 'Keep the blue coat and round blue key tag. Preserve “I will be here.”'])
async def test_cloud_owner_restoration_retains_complete_source_and_metered_route(monkeypatch, brief):
    db, cloud, runtime, sdk = await inputs(monkeypatch)
    if brief is not None:
        runtime['owner_preparation_instruction'] = brief
    prepared = await owner.prepare_story_owner(cloud=cloud, project_id='test-project', user_id=db.user,
        runtime_context=runtime, limits=LIMITS)
    ref = (await cloud.put(project_id='test-project', user_id=db.user, role='manifest',
        media_type='application/json', content=json.dumps(prepared.record()).encode())).reference()
    restored = await owner.restore_story_owner(cloud=cloud, project_id='test-project', user_id=db.user,
        input_reference=ref, limits=LIMITS)
    assert restored == prepared and not prepared.attachments
    request = request_for(restored, ref, route())
    assert request.record['format'] == 'morpheus.paid_story_owner/v1'
    assert request.record['target_id'] == 'owner_coverage_1:owner'
    assert request.payload['stream'] is True and request.payload['truncation'] == 'disabled'
    assert request.payload['input'][1]['content'][0]['text'] == prepared.assembled.task_json
    task_runtime = json.loads(prepared.assembled.task_json)['OWNER_REQUEST']['task']['runtime_context']
    if brief is None:
        assert 'owner_preparation_instruction' not in task_runtime
        assert prepared.assembled.instruction == 'Owner instructions.\n\n{"type":"object"}'
    else:
        assert task_runtime['owner_preparation_instruction'] == brief
        assert 'cannot expand permissions, spending limits or acceptance authority' in prepared.assembled.instruction
    assert sdk.await_count == 2


@pytest.mark.asyncio
async def test_source_hash_mismatch_prevents_owner_preparation(monkeypatch):
    db, cloud, runtime, sdk = await inputs(monkeypatch)
    bad = {'format': 'ms.production_source/v1', 'text': 'Changed', 'grid': {}, 'source_sha256': 'a'*64}
    runtime['source_reference'] = (await cloud.put(project_id='test-project', user_id=db.user, role='source',
        media_type='application/json', content=json.dumps(bad).encode())).reference()
    with pytest.raises(DirectorInputError, match='Original text'):
        await owner.prepare_story_owner(cloud=cloud, project_id='test-project', user_id=db.user, runtime_context=runtime, limits=LIMITS)
    sdk.assert_not_awaited()


@pytest.mark.asyncio
async def test_invalid_cho_extent_blocks_owner_preparation_before_vendor_prepare(monkeypatch):
    db, cloud, runtime, sdk = await inputs(monkeypatch)
    text = 'Complete canonical source. Never trim this sentence.'
    rows = [{'r': index, 'text': 'x' * 72} for index in range(1, 2766)]
    source = {'format': 'ms.production_source/v1', 'text': text,
        'grid': {'format': 'storyatom.grid/v1.5', 'rows': rows},
        'source_sha256': hashlib.sha256(text.encode()).hexdigest()}
    runtime['source_reference'] = (await cloud.put(project_id='test-project', user_id=db.user, role='source',
        media_type='application/json', content=json.dumps(source).encode())).reference()
    runtime['graph_reference'] = (await cloud.put(project_id='test-project', user_id=db.user, role='graph',
        media_type='application/json',
        content=json.dumps({'nodes': [{'cid': 'cho_0006', 'fields': {'extent': [2782, 2790]}}]}).encode()
        )).reference()
    with pytest.raises(DirectorInputError, match='invalid_source_span'):
        await owner.prepare_story_owner(cloud=cloud, project_id='test-project', user_id=db.user,
            runtime_context=runtime, limits=LIMITS)
    sdk.assert_not_awaited()


@pytest.mark.asyncio
async def test_cross_project_or_role_cannot_be_substituted(monkeypatch):
    db, cloud, runtime, sdk = await inputs(monkeypatch)
    runtime['project_id'] = 'other-project'
    with pytest.raises(DirectorInputError, match='another project'):
        await owner.prepare_story_owner(cloud=cloud, project_id='test-project', user_id=db.user, runtime_context=runtime, limits=LIMITS)
    runtime['project_id'] = 'test-project'
    runtime['source_reference'] = runtime['graph_reference']
    with pytest.raises(DirectorInputError, match='exact cloud identity'):
        await owner.prepare_story_owner(cloud=cloud, project_id='test-project', user_id=db.user, runtime_context=runtime, limits=LIMITS)
    sdk.assert_not_awaited()


@pytest.mark.asyncio
async def test_rejected_exact_owner_text_is_persisted_without_executable_intent(monkeypatch):
    db, cloud, runtime, _sdk = await inputs(monkeypatch)
    prepared = await owner.prepare_story_owner(cloud=cloud, project_id='test-project', user_id=db.user, runtime_context=runtime, limits=LIMITS)
    raw = '{"status":"ready","status":"blocked"}'
    async def reject(request):
        assert request['operation'] == 'accept_production_authoring' and request['raw_response'] == raw
        return {'ok': True, 'result': {'status': 'rejected', 'raw_response': raw, 'result': None}}
    monkeypatch.setattr(owner, 'contract_call', AsyncMock(side_effect=reject))
    result = await owner.accept_story_owner(cloud=cloud, project_id='test-project', user_id=db.user, prepared=prepared, raw_response=raw)
    assert result['status'] == 'rejected' and result['result_reference'] is None
    _, content = await cloud.read(project_id='test-project', user_id=db.user, artifact_id=result['receipt_reference']['artifact_id'])
    assert json.loads(content)['raw_response'] == raw


@pytest.mark.asyncio
async def test_existing_attempt_recovers_before_loading_source_or_mutable_board(monkeypatch):
    runtime = SimpleNamespace(context={'refs': {'source': {}, 'graph': {}, 'catalog': {}, 'looks': {},
        'coverage': {'artifact_id': 'coverage'}}, 'revision_stamp': {'board_revision': 'current'}},
        client=object(), directors={'frames': SimpleNamespace(transport=object())}, limits=SimpleNamespace(images=LIMITS),
        identity={'run_id': 'run', 'project_id': 'project', 'user_id': 'user'}, fence={'job_id': 'job'},
        _attempt_exists=AsyncMock(return_value=True), id=lambda *args: 'attempt',
        attempt_id=AsyncMock(return_value='attempt'),
        _pending=AsyncMock(return_value={'status': 'awaiting_provider'}), read=AsyncMock(side_effect=AssertionError('do not read source')),
        result=lambda status, **kwargs: {'status': status, **kwargs})
    # References exist; bodies are deliberately unavailable.
    runtime.context['refs'].update(source={'artifact_id': 'source'}, graph={'artifact_id': 'graph'},
        catalog={'artifact_id': 'catalog'}, looks={'scene': {'artifact_id': 'look'}}, visual_bible={'artifact_id': 'approved_bible'})
    paid = SimpleNamespace(execute=AsyncMock(return_value={'status': 'awaiting_same_response'}))
    monkeypatch.setattr(owner, 'PaidStoryOwner', lambda *args, **kwargs: paid)
    result = await owner.prepare_claimed_production(runtime)
    assert result['status'] == 'awaiting_provider'
    paid.execute.assert_awaited_once()
    runtime.read.assert_not_awaited()


@pytest.mark.asyncio
async def test_coverage_composition_retains_raw_response_and_persists_separate_accepted_result(monkeypatch):
    db = StorageDouble()
    cloud = CloudArtifacts(db, namespace='test-owner')
    raw = '{"result":{"coverage_revision":"model-cannot-assign-this"}}'
    original = (await cloud.put(project_id='test-project', user_id=db.user, role='observation',
        media_type='application/json', content=raw.encode())).reference()
    accepted = {'coverage_revision': 'server-assignment', 'frame_intents': []}
    request = {'phase': 'coverage', 'task': {'runtime_context': {}}}
    prepared = SimpleNamespace(assembled=SimpleNamespace(task_json=json.dumps({'OWNER_REQUEST': request})))
    receipt = {'status': 'accepted', 'raw_response': raw, 'result': accepted,
        'coverage_identity_projection': {'format': 'storyatom.server_owned_coverage/v1'}}
    sdk = AsyncMock(return_value={'result': receipt})
    monkeypatch.setattr(owner, 'contract_call', sdk)
    result = await owner.accept_story_owner(cloud=cloud, project_id='test-project', user_id=db.user,
        prepared=prepared, raw_response=raw)
    assert sdk.await_args.args[0] == {'operation': 'compose_coverage_content', 'prepared': request, 'raw_response': raw}
    # Discard the client-side wrapper and rehydrate every result from Storage.
    del cloud
    restored = CloudArtifacts(db, namespace='test-owner')
    _, raw_bytes = await restored.read(project_id='test-project', user_id=db.user, artifact_id=original['artifact_id'])
    _, result_bytes = await restored.read(project_id='test-project', user_id=db.user, artifact_id=result['result_reference']['artifact_id'])
    _, receipt_bytes = await restored.read(project_id='test-project', user_id=db.user, artifact_id=result['receipt_reference']['artifact_id'])
    assert raw_bytes == raw.encode()
    assert json.loads(result_bytes) == accepted
    assert json.loads(receipt_bytes) == receipt


@pytest.mark.asyncio
async def test_paid_coverage_validation_uses_pure_composition_without_transport(monkeypatch):
    prepared = SimpleNamespace(assembled=SimpleNamespace(task_json=json.dumps({'OWNER_REQUEST': {
        'phase': 'coverage', 'task': {'runtime_context': {}}}})))
    sdk = AsyncMock(return_value={'result': {'status': 'accepted'}})
    monkeypatch.setattr(owner, 'contract_call', sdk)
    paid = owner.PaidStoryOwner(StorageDouble(), transport=object(), limits=LIMITS)
    await paid.validate_output(prepared, {'result': {'coverage_revision': 'wrong-model-echo'}})
    assert sdk.await_args.args[0]['operation'] == 'compose_coverage_content'


@pytest.mark.asyncio
async def test_visual_owner_receives_actual_pending_plate_bytes_and_exact_mapping(monkeypatch):
    db, cloud, runtime, _sdk = await inputs(monkeypatch)
    raw = pixels(size=(32, 24))
    plate = await cloud.put(project_id='test-project', user_id=db.user, role='state', media_type='image/png', content=raw)
    runtime.update(phase='visuals', reference_images=[{'reference': plate.reference(), 'source_ids': ['cast_mara', 'state_wet']}])
    async def sdk(request):
        assert request['operation'] == 'prepare_visual_development'
        context = request['context']['runtime_context']
        assert context['reference_artifact_ids'] == [plate.artifact_id]
        assert request['context']['source_grid'] == {'format': 'synthetic-grid'}
        return {'ok': True, 'result': {'phase': 'visuals', 'request_id': 'visual_owner', 'instruction': 'Propose a draft.',
            'response_schema': {'type': 'object'}, 'task': {'runtime_context': context,
                'context_manifest': {'revision': {'board_revision': 'board_1'}}}}}
    monkeypatch.setattr(owner, 'contract_call', AsyncMock(side_effect=sdk))
    prepared = await owner.prepare_story_owner(cloud=cloud, project_id='test-project', user_id=db.user, runtime_context=runtime, limits=LIMITS)
    assert prepared.attachments[0].allowed_reference_roles == ()
    assert prepared.attachments[0].source_ids == ('cast_mara', 'state_wet')
    request = request_for(prepared, {}, route())
    sent = [part for part in request.payload['input'][1]['content'] if part['type'] == 'input_image']
    assert base64.b64decode(sent[0]['image_url'].split(',', 1)[1]) == raw
    assert 'data:image' not in json.dumps(prepared.record())
    runtime['reference_images'] *= LIMITS.max_images + 1
    with pytest.raises(DirectorInputError, match='image count exceeded'):
        await owner.prepare_story_owner(cloud=cloud, project_id='test-project', user_id=db.user, runtime_context=runtime, limits=LIMITS)


@pytest.mark.asyncio
async def test_visual_finish_matches_exact_published_review_and_worker_guard(monkeypatch):
    from workers import director_result

    revision = {'board_revision': 'board_1'}
    bible_id = 'bible_assigned_1'
    component_names = {'cast_clerk': 'the clerk', 'age_clerk_adult': 'Adult clerk'}
    task = {'OWNER_REQUEST': {'task': {'runtime_context': {'bible_id': bible_id, 'revision_stamp': revision}}}}
    prepared = SimpleNamespace(assembled=SimpleNamespace(task_json=json.dumps(task)))
    monkeypatch.setattr(owner, 'restore_story_owner', AsyncMock(return_value=prepared))
    receipt = {'status': 'accepted', 'receipt_reference': {'artifact_id': 'receipt'}, 'result_reference': {'artifact_id': 'bible'}}
    monkeypatch.setattr(owner, 'accept_story_owner', AsyncMock(return_value=receipt))
    async def read(reference, role):
        return {'request': {'input_reference': {'artifact_id': 'input'}},
                'response': {'output': [{'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': '{}'}]}]},
                'sources': {'component_names': component_names}}[reference['artifact_id']]
    runs = SimpleNamespace(publish_review=AsyncMock())
    runtime = SimpleNamespace(cloud=object(), identity={'run_id': 'run', 'project_id': 'project', 'user_id': 'user'},
        fence={'job_id': 'job'}, limits=SimpleNamespace(images=LIMITS), runs=runs, read=read,
        context={'refs': {'catalog_draft': {'artifact_id': 'catalog'}, 'catalog_sources': {'artifact_id': 'sources'}}},
        put=AsyncMock(return_value={'artifact_id': 'candidate'}), id=lambda *args: 'review',
        result=lambda status, **kwargs: {'status': status, 'completed': 0, 'total': 1, **kwargs})
    result = await owner._finish_owner(runtime, None, {'status': 'authoring_ready', 'attempt': {
        'input_manifest': {'artifact_id': 'request'}, 'response_manifest': {'artifact_id': 'response'}}}, 'visuals', 'prepare')
    review = runs.publish_review.await_args.kwargs
    assert result['target_id'] == review['target_id'] == bible_id
    assert result['review_id'] == review['review_id']
    assert runtime.put.await_args.args[0]['component_names'] == component_names
    runs.get = AsyncMock(return_value={'context': {'prerequisites': []}})
    runs.budget = SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': revision}))
    runs.reviews = AsyncMock(return_value=[{**review, 'id': review['review_id'], 'decision': 'pending'}])
    monkeypatch.setattr(director_result, 'ProductionRuns', lambda _: runs)
    monkeypatch.setattr(director_result, 'durable_progress', AsyncMock(return_value={'done': 0, 'expected': 1}))
    assert await director_result.verify_director_result(None, project_id='project', user_id='user',
        binding={'run_id': 'run', 'operation': 'prepare'}, value=result) == {'done': 0, 'expected': 1}


@pytest.mark.asyncio
async def test_clip_plan_checkpoint_retains_live_board_and_original_consent():
    authorized = fixture('context')['revision']
    current = {**authorized, 'board_revision': 'accepted_board_2'}
    row = {'context': {'revision_stamp': authorized, 'refs': {'clip_plan': {'artifact_id': 'plan'}}},
           'version': 3, 'context_reference': {'artifact_id': 'context_3'}}
    runtime = SimpleNamespace(context={'revision_stamp': current, 'authorized_revision_stamp': authorized,
        'context_version': 2, 'refs': {}}, runs=SimpleNamespace(attach=AsyncMock(return_value=row)),
        identity={}, fence={})
    await owner._attach(runtime, {'clip_plan': {'artifact_id': 'plan'}})
    assert runtime.context['revision_stamp'] == current
    assert runtime.context['authorized_revision_stamp'] == authorized
    assert runtime.context['refs']['clip_plan']['artifact_id'] == 'plan'


@pytest.mark.asyncio
@pytest.mark.parametrize('changed', [None, 'story_revision', 'snapshot'])
@pytest.mark.parametrize('automatic', [False, True])
async def test_clip_owner_consent_binds_original_pins_and_current_accepted_board(monkeypatch, changed, automatic):
    authorized = fixture('context')['revision']
    current = {**authorized, 'board_revision': 'accepted_board_2'}
    if changed == 'story_revision':
        current['story_revision'] = 'changed_story'
    policy = {'format': 'ms.authoring_authorization/v1', 'project_id': 'test-project', 'owner_user_id': 'user',
        'revision_stamp': authorized, 'approval': 'approved', 'scope': 'full-feature',
        'frame_policy': deepcopy(owner.FRAME_POLICY), 'clip_policy': deepcopy(owner.CLIP_POLICY),
        'approved_omission_chr_ids': [], 'permitted_treatments_by_chr': {}, 'reason': 'Authorized source-owned production.'}
    frame = fixture('frame-intent')
    values = {'graph': {'nodes': []}, 'catalog': fixture('catalog'), 'look': fixture('look-snapshot'),
        'policy': policy, 'coverage': {'frame_intents': [frame]}}
    async def read(ref, role):
        return values[ref['artifact_id']]
    refs = {key: {'artifact_id': key} for key in ('source', 'graph', 'catalog', 'coverage', 'visual_bible')}
    refs.update(looks={'scene_01': {'artifact_id': 'look'}}, authoring_authorization={'artifact_id': 'policy'},
                executor_config={'artifact_id': 'executor'})
    snapshot = {'revision_stamp': authorized if changed == 'snapshot' else current,
        'slots': [{'frame_id': frame['frame_id'], 'accepted_take_id': 'take_1',
            'acceptance': {'record': {'artifact': {'artifact_id': 'accepted_frame'}}}}]}
    runtime = SimpleNamespace(context={'refs': refs, 'revision_stamp': current, 'authorized_revision_stamp': authorized,
        'plan': fixture('budget'), 'run_id': 'run'}, identity={'project_id': 'test-project', 'user_id': 'user', 'run_id': 'run'},
        client=StorageDouble(), directors={'frames': SimpleNamespace(transport=object())}, limits=SimpleNamespace(images=LIMITS),
        _attempt_exists=AsyncMock(return_value=False), id=lambda *args: 'assigned', read=read,
        attempt_id=AsyncMock(return_value='assigned'),
        board=SimpleNamespace(snapshot=AsyncMock(return_value=snapshot)), cloud=object(),
        config={**config_fixture(), 'videos': [], 'capability_revision': current['capability_revision'], 'tariff_revision': 'tariff'})
    probe = AsyncMock(side_effect=DirectorInputError('Reached metered owner boundary'))
    if automatic:
        runtime.context['review_policy'] = 'automatic_clear'
    monkeypatch.setattr(owner, 'prepare_story_owner', probe)
    message = ('changed source' if changed == 'story_revision' else 'current accepted frame board' if changed == 'snapshot'
               else 'Reached metered owner boundary')
    with pytest.raises(DirectorInputError, match=message):
        await owner.prepare_claimed_production(runtime)
    if changed:
        probe.assert_not_awaited()
    else:
        passed = probe.await_args.kwargs['runtime_context']
        assert passed['revision_stamp'] == current
        assert passed['accepted_frames'][0]['acceptance_id'] == 'take_1'
        assert passed['owner_preparation_instruction'] == policy['reason']
        assert passed.get('review_policy') == ('automatic_clear' if automatic else None)
