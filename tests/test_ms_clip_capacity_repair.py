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
