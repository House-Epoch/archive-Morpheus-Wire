"""Actual cloud artifact decoder and installed vendor; synthetic persistence only."""
from copy import deepcopy
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing.media import prepare_image_director, restore_image_director
from pipeline.directing.image_compile import compile_image_direction
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.reference_inputs import CATALOG_REFERENCE_POLICY
from pipeline.production.board import canonical
from tests.test_ms_authored_frame_prompt import authored_inputs
from tests.test_ms_director_media import LIMITS


async def catalog_request():
    db, cloud, prior, task, options, envelope = await authored_inputs()
    run_id = str(uuid4())
    task['PROJECT']['production_run_id'] = run_id
    task['CALL'].update(reference_policy=CATALOG_REFERENCE_POLICY,
                        required_state_ids=[], required_reference_variant_ids=[])
    catalog = task['CATALOG']['snapshot']
    revision = task['CALL']['context_manifest']['revision']
    catalog.update(catalog_revision=revision['catalog_revision'], look_revision=revision['look_revision'])
    catalog_ref = (await cloud.put(project_id='test-project', user_id=db.user,
        content=canonical(catalog), media_type='application/json', role='catalog')).reference()
    task['CATALOG']['reference'] = catalog_ref
    saved = {'context': {'refs': {'catalog': catalog_ref}, 'revision_stamp': deepcopy(revision)}}
    board = {'run_id': run_id, 'project_id': 'test-project', 'revision_stamp': deepcopy(revision), 'slots': [
        {'frame_id': 'frame_0001', 'accepted_take_id': 'take-1',
         'acceptance': {'record': {'artifact': prior.reference()}}},
        {'frame_id': task['TARGET_FRAME']['intent']['frame_id'], 'accepted_take_id': None}]}
    original = db.select_rows
    async def select(table, *, filters, columns=None):
        if table == 'morpheuswire_production_runs':
            assert filters == {'run_id': 'eq.'+run_id, 'project_id': 'eq.test-project',
                'owner_user_id': 'eq.'+db.user, 'limit': '1'}
            return [deepcopy(saved)]
        return await original(table, filters=filters, columns=columns)
    db.select_rows = select
    db.rpc = AsyncMock(side_effect=lambda *_args, **_kwargs: deepcopy(board))
    return db, cloud, prior, task, options, envelope, saved, board


@pytest.mark.asyncio
async def test_real_preparation_compiler_and_restore_use_trusted_catalog_view():
    db, cloud, prior, task, options, envelope, _, _ = await catalog_request()
    prepared = await prepare_image_director(**options)
    assert prepared.catalog_inputs.frame_artifacts == {prior.artifact_id: prior.reference()}
    compiled = await compile_image_direction(prepared, envelope)
    assert compiled['references'][0]['artifact_id'] == prior.artifact_id
    record = prepared.record()
    assert 'catalog_inputs' not in record  # authority is re-read, never trusted from saved JSON
    ref = (await cloud.put(project_id='test-project', user_id=db.user,
        content=canonical(record), media_type='application/json', role='manifest')).reference()
    del prepared
    restored = await restore_image_director(cloud=cloud, project_id='test-project', user_id=db.user,
                                           input_reference=ref, limits=LIMITS)
    assert restored.catalog_inputs.frame_artifacts == {prior.artifact_id: prior.reference()}
    assert await compile_image_direction(restored, envelope) == compiled
    assert db.rpc.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize('damage', ['snapshot', 'run_catalog', 'run_revision', 'board_revision', 'board_run', 'unaccepted', 'future'])
async def test_untrusted_or_stale_inputs_stop_preparation(damage):
    _, _, _, task, options, _, saved, board = await catalog_request()
    if damage == 'snapshot':
        task['CATALOG']['snapshot']['entries'] = []
    elif damage == 'run_catalog':
        saved['context']['refs']['catalog'] = {}
    elif damage == 'run_revision':
        saved['context']['revision_stamp']['story_revision'] = 'changed'
    elif damage == 'board_revision':
        board['revision_stamp']['story_revision'] = 'changed'
    elif damage == 'board_run':
        board['run_id'] = str(uuid4())
    elif damage == 'unaccepted':
        board['slots'][0]['accepted_take_id'] = None
    else:
        board['slots'].reverse()
    with pytest.raises(DirectorInputError):
        await prepare_image_director(**options)


@pytest.mark.asyncio
async def test_rejected_take_can_be_observed_but_cannot_be_selected():
    from pipeline.directing.media import ImageSelection
    from pipeline.directing.reference_bindings import scheduler_bindings
    from pipeline.storyatom.contracts import HandoffContractError
    _, _, prior, task, options, envelope, _, board = await catalog_request()
    board['slots'][0]['accepted_take_id'] = None
    options['selections'] = [ImageSelection(row.reference, row.source_ids, ())
                             for row in options['selections']]
    task['CALL']['reference_candidates'] = scheduler_bindings(options['selections'])
    task['CALL']['reference_binding_ids'] = [row['binding_id'] for row in task['CALL']['reference_candidates']]
    prepared = await prepare_image_director(**options)
    assert prior.artifact_id in prepared.catalog_inputs.attached_artifacts
    assert prepared.catalog_inputs.frame_artifacts == {}
    with pytest.raises(HandoffContractError, match='BINDING_ID'):
        await compile_image_direction(prepared, envelope)


@pytest.mark.asyncio
async def test_missing_required_plate_cannot_be_replaced_by_prior_frame_ancestry():
    _, _, _, task, options, envelope, _, _ = await catalog_request()
    task['CALL']['required_state_ids'] = ['state_missing']
    prepared = await prepare_image_director(**options)
    with pytest.raises(DirectorInputError, match='Required cast-state plates were not selected'):
        await compile_image_direction(prepared, envelope)


@pytest.mark.asyncio
async def test_later_frame_uses_current_board_but_restore_rehydrates_original_revision():
    db, cloud, prior, task, options, envelope, saved, board = await catalog_request()
    original_revision = deepcopy(board['revision_stamp'])
    saved['context']['revision_stamp']['board_revision'] = 'initial-board'
    board['lane'] = {'initial_revision_stamp': deepcopy(saved['context']['revision_stamp'])}
    acceptance = {'id': 'take-1', 'run_id': board['run_id'], 'frame_id': 'frame_0001',
        'previous_revision_stamp': deepcopy(saved['context']['revision_stamp']),
        'board_revision': original_revision['board_revision'], 'predecessor_take_id': None,
        'record': {'artifact': prior.reference()}}
    original_select = db.select_rows
    async def select(table, *, filters, columns=None):
        if table == 'morpheuswire_production_frame_acceptances':
            assert filters['board_revision'] == 'eq.'+acceptance['board_revision']
            return [deepcopy(acceptance)]
        if table == 'morpheuswire_production_clip_acceptances':
            return []
        return await original_select(table, filters=filters, columns=columns)
    db.select_rows = select
    prepared = await prepare_image_director(**options)
    compiled = await compile_image_direction(prepared, envelope)
    ref = (await cloud.put(project_id='test-project', user_id=db.user,
        content=canonical(prepared.record()), media_type='application/json', role='manifest')).reference()
    board['revision_stamp']['board_revision'] = 'later-board'
    board['slots'][0]['accepted_take_id'] = None
    with pytest.raises(DirectorInputError):
        await prepare_image_director(**options)  # New work cannot use the old board.
    del prepared
    restored = await restore_image_director(cloud=cloud, project_id='test-project', user_id=db.user,
        input_reference=ref, limits=LIMITS)
    assert await compile_image_direction(restored, envelope) == compiled


@pytest.mark.asyncio
@pytest.mark.parametrize('advanced', [False, True])
async def test_video_preparation_and_restore_rebuild_reference_authority(monkeypatch, advanced):
    from pipeline.directing.contract_version import DIRECTOR_V2
    from pipeline.directing.prompts import SEMANTICS_RELEASE
    from pipeline.directing.reference_bindings import scheduler_bindings
    from pipeline.directing.video_media import prepare_video_director, restore_video_director
    from pipeline.production.board import digest
    from pipeline.storyatom.contracts import contract_call
    from tests.test_ms_video_media import setup, LIMITS as VIDEO_LIMITS
    db, cloud, _, board, frame, catalog_ref, options, put = await setup(monkeypatch)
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
        reference_candidates=candidates, reference_binding_ids=[row['binding_id'] for row in candidates],
        reference_policy=CATALOG_REFERENCE_POLICY, required_state_ids=[], required_reference_variant_ids=[])
    task['EXECUTION']['director_response_schema'] = (await contract_call(
        {'operation': 'schema', 'type': 'VideoToolDecisionV2'}))['result']
    import json
    _, raw = await cloud.read(project_id='test-project', user_id=db.user, artifact_id=catalog_ref.artifact_id)
    task['CATALOG']['snapshot'] = json.loads(raw)
    original = db.select_rows
    async def select(table, *, filters, columns=None):
        if table == 'morpheuswire_production_runs':
            assert filters['run_id'] == 'eq.'+board['run_id']
            return [{'context': {'refs': {'catalog': catalog_ref.reference()},
                                 'revision_stamp': deepcopy(board['revision_stamp'])}}]
        return await original(table, filters=filters, columns=columns)
    db.select_rows = select
    db.rpc = AsyncMock(side_effect=lambda *_args, **_kwargs: deepcopy(board))
    prepared = await prepare_video_director(**options)
    assert prepared.catalog_inputs.frame_artifacts == {frame.artifact_id: frame.reference()}
    ref = await put(prepared.record(), 'manifest')
    if advanced:
        initial = {**deepcopy(board['revision_stamp']), 'board_revision': 'initial'}
        board['lane']['initial_revision_stamp'] = initial
        acceptance = {**deepcopy(board['slots'][0]['acceptance']), 'run_id': board['run_id'],
            'frame_id': board['slots'][0]['frame_id'], 'previous_revision_stamp': initial,
            'board_revision': board['revision_stamp']['board_revision'], 'predecessor_take_id': None}
        db.clip_snapshot['slots'][0]['required_frame_ids'] = [acceptance['frame_id']]
        saved_revision = deepcopy(board['revision_stamp'])
        async def historical_select(table, *, filters, columns=None):
            if table == 'morpheuswire_production_frame_acceptances':
                return [deepcopy(acceptance)]
            if table == 'morpheuswire_production_clip_acceptances':
                return []
            if table == 'morpheuswire_production_runs':
                return [{'context': {'refs': {'catalog': catalog_ref.reference()}, 'revision_stamp': initial}}]
            return await original(table, filters=filters, columns=columns)
        db.select_rows = historical_select
        board['revision_stamp']['board_revision'] = 'later'
        board['slots'][0]['accepted_take_id'] = None
        db.clip_snapshot['revision_stamp'] = deepcopy(board['revision_stamp'])
        assert saved_revision == task['CALL']['context_manifest']['revision']
    restored = await restore_video_director(cloud=cloud, project_id='test-project', user_id=db.user,
        input_reference=ref.reference(), limits=VIDEO_LIMITS)
    assert restored.record() == prepared.record()
    assert restored.catalog_inputs == prepared.catalog_inputs
