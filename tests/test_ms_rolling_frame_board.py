"""Real cloud board pixels and director transport; synthetic owned DB snapshot."""
import base64
import json
from copy import deepcopy
from types import SimpleNamespace

import pytest

from pipeline.directing.media import (
    DirectorMediaLimits,
    prepare_image_director,
    restore_image_director,
)
from pipeline.directing.director_cache import image_parts
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.rolling_frame_board import prepare_rolling_frame_board
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical, digest
from tests.test_ms_director_media import fixture, pixels
from tests.test_ms_director_release import task
from tests.test_ms_video_media import setup


async def history(monkeypatch):
    db, cloud, board, state, first, catalog, _, put = await setup(monkeypatch)
    scene = fixture('frame-intent')['scene_id']
    first_slot = state['slots'][0]
    first_slot['scene_id'] = scene
    observation = fixture('observation')
    observation.update(artifact_id=first.artifact_id, intent_id=first_slot['frame_id'])
    observation['evidence'][0]['artifact_id'] = first.artifact_id
    first_slot['acceptance']['record']['observation'] = (await put(observation, 'observation')).reference()
    second = deepcopy(fixture('frame-intent'))
    second.update(frame_id='frame_0003', ordinal=3)
    second_artifact = await put(pixels('blue', (64, 48)), 'frame', 'image/png')
    direction = fixture('frame-direction')
    direction.update(frame_id=second['frame_id'], intent_sha256=digest(second))
    direction_ref = await put({'agent_role':'image_director','status':'ready','result':direction}, 'observation')
    second_obs = deepcopy(observation)
    second_obs.update(observation_id='observation_0003', artifact_id=second_artifact.artifact_id, intent_id=second['frame_id'])
    second_obs['evidence'][0]['artifact_id'] = second_artifact.artifact_id
    second_obs_ref = await put(second_obs, 'observation')
    state['slots'].append({'frame_id':second['frame_id'],'scene_id':scene,'accepted_take_id':'take-2',
        'acceptance':{'id':'take-2','record':{'artifact':second_artifact.reference(),
            'direction':direction_ref.reference(),'observation':second_obs_ref.reference()}}})
    target = deepcopy(second)
    target.update(frame_id='frame_0004', ordinal=4)
    state['slots'].append({'frame_id':target['frame_id'],'scene_id':scene,'accepted_take_id':None,'acceptance':None})
    coverage = fixture('coverage-plan')
    coverage['frame_intents'] = [fixture('frame-intent'), second, target]
    state['lane']['coverage_reference'] = (await put(coverage, 'intent')).reference()
    identity = {'project_id':'test-project','user_id':db.user,'run_id':state['run_id']}
    async def read(reference, role):
        return await board._json(identity['project_id'], identity['user_id'], reference, role)
    async def persist(value):
        return (await put(value, 'manifest')).reference()
    runtime = SimpleNamespace(identity=identity,context={'refs':{'catalog':catalog.reference()}},
        board=board,read=read,put=persist)
    return runtime, state, target, cloud, db, first, second_artifact


@pytest.mark.asyncio
async def test_complete_scene_board_preserves_all_originals_observations_and_cast_tags(monkeypatch):
    runtime, state, target, cloud, _, first, second = await history(monkeypatch)
    result = await prepare_rolling_frame_board(runtime, target, state, 2)
    record = result['scene_storyboard']
    assert record['panel_order'] == ['frame_0002','frame_0003']
    assert [cell['acceptance_id'] for cell in record['accepted_panels']] == ['take-1','take-2']
    assert [cell['source_sha256'] for cell in record['accepted_panels']] == [first.sha256,second.sha256]
    assert all('cast_mara' in cell['entity_ids'] and cell['variant_ids'] and cell['component_ids']
        for cell in record['accepted_panels'])
    assert result['prior_accepted_artifact_ids'] == [first.artifact_id, second.artifact_id]
    assert len(result['observations']) == len(result['observation_references']) == 2
    assert len(result['selections']) == 2
    assert record['frames_catalog']['format'] == 'ms.frames_catalog/v1'
    assert record['board']['purpose'] == 'analysis' and record['board']['annotation_mode'] == 'minimal_labels'
    _, raw = await CloudArtifacts(cloud.client, namespace=cloud.namespace).read(
        project_id=runtime.identity['project_id'], user_id=runtime.identity['user_id'],
        artifact_id=result['context_reference']['artifact_id'])
    assert json.loads(raw) == record


@pytest.mark.asyncio
async def test_automatic_clear_without_contract_version_does_not_attach_original_stills(monkeypatch):
    runtime, state, target, *_rest = await history(monkeypatch)
    runtime.context['review_policy'] = 'automatic_clear'
    result = await prepare_rolling_frame_board(runtime, target, state, 2)
    full = [row for row in result['selections'] if row.allowed_reference_roles == ('previous_frame',)]
    assert len(full) == 2  # selectable clean bases, omitted from director transport
    assert result['scene_storyboard']['frames_catalog']['panels']
    assert result['prior_accepted_artifact_ids'] == [
        state['slots'][0]['acceptance']['record']['artifact']['artifact_id'],
        state['slots'][1]['acceptance']['record']['artifact']['artifact_id'],
    ]


@pytest.mark.asyncio
async def test_exact_scene_history_reaches_real_director_transport_and_cold_restore(monkeypatch):
    runtime, state, target, cloud, _, first, second = await history(monkeypatch)
    result = await prepare_rolling_frame_board(runtime, target, state, 2)
    value = task('image_director')
    value['CALL']['visual_input_contract'] = 'catalog-originals/v1'
    value['PROJECT'] = {'project_id':'test-project'}
    value['TARGET_FRAME'] = {'intent':target,'intent_sha256':digest(target),'pinned_references':None}
    manifest = fixture('context')
    manifest.update(target_id=target['frame_id'], required_ids=[target['frame_id']],loaded_ids=[target['frame_id']],
        prior_accepted_artifact_ids=result['prior_accepted_artifact_ids'],
        observation_ids=[row['observation_id'] for row in result['observations']])
    value['CALL']['context_manifest'] = manifest
    value['CALL']['reference_binding_ids'] = ['ref_previous']
    value['CATALOG']['snapshot'] = fixture('catalog')
    value['LOOK']['snapshot'] = fixture('look-snapshot')
    value['BOARDS'] = {'rolling_scene':result['scene_storyboard'], 'context_reference':result['context_reference']}
    limits = DirectorMediaLimits(12,2_000_000,8_000_000,2_000_000)
    prepared = await prepare_image_director(cloud=cloud,project_id='test-project',user_id=runtime.identity['user_id'],
        task=value,selections=result['selections'],required_visual_artifact_ids=[s.reference['artifact_id'] for s in result['selections']],
        observation_references=result['observation_references'],limits=limits)
    sent = prepared.messages()[1]['content']
    images = image_parts(sent)
    assert images and images[0]['image_url']['url'].startswith('data:image/jpeg')
    catalog = result['scene_storyboard']['frames_catalog']
    assert len(prepared.documents) == 1
    assert prepared.documents[0].artifact.artifact_id == catalog['document']['artifact_id']
    assert prepared.documents[0].source_ids == ('frame_0002', 'frame_0003')
    page_ids = [row['reference']['artifact_id'] for row in catalog['page_images']]
    assert page_ids
    assert [image.artifact.artifact_id for image in prepared.attachments if image.artifact.role == 'catalog_page'] == page_ids
    reference = await runtime.put(prepared.record())
    restored = await restore_image_director(cloud=CloudArtifacts(cloud.client,namespace=cloud.namespace),
        project_id='test-project',user_id=runtime.identity['user_id'],input_reference=reference,limits=limits)
    assert restored.record() == prepared.record()
    assert [row['artifact_id'] for row in json.loads(restored.assembled.task_json)['CONTINUITY']['observations']] == [first.artifact_id,second.artifact_id]
    # A catalog-inspected original remains a real edit input after cold restore.
    # No labeled PDF page or unselected earlier still reaches the painter.
    from pipeline.directing.image_compile import compile_image_direction
    envelope = fixture('agent-envelope')
    direction = envelope['result']
    direction.update(frame_id=target['frame_id'], intent_sha256=digest(target), decision_id=value['CALL']['decision_id'],
        operation='edit', base_artifact_id=second.artifact_id,
        observed_artifact_ids=[first.artifact_id, second.artifact_id],
        references=[{'binding_id': 'ref_previous', 'artifact_id': second.artifact_id,
            'variant_id': None, 'role': 'previous_frame', 'reason': 'Keep identity and change the framing.'}])
    direction['change'][0]['subject_id'] = target['frame_id']
    compiled = await compile_image_direction(restored, envelope)
    assert [row['artifact_id'] for row in compiled['references']] == [second.artifact_id]
    assert base64.b64decode(compiled['payload']['input']['image_input'][0].split(',', 1)[1]) == pixels('blue', (64, 48))
    omitted = deepcopy(envelope)
    omitted['result']['observed_artifact_ids'] = [second.artifact_id]
    from pipeline.storyatom.contracts import HandoffContractError
    with pytest.raises(HandoffContractError):
        await compile_image_direction(restored, omitted)
    assert omitted['result']['observed_artifact_ids'] == [second.artifact_id]
    from pipeline.directing.observer import preflight_still_observer_capacity, prepare_observer
    from pipeline.directing.video_samples import VideoEvidenceLimits
    observer_limits = VideoEvidenceLimits(DirectorMediaLimits(2, 2_000_000, 8_000_000, 2_000_000))
    preflight_still_observer_capacity(restored, limits=observer_limits)
    generated = await cloud.put(project_id='test-project', user_id=runtime.identity['user_id'],
        content=pixels('green', (64, 48)), media_type='image/png', role='frame')
    observer = await prepare_observer(cloud=cloud, project_id='test-project', user_id=runtime.identity['user_id'],
        director_input_reference=reference, artifact_reference=generated.reference(),
        observation_id='catalog_observation', limits=observer_limits)
    assert [image.artifact.artifact_id for image in observer.attachments] == [generated.artifact_id, *page_ids]


def test_catalog_original_transport_policy_does_not_change_archived_inputs():
    from pipeline.directing.media import transport_omitted_artifact_ids
    archived = {'CALL': {'agent_role': 'image_director'}, 'BOARDS': {'rolling_scene': {
        'reference_catalog': {'panels': [{'artifact_id': 'identity_original'}]}}}}
    assert transport_omitted_artifact_ids(archived) == set()
    current = deepcopy(archived)
    current['CALL']['visual_input_contract'] = 'catalog-originals/v1'
    assert transport_omitted_artifact_ids(current) == {'identity_original'}
    from pipeline.directing.observer import _observer_context_images
    original, page = object(), object()
    archived_prepared = SimpleNamespace(attachments=(original, page),
        assembled=SimpleNamespace(task_json=json.dumps(archived)), transport_attachments=lambda: (page,))
    assert _observer_context_images(archived_prepared) == (original, page)
    archived_prepared.assembled.task_json = json.dumps(current)
    assert _observer_context_images(archived_prepared) == (page,)


@pytest.mark.asyncio
async def test_scene_opening_explicitly_has_no_invented_history_or_cloud_writes(monkeypatch):
    runtime, state, target, _, db, _, _ = await history(monkeypatch)
    target = {**target, 'frame_id':state['slots'][0]['frame_id']}
    before = len(db.requests)
    result = await prepare_rolling_frame_board(runtime, target, state, 0)
    assert result['scene_storyboard']['panel_order'] == [] and result['scene_storyboard']['board'] is None
    assert result['selections'] == [] and result['observations'] == [] and len(db.requests) == before


@pytest.mark.asyncio
async def test_new_scene_keeps_global_predecessor_identity_without_mislabeling_old_scene_panels(monkeypatch):
    runtime, state, target, _, _, _, _ = await history(monkeypatch)
    target = {**target, 'scene_id':'scene_next'}
    state['slots'][2]['scene_id'] = target['scene_id']
    result = await prepare_rolling_frame_board(runtime,target,state,2)
    assert result['scene_storyboard']['predecessor_acceptance_id'] == 'take-2'
    assert result['scene_storyboard']['panel_order'] == [] and result['selections'] == []


@pytest.mark.asyncio
async def test_board_change_during_context_persistence_requires_fresh_preparation(monkeypatch):
    runtime, state, target, _, _, _, _ = await history(monkeypatch)
    put = runtime.put
    async def replace_after_write(value):
        reference = await put(value)
        state['revision_stamp']['board_revision'] = 'replacement-board'
        return reference
    runtime.put = replace_after_write
    with pytest.raises(DirectorInputError, match='changed during preparation'):
        await prepare_rolling_frame_board(runtime,target,state,2)


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['missing_take','wrong_take','wrong_target','foreign_run','wrong_observation'])
async def test_unaccepted_foreign_or_mismatched_history_cannot_become_context(monkeypatch, change):
    runtime, state, target, cloud, _, _, _ = await history(monkeypatch)
    if change == 'missing_take':
        state['slots'][0]['accepted_take_id'] = None
    elif change == 'wrong_take':
        state['slots'][0]['accepted_take_id'] = 'not-this-take'
    elif change == 'wrong_target':
        target = {**target,'frame_id':'different'}
    elif change == 'foreign_run':
        state['run_id'] = 'different'
    else:
        observation_ref = state['slots'][0]['acceptance']['record']['observation']
        observation = await runtime.read(observation_ref,'observation')
        observation['intent_id'] = 'frame_foreign'
        updated = await cloud.put(project_id='test-project',user_id=runtime.identity['user_id'],
            content=canonical(observation),media_type='application/json',role='observation')
        state['slots'][0]['acceptance']['record']['observation'] = updated.reference()
    with pytest.raises(DirectorInputError):
        await prepare_rolling_frame_board(runtime,target,state,2)


@pytest.mark.asyncio
async def test_accepted_renderer_prompt_extension_does_not_break_next_frame_board(monkeypatch):
    runtime, state, target, cloud, put, first, second = await history(monkeypatch)
    slot = state['slots'][0]
    reference = slot['acceptance']['record']['direction']
    envelope = await runtime.board._json(runtime.identity['project_id'], runtime.identity['user_id'], reference, 'observation')
    envelope['result']['renderer_prompt'] = 'Preserve the accepted scene.'
    stored = await cloud.put(project_id=runtime.identity['project_id'], user_id=runtime.identity['user_id'],
        content=canonical(envelope), role='observation', media_type='application/json')
    slot['acceptance']['record']['direction'] = stored.reference()
    original = deepcopy(envelope)
    result = await prepare_rolling_frame_board(runtime, target, state, 2)
    assert result['prior_accepted_artifact_ids'] == [first.artifact_id, second.artifact_id]
    _, raw = await cloud.read(project_id=runtime.identity['project_id'], user_id=runtime.identity['user_id'], artifact_id=stored.artifact_id)
    assert json.loads(raw) == original


@pytest.mark.asyncio
async def test_native_chronicle_keeps_exact_history_without_duplicate_full_image_transport(monkeypatch):
    from pipeline.directing.contract_version import DIRECTOR_V2
    from pipeline.directing.prompts import SEMANTICS_RELEASE
    from pipeline.directing.observed_state import FORMAT
    from pipeline.storyatom.contracts import contract_call
    runtime, state, target, cloud, _, first, second = await history(monkeypatch)
    async def put(value, role):
        return (await cloud.put(project_id=runtime.identity['project_id'], user_id=runtime.identity['user_id'],
            content=canonical(value), role=role, media_type='application/json')).reference()
    runtime.context['director_contract_version'] = DIRECTOR_V2
    coverage = await runtime.read(state['lane']['coverage_reference'], 'intent')
    coverage.update(schema_version='2.0.0', director_contract_version=DIRECTOR_V2)
    for intent in coverage['frame_intents']:
        intent.update(schema_version='2.0.0', director_contract_version=DIRECTOR_V2, negative_constraints=[])
    state['lane']['coverage_reference'] = await put(coverage, 'intent')
    target = coverage['frame_intents'][-1]
    for slot, intent in zip(state['slots'][:2], coverage['frame_intents'][:2], strict=True):
        record = slot['acceptance']['record']
        envelope = await runtime.read(record['direction'], 'observation')
        direction = envelope['result']
        direction.update(schema_version='2.0.0', director_contract_version=DIRECTOR_V2,
            intent_sha256=digest(intent), strategy='new_generation', negative_constraints=[])
        for binding in direction['references']:
            binding['schema_version'] = '2.0.0'
        record['direction'] = await put(envelope, 'observation')
        observation = await runtime.read(record['observation'], 'observation')
        observation['observed_state'] = {'format': FORMAT, 'kind': 'frame', 'characters': {}, 'props': {},
            'camera': {}, 'lighting': {}, 'continuity': {}, 'uncertainties': ['Hands not visible.'],
            'do_not_assume': ['The character touched the key.'], 'ending_evidence_artifact_ids': []}
        record['observation'] = await put(observation, 'observation')
    clip_intent = {'clip_id': 'clip_1', 'scene_id': target['scene_id'],
        'required_frame_ids': [state['slots'][0]['frame_id'], state['slots'][1]['frame_id']],
        'director_contract_version': DIRECTOR_V2}
    completed_state = {**state, 'slots': state['slots'][:2]}
    clip_result = await prepare_rolling_frame_board(runtime, clip_intent, completed_state, 2,
        completed_frame_sequence=True, direct_image_artifact_ids=[first.artifact_id])
    clip_chronicle = clip_result['scene_storyboard']
    assert clip_chronicle['direct_image_artifact_ids'] == [first.artifact_id]
    assert len(clip_chronicle['accepted_panels']) == 2
    assert [row.reference['artifact_id'] for row in clip_result['selections'] if row.allowed_reference_roles == ('previous_frame',)] == [first.artifact_id]
    result = await prepare_rolling_frame_board(runtime, target, state, 2)
    assert result == await prepare_rolling_frame_board(runtime, target, state, 2)
    chronicle = result['scene_storyboard']
    assert chronicle['format'] == 'ms.visual_chronicle/v1'
    assert chronicle['panel_order'] == ['frame_0002', 'frame_0003']
    assert chronicle['direct_image_artifact_ids'] == []
    assert all(row['status'] == 'accepted' for row in chronicle['accepted_panels'])
    assert result['prior_accepted_artifact_ids'] == [first.artifact_id, second.artifact_id]
    assert len(result['selections']) == 2
    assert len(result['observations']) == 2
    assert len(chronicle['accepted_panels']) == 2  # full lineage remains on the board JSON
    value = task('image_director')
    value['CALL']['visual_input_contract'] = 'catalog-originals/v1'
    value['PROJECT'] = {'project_id': 'test-project'}
    value['TARGET_FRAME'] = {'intent': target, 'intent_sha256': digest(target), 'pinned_references': None}
    manifest = fixture('context')
    manifest.update(target_id=target['frame_id'], required_ids=[target['frame_id']], loaded_ids=[target['frame_id']],
        prior_accepted_artifact_ids=result['prior_accepted_artifact_ids'],
        observation_ids=[row['observation_id'] for row in result['observations']])
    value['CALL'].update(context_manifest=manifest, prompt_release=SEMANTICS_RELEASE, director_contract_version=DIRECTOR_V2)
    from pipeline.directing.reference_bindings import scheduler_bindings
    candidates = scheduler_bindings(result['selections'])
    value['CALL']['reference_candidates'] = candidates
    value['CALL']['reference_binding_ids'] = [row['binding_id'] for row in candidates]
    value['EXECUTION']['director_response_schema'] = (await contract_call({'operation': 'schema', 'type': 'AgentEnvelopeV2'}))['result']
    value['BOARDS'] = {'rolling_scene': chronicle, 'context_reference': result['context_reference']}
    limits = DirectorMediaLimits(12, 2_000_000, 8_000_000, 2_000_000)
    prepared = await prepare_image_director(cloud=cloud, project_id='test-project', user_id=runtime.identity['user_id'],
        task=value, selections=result['selections'], required_visual_artifact_ids=[],
        observation_references=result['observation_references'], limits=limits)
    images = image_parts(prepared.messages()[1]['content'])
    assert images and all(part['image_url']['url'].startswith('data:image/jpeg') for part in images)
    assert len(prepared.documents) == 1
    assert prepared.documents[0].source_ids == tuple(chronicle['panel_order'])
    assert prepared.transport_attachments() and all(image.artifact.role == 'catalog_page' for image in prepared.transport_attachments())
    assert {image.artifact.artifact_id for image in prepared.attachments if image.artifact.role == 'frame'} == {first.artifact_id, second.artifact_id}
    ref = await runtime.put(prepared.record())
    expected = prepared.messages()
    del prepared
    restored = await restore_image_director(cloud=CloudArtifacts(cloud.client, namespace=cloud.namespace),
        project_id='test-project', user_id=runtime.identity['user_id'], input_reference=ref, limits=limits)
    assert restored.messages() == expected
    state['slots'][0]['accepted_take_id'] = None
    with pytest.raises(DirectorInputError, match='unaccepted predecessor'):
        await prepare_rolling_frame_board(runtime, target, state, 2)
