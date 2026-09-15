"""Unpaid worker ordering/scope guards with explicit intercepted dependencies."""
import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing.media import ImageSelection
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.runtime import (
    DirectorRuntime,
    _merge_image_selections,
    run_claimed,
)
from tests.test_ms_cloud_artifacts import StorageDouble


@pytest.mark.asyncio
@pytest.mark.parametrize('message', [
    'Restored director input differs from the recorded exact input',
    'Restored video director input changed; no provider call was made',
    'Restored owner context changed',
])
async def test_paid_receipt_recovery_precedes_changed_authoring_and_expired_config(monkeypatch,tmp_path,message):
    db=StorageDouble()
    binding={'mode':'ms.director','operation':'frames','run_id':str(uuid4()),'job_id':str(uuid4()),
        'fence_token':str(uuid4()),'fence_version':1}
    monkeypatch.setenv('MORPHEUSWIRE_MS_DIRECTOR_CONTEXT',json.dumps(binding))
    monkeypatch.setenv('MORPHEUSWIRE_CURRENT_USER_ID',db.user)
    monkeypatch.delenv('XAI_API_KEY',raising=False)
    monkeypatch.delenv('REPLICATE_API_TOKEN',raising=False)
    events=[]
    async def recover(persistence,**kwargs):
        assert persistence is db and kwargs['project_id']=='test-project' and kwargs['fence_token']==binding['fence_token']
        events.append('recover-known-paid-receipt')
        return {'format':'ms.paid_recovery/v1','run_id':binding['run_id'],'results':[
            {'attempt_id':str(uuid4()),'result':{'status':'paid_response_recovered'}}], 'next_cursor':None}
    async def changed(*args,**kwargs):
        events.append('validate-current-authoring')
        raise DirectorInputError(message)
    async def forbidden(*args,**kwargs): pytest.fail('New-work executor config must not prevent recovery')
    monkeypatch.setattr('pipeline.production.recovery.recover_paid_requests',recover)
    monkeypatch.setattr('pipeline.directing.runtime.load_claimed_run',changed)
    monkeypatch.setattr('pipeline.directing.runtime.load_executor_config',forbidden)
    result=await run_claimed(db,project_dir=tmp_path/'test-project')
    assert result['status']=='needs_input' and result['diagnostic_reference']
    assert result['recovery_class'] == 'restore_input_drift' and result['retryable'] is True
    assert events==['recover-known-paid-receipt','validate-current-authoring']


def test_reused_pixels_preserve_every_source_id_and_role_in_one_attachment():
    ref={'artifact_id':'same','sha256':'a'*64}
    other={'artifact_id':'other','sha256':'b'*64}
    first=ImageSelection(ref,('frame-1',),('opening_anchor',))
    second=ImageSelection(deepcopy(ref),('frame-2',),('closing_anchor','action_beat'))
    result=_merge_image_selections([first,ImageSelection(other,('entity',),('identity',)),second])
    assert [row.reference['artifact_id'] for row in result]==['same','other']
    assert result[0].source_ids==('frame-1','frame-2')
    assert result[0].allowed_reference_roles==('opening_anchor','closing_anchor','action_beat')
    with pytest.raises(DirectorInputError,match='different cloud bytes'):
        _merge_image_selections([first,ImageSelection({**ref,'sha256':'c'*64},('frame-2',),())])


@pytest.mark.asyncio
@pytest.mark.parametrize('only,force,accepted,reason',[
    (['frame-2'],False,False,'outside this authorized retry scope'),
    (['absent'],False,False,'absent from the exact authored'),
    (['frame-1'],True,True,'revised retake authorization'),
])
async def test_retry_scope_and_forced_accepted_takes_never_start_unapproved_work(only,force,accepted,reason):
    runtime=object.__new__(DirectorRuntime)
    state={'lane':{'coverage_reference':{}},'revision_stamp':{},'slots':[
        {'frame_id':'frame-1','accepted_take_id':'take-1' if accepted else None},
        {'frame_id':'frame-2','accepted_take_id':None}]}
    runtime.board=SimpleNamespace(snapshot=AsyncMock(return_value=state))
    runtime.identity={};runtime.fence={};runtime.context={'only':only,'force':force,'refs':{'coverage':{}}}
    runtime._review=AsyncMock(return_value=None)
    runtime.read=AsyncMock(return_value={'frame_intents':[{'frame_id':'frame-1'},{'frame_id':'frame-2'}]})
    runtime._prepare_target=AsyncMock(side_effect=AssertionError('No input preparation or paid call is authorized'))
    with pytest.raises(DirectorInputError,match=reason):
        await runtime.execute_lane('frames')
    runtime._prepare_target.assert_not_awaited()


@pytest.mark.asyncio
async def test_frame_event_retry_targets_are_normalized_to_authored_frame_ids():
    runtime = object.__new__(DirectorRuntime)
    state = {'lane': {'coverage_reference': {}}, 'revision_stamp': {}, 'slots': [
        {'frame_id': 'scene_0001_001', 'accepted_take_id': 'take-1'},
        {'frame_id': 'scene_0001_003', 'accepted_take_id': None},
    ]}
    runtime.board = SimpleNamespace(snapshot=AsyncMock(return_value=state))
    runtime.identity = {}
    runtime.fence = {}
    runtime.context = {
        'only': [
            'evt_beat_scene_0001_0002_0001',
            'evt_beat_scene_0001_0002_0002',
            'evt_beat_scene_0002_0001_0001',
        ],
        'force': False,
        'refs': {'coverage': {}},
    }
    runtime.read = AsyncMock(return_value={
        'frame_intents': [{
            'frame_id': 'scene_0001_003',
            'evt_ids': [
                'evt_beat_scene_0001_0002_0001',
                'evt_beat_scene_0001_0002_0002',
                'evt_beat_scene_0002_0001_0001',
            ],
        }],
    })
    runtime._review = AsyncMock(return_value={
        'status': 'continue_proof', 'next': 'scene_0001_003',
    })

    result = await runtime.execute_lane('frames')

    assert result == {'status': 'continue_proof', 'next': 'scene_0001_003'}
    assert runtime.context['only'] == ['scene_0001_003']
    runtime._review.assert_awaited_once_with('frames', state)


@pytest.mark.asyncio
async def test_legacy_singular_evt_id_retry_targets_normalize_to_frame_ids():
    runtime = object.__new__(DirectorRuntime)
    state = {'lane': {'coverage_reference': {}}, 'revision_stamp': {}, 'slots': [
        {'frame_id': 'scene_0001_003', 'accepted_take_id': None},
    ]}
    runtime.board = SimpleNamespace(snapshot=AsyncMock(return_value=state))
    runtime.identity = {}
    runtime.fence = {}
    runtime.context = {
        'only': ['evt_beat_scene_0001_0002_0001'],
        'force': False,
        'refs': {'coverage': {}},
    }
    runtime.read = AsyncMock(return_value={
        'frame_intents': [{
            'frame_id': 'scene_0001_003',
            'evt_id': 'evt_beat_scene_0001_0002_0001',
        }],
    })
    runtime._review = AsyncMock(return_value={
        'status': 'continue_proof', 'next': 'scene_0001_003',
    })

    result = await runtime.execute_lane('frames')

    assert result == {'status': 'continue_proof', 'next': 'scene_0001_003'}
    assert runtime.context['only'] == ['scene_0001_003']


def test_frame_event_target_mapping_rejects_ambiguous_coverage():
    from pipeline.directing.runtime import _normalize_frame_only_targets

    with pytest.raises(DirectorInputError, match='multiple authored frame slots'):
        _normalize_frame_only_targets(
            ['evt_shared'],
            [
                {'frame_id': 'frame_a', 'evt_ids': ('evt_shared',)},
                {'frame_id': 'frame_b', 'evt_ids': ('evt_shared',)},
            ],
        )


def test_single_string_frame_event_target_is_not_iterated_character_by_character():
    from pipeline.directing.runtime import _normalize_frame_only_targets

    assert _normalize_frame_only_targets(
        'evt_one',
        [{'frame_id': 'frame_a', 'evt_ids': ('evt_one',)}],
    ) == ['frame_a']

@pytest.mark.asyncio
@pytest.mark.parametrize('stage,target_key,lane_key,attr', [
    ('frames', 'frame_id', 'coverage', 'board'),
    ('clips', 'clip_id', 'clip_lane', 'clips'),
])
async def test_force_continues_unaccepted_after_prior_accepts(stage, target_key, lane_key, attr):
    """Sticky forcePhase6 must not false-gate automatic_clear after prior accepts.

    Replacement still requires explicit only= naming an accepted slot (covered
    by test_retry_scope_and_forced_accepted_takes_never_start_unapproved_work).
    """
    first = 'frame-1' if stage == 'frames' else 'clip-1'
    second = 'frame-2' if stage == 'frames' else 'clip-2'
    runtime = object.__new__(DirectorRuntime)
    state = {'lane': True, 'revision_stamp': {}, 'slots': [
        {target_key: first, 'accepted_take_id': 'take-1'},
        {target_key: second, 'accepted_take_id': None}]}
    service = SimpleNamespace(snapshot=AsyncMock(return_value=state))
    setattr(runtime, attr, service)
    if stage == 'clips':
        runtime.board = SimpleNamespace()
    runtime.identity = {}
    runtime.fence = {}
    runtime.context = {
        'only': None, 'force': True, 'refs': {lane_key: {}},
        'review_policy': 'automatic_clear',
    }
    # Return after the retake gate so we do not need full prepare/capacity stubs.
    runtime._review = AsyncMock(return_value={'status': 'continue_proof', 'next': second})
    runtime._prepare_target = AsyncMock(
        side_effect=AssertionError('must not prepare before review returns'))
    result = await runtime.execute_lane(stage)
    assert result == {'status': 'continue_proof', 'next': second}
    runtime._review.assert_awaited()
    runtime._prepare_target.assert_not_awaited()
