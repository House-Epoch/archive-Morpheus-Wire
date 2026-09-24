"""Unpaid worker ordering/scope guards with explicit intercepted dependencies."""
import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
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


def test_catalog_selection_normalizes_repeated_entity_variant_and_component_ids():
    ref={'artifact_id':'catalog-plate','sha256':'a'*64}
    result=_merge_image_selections([ImageSelection(ref,
        ('prop_lantern','mode_lantern_lit','prop_lantern','mode_lantern_lit'),
        ('identity','identity'))])
    assert result[0].source_ids==('prop_lantern','mode_lantern_lit')
    assert result[0].allowed_reference_roles==('identity',)


def frame_turn_runtime(*, moments, finished=False, only=None):
    runtime = object.__new__(DirectorRuntime)
    stamp = {'board_revision': 'board-1'}
    snapshot = {'revision_stamp': stamp, 'moments': moments, 'finished': finished}
    runtime.identity = {'project_id': 'project-1', 'user_id': 'owner-1', 'run_id': 'run-1'}
    runtime.context = {'revision_stamp': stamp, 'plan': {'runaway_request_fuse': 4}, 'only': only}
    runtime.board = SimpleNamespace(director_moment_snapshot=AsyncMock(return_value=snapshot))
    runtime._ensure_default_video_lane = AsyncMock()
    runtime.result = Mock(return_value={'status': 'complete', 'stage': 'frames'})
    runtime.read = AsyncMock(side_effect=AssertionError('retry guard must run before reading or paying'))
    runtime.directors = {'frames': SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock())}
    runtime.renderers = {'frames': SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock())}
    return runtime


@pytest.mark.asyncio
@pytest.mark.parametrize('only,force', [(['decision-1'], False), (['decision-1'], True), (['event-1'], False)])
async def test_retry_cannot_create_or_replace_a_generated_selected_moment(only, force):
    runtime = frame_turn_runtime(moments=[{
        'id': 'moment-1', 'position': 1, 'generated_media_id': 'media-1',
        'decision_reference': {'decision_id': 'decision-1'},
    }], only=only)
    runtime.context['force'] = force

    with pytest.raises(DirectorInputError, match='no unresolved selected decision'):
        await runtime.execute_lane('frames')

    runtime.directors['frames'].reserve.assert_not_awaited()
    runtime.directors['frames'].execute.assert_not_awaited()
    runtime.renderers['frames'].reserve.assert_not_awaited()
    runtime.renderers['frames'].execute.assert_not_awaited()
    runtime.read.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('only', [['different-decision'], ['evt_beat_scene_0001_0002_0001']])
async def test_retry_scope_must_name_the_exact_unresolved_selected_decision(only):
    runtime = frame_turn_runtime(moments=[{
        'id': 'moment-1', 'position': 1, 'generated_media_id': None,
        'decision_reference': {'decision_id': 'decision-current'},
    }], only=only)

    with pytest.raises(DirectorInputError, match='no unresolved selected decision'):
        await runtime.execute_lane('frames')

    runtime.directors['frames'].reserve.assert_not_awaited()
    runtime.renderers['frames'].execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_finished_frame_sequence_reuses_durable_generated_media_without_review():
    runtime = frame_turn_runtime(moments=[{
        'id': 'moment-1', 'position': 1, 'generated_media_id': 'media-1',
        'decision_reference': {'decision_id': 'decision-1'},
    }], finished=True)

    result = await runtime.execute_lane('frames')

    assert result == {'status': 'complete', 'stage': 'frames'}
    runtime._ensure_default_video_lane.assert_awaited_once()
    runtime.directors['frames'].reserve.assert_not_awaited()
    runtime.renderers['frames'].execute.assert_not_awaited()
    assert runtime.board.director_moment_snapshot.await_args.kwargs == runtime.identity
