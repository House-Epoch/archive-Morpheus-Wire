import json
from copy import deepcopy

import pytest

from pipeline.directing.clip_capacity_repair import validate_repair
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.board import digest
from tests.test_ms_video_media import compiler_input


async def fixture(monkeypatch):
    prepared, _ = await compiler_input(monkeypatch)
    original = json.loads(prepared.assembled.task_json)
    lane = {'format': 'morpheus.clip_lane/v1', 'clip_intents': [original['TARGET_CLIP']['intent']]}
    intent = lane['clip_intents'][0]
    task = {'authored_sources': original['STORY_SLICE'].get('authored_sources', []), 'runtime_context': {
        'catalog': original['CATALOG']['snapshot'], 'look_snapshots': {intent['scene_id']: original['LOOK']['snapshot']},
        'clip_capacity_repair': {'previous_lane': deepcopy(lane), 'previous_reference': {'sha256': digest(lane)},
            'profiles': [{'maximum_characters': 100000}]}}}
    return task, lane


@pytest.mark.asyncio
async def test_repair_preserves_plan_and_retains_director_headroom(monkeypatch):
    task, lane = await fixture(monkeypatch)
    validate_repair(task, lane)
    task['runtime_context']['clip_capacity_repair']['profiles'][0]['maximum_characters'] = 701
    with pytest.raises(DirectorInputError, match='renderer allowance'):
        validate_repair(task, lane)


@pytest.mark.asyncio
async def test_repair_can_shorten_explanations_without_changing_bindings(monkeypatch):
    task, lane = await fixture(monkeypatch)
    previous = task['runtime_context']['clip_capacity_repair']['previous_lane']['clip_intents'][0]
    previous['locks'] = [{'pointer': '/base_design/target_duration_ms', 'source_id': 'plan', 'reason': 'Duration from plan.'}]
    lane['clip_intents'][0]['locks'] = deepcopy(previous['locks'])
    task['runtime_context']['clip_capacity_repair']['previous_reference']['sha256'] = digest(
        task['runtime_context']['clip_capacity_repair']['previous_lane'])
    lane['clip_intents'][0]['locks'][0]['reason'] = 'Plan duration.'
    for reference in lane['clip_intents'][0]['base_design']['references']:
        reference['reason'] = 'Identity.'
    validate_repair(task, lane)
    lane['clip_intents'][0]['locks'][0]['source_id'] = 'another-plan'
    with pytest.raises(DirectorInputError, match='lock or reference bindings'):
        validate_repair(task, lane)


@pytest.mark.asyncio
@pytest.mark.parametrize('field', ['artifact_id', 'variant_id', 'role', 'binding_id'])
async def test_repair_reference_identity_remains_exact(monkeypatch, field):
    task, lane = await fixture(monkeypatch)
    lane['clip_intents'][0]['base_design']['references'][0][field] = 'changed'
    with pytest.raises(DirectorInputError, match='lock or reference bindings'):
        validate_repair(task, lane)


@pytest.mark.asyncio
async def test_repair_may_shorten_camera_prose_only_with_existing_authority(monkeypatch):
    task, lane = await fixture(monkeypatch)
    previous = task['runtime_context']['clip_capacity_repair']['previous_lane']
    previous['clip_intents'][0]['allowed_changes'] = ['camera_motion']
    lane['clip_intents'][0]['allowed_changes'] = ['camera_motion']
    task['runtime_context']['clip_capacity_repair']['previous_reference']['sha256'] = digest(previous)
    lane['clip_intents'][0]['base_design']['camera_motion'] = 'Static.'
    validate_repair(task, lane)
    previous['clip_intents'][0]['allowed_changes'] = []
    lane['clip_intents'][0]['allowed_changes'] = []
    task['runtime_context']['clip_capacity_repair']['previous_reference']['sha256'] = digest(previous)
    with pytest.raises(DirectorInputError, match='changed frames, timing'):
        validate_repair(task, lane)


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['clock', 'frames', 'authority', 'reference', 'partition'])
async def test_repair_cannot_change_immutable_bindings(monkeypatch, change):
    task, lane = await fixture(monkeypatch)
    intent = lane['clip_intents'][0]
    if change == 'clock': intent['base_design']['target_duration_ms'] += 1000
    elif change == 'frames': intent['base_design']['selected_frame_ids'] = ['another_frame']
    elif change == 'authority': intent['allowed_changes'] = []
    elif change == 'reference': task['runtime_context']['clip_capacity_repair']['previous_reference']['sha256'] = 'f' * 64
    elif change == 'partition': lane['clip_intents'] = []
    with pytest.raises(DirectorInputError):
        validate_repair(task, lane)


@pytest.mark.asyncio
async def test_capacity_owner_restores_only_from_exact_cloud_records(monkeypatch):
    from unittest.mock import AsyncMock
    from pipeline.directing import intent_authoring as owner
    from tests.test_ms_story_owner import inputs, LIMITS
    from pipeline.production.board import canonical
    db, cloud, runtime, _ = await inputs(monkeypatch)
    previous = {'format': 'morpheus.clip_lane/v1', 'clip_intents': []}
    reference = (await cloud.put(project_id='test-project', user_id=db.user, role='intent',
        media_type='application/json', content=canonical(previous))).reference()
    runtime.update(phase='clip_performance', review_policy='automatic_clear', clip_capacity_repair={
        'previous_reference': reference, 'previous_lane': previous, 'reason': 'capacity'})
    async def sdk(request):
        assert request['operation'] == 'prepare_clip_authoring'
        return {'result': {'request_id': 'owner_repair', 'instruction': 'Owner instructions.', 'response_schema': {'type': 'object'},
            'task': {'runtime_context': request['context']['runtime_context'], 'context_manifest': {'revision': {}}}}}
    monkeypatch.setattr(owner, 'contract_call', AsyncMock(side_effect=sdk))
    prepared = await owner.prepare_story_owner(cloud=cloud, project_id='test-project', user_id=db.user,
        runtime_context=runtime, limits=LIMITS)
    saved = (await cloud.put(project_id='test-project', user_id=db.user, role='manifest',
        media_type='application/json', content=canonical(prepared.record()))).reference()
    assert await owner.restore_story_owner(cloud=cloud, project_id='test-project', user_id=db.user,
        input_reference=saved, limits=LIMITS) == prepared
    runtime['clip_capacity_repair']['previous_lane'] = {'changed': True}
    with pytest.raises(DirectorInputError, match='original cloud lane'):
        await owner.prepare_story_owner(cloud=cloud, project_id='test-project', user_id=db.user,
            runtime_context=runtime, limits=LIMITS)


@pytest.mark.asyncio
@pytest.mark.parametrize('current', [False, True])
async def test_measured_capacity_feedback_advances_a_durable_paid_lineage(monkeypatch, current):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from pipeline.directing import clip_capacity_repair as module, intent_authoring
    runtime = SimpleNamespace(identity={'run_id': 'run'}, context={'refs': {'clip_lane': {'artifact_id': 'original'}},
        'plan': {'format': 'ms.spend_authorization/v1', 'max_attempts': 4} if current else {'semantic_replan_cap': 2}}, clips=SimpleNamespace(snapshot=AsyncMock(return_value={
            'slots': [{'clip_id': 'clip-1', 'accepted_take_id': None}]})),
        client=SimpleNamespace(select_rows=AsyncMock(return_value=[])), read=AsyncMock(return_value={'original': True}))
    prepared = SimpleNamespace(assembled=SimpleNamespace(task_json=json.dumps({'EXECUTION': {'operation_options': [
        {'request_profile_id': 'xai_i2v_480p_native_v2', 'enabled': True, 'eligibility': 'eligible'}]}})))
    owner = AsyncMock(side_effect=[{'status': 'needs_input'}, {'status': 'repair_ready'}])
    monkeypatch.setattr(intent_authoring, 'prepare_claimed_production', owner)
    monkeypatch.setattr(module, '_capacity_feedback', AsyncMock(side_effect=[{'previous_failed_attempt_id': 'paid-first'}, None]))
    result = await module.repair_capacity(runtime, prepared, DirectorInputError('capacity'))
    assert result == {'status': 'repair_ready', 'stage': 'clips'}
    second = owner.await_args_list[1].kwargs['clip_capacity_repair']
    assert second['previous_reference'] == {'artifact_id': 'original'}
    assert second['previous_failed_attempt_id'] == 'paid-first'
