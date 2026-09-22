"""A delivered invalid frame direction is superseded by one live-prompt attempt."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

import json

from pipeline.directing.runtime import (
    DirectorRuntime,
    live_emit_clip_attempt_id,
    reservation_rule,
    settled_frame_director_contract_failure,
)


def _prepared(sha: str):
    assembled = SimpleNamespace(instruction_sha256=sha)
    return SimpleNamespace(assembled=assembled, record=lambda: {'instruction_sha256': sha})


def _paid(*, status='needs_input', attempt_status='complete', outcome='delivered', repair='contract_repair'):
    return {
        'status': status,
        'reason': 'storyatom_stale_context',
        'repair_classification': repair,
        'upstream_code': 'STALE_CONTEXT',
        'field_path': '/context_id',
        'runtime_classification': {
            'class': 'contract_validation',
            'repairability': 'contract_repair_required',
            'code': 'storyatom_stale_context',
        },
        'attempt': {'id': 'd346dcf8-896c-5376-9a6d-2a7bd227c12b', 'status': attempt_status, 'outcome': outcome},
    }


@pytest.mark.parametrize('paid,expected', [
    (_paid(), True),
    (_paid(attempt_status='reserved'), False),
    (_paid(outcome='provider_failed', repair='provider_execution_repair'), False),
    (_paid(status='direction_ready'), False),
    ({'status': 'needs_input', 'reason': 'stop-before-render', 'attempt': {'status': 'complete', 'outcome': 'delivered'}}, False),
])
def test_settled_frame_contract_failure_gate(paid, expected):
    assert settled_frame_director_contract_failure(paid) is expected


def test_reservation_rule_names_the_money_fuse():
    assert reservation_rule(RuntimeError('production_target_attempt_limit')) == 'production_target_attempt_limit'
    assert reservation_rule(RuntimeError('production_spending_limit')) == 'production_spending_limit'
    assert reservation_rule(RuntimeError('other')) is None


def _runtime():
    runtime = DirectorRuntime.__new__(DirectorRuntime)
    runtime.identity = {'project_id': 'project', 'user_id': str(uuid4()), 'run_id': str(uuid4())}
    runtime.context = {**runtime.identity, 'usage_job_id': str(uuid4())}
    runtime.fence = {'job_id': str(uuid4()), 'fence_token': str(uuid4()), 'fence_version': 1}
    runtime.config = {'director': {'model': 'grok-4.7'}}
    runtime.repair = None
    return runtime


@pytest.mark.asyncio
async def test_frame_prompt_remint_reserves_one_contract_repair_under_the_live_instruction(monkeypatch):
    runtime = _runtime()
    recorded = _prepared('a' * 64)
    live = _prepared('b' * 64)
    runtime._prepare_target = AsyncMock(return_value=live)
    runtime.attempt_id = AsyncMock(return_value='remint-attempt')
    runtime._attempt_exists = AsyncMock(return_value=False)
    runtime.put = AsyncMock(return_value={'artifact_id': 'live-input'})
    route = object()
    monkeypatch.setattr('pipeline.directing.runtime.director_route', lambda config: route)
    director = SimpleNamespace(
        reserve=AsyncMock(),
        execute=AsyncMock(return_value={'status': 'direction_ready', 'attempt': {'id': 'remint-attempt'},
                                        'output_reference': {'artifact_id': 'new-direction'}}),
        restore_input=AsyncMock(),
    )
    runtime.directors = {'frames': director}

    adopted = await runtime._frame_prompt_remint(
        _paid(), restored=recorded, target='frame_scene_0001_0001', revision={'board_revision': 'b'},
        intent={'frame_id': 'frame_scene_0001_0001'}, state={'slots': []}, index=0)

    assert adopted['attempt_id'] == 'remint-attempt'
    assert adopted['input_ref'] == {'artifact_id': 'live-input'}
    assert adopted['prepared'] is live
    runtime.attempt_id.assert_awaited_once_with('frame_scene_0001_0001_prompt_' + ('b' * 16), 'director', {'board_revision': 'b'})
    director.reserve.assert_awaited_once()
    reserve = director.reserve.await_args.kwargs
    assert reserve['attempt_id'] == 'remint-attempt'
    assert reserve['repair'] is True and reserve['purpose'] == 'contract_repair'
    assert reserve['route'] is route
    assert reserve['input_reference'] == {'artifact_id': 'live-input'}
    director.execute.assert_awaited_once()
    assert director.execute.await_args.kwargs['attempt_id'] == 'remint-attempt'
    director.restore_input.assert_not_awaited()
    runtime._prepare_target.assert_awaited_once()
    assert runtime._prepare_target.await_args.args[0] == 'frames'


@pytest.mark.asyncio
async def test_clip_prompt_remint_binds_the_unpaid_hold_before_the_new_director(monkeypatch):
    runtime = _runtime()
    sha = 'b' * 64
    task = {'CALL': {'decision_id': 'old'}, 'EXECUTION': {},
            'CONTINUITY': {'observation_artifacts': []}}
    live = SimpleNamespace(
        assembled=SimpleNamespace(instruction_sha256=sha, task_json=json.dumps(task)),
        selection_records=(), required_visual_artifact_ids=(),
        video_sample_references=(), board_provenance_references=(),
        record=lambda: {'format': 'morpheus.video_director_input/v2', 'instruction_sha256': sha})
    runtime._prepare_target = AsyncMock(return_value=live)
    runtime.attempt_id = AsyncMock()
    runtime._attempt_exists = AsyncMock(return_value=False)
    runtime.put = AsyncMock(return_value={'artifact_id': 'live-clip-input', 'sha256': 'c' * 64})
    runtime.client = SimpleNamespace(rpc=AsyncMock(return_value={}))
    runtime.cloud = object()
    runtime.limits = object()
    route = object()
    monkeypatch.setattr('pipeline.directing.runtime.director_route', lambda config: route)
    monkeypatch.setattr('pipeline.production.board.canonical', lambda value: b'{}')
    prepared = AsyncMock(return_value=live)
    monkeypatch.setattr('pipeline.directing.video_media.prepare_video_director', prepared)
    frames = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(), restore_input=AsyncMock())
    predecessor = 'd346dcf8-896c-5376-9a6d-2a7bd227c12b'
    expected = live_emit_clip_attempt_id(predecessor, sha)
    clips = SimpleNamespace(
        reserve=AsyncMock(),
        execute=AsyncMock(return_value={'status': 'direction_ready', 'attempt': {'id': expected},
                                        'output_reference': {'artifact_id': 'new-clip-direction'}}),
        restore_input=AsyncMock(),
    )
    runtime.directors = {'frames': frames, 'clips': clips}
    paid = _paid()
    paid.update(upstream_code='INVALID_DIRECTOR_CONTENT', field_path='/selection',
                output_reference={'artifact_id': 'settled-direction'})

    adopted = await runtime._frame_prompt_remint(
        paid, restored=_prepared('a' * 64), target='clip_scene_0001', revision={'board_revision': 'b'},
        intent={'clip_id': 'clip_scene_0001'}, state={'slots': []}, index=4, stage='clips')

    assert adopted['attempt_id'] == expected
    runtime.attempt_id.assert_not_awaited()
    runtime.client.rpc.assert_awaited_once()
    assert runtime.client.rpc.await_args.args[0] == 'morpheuswire_bind_clip_director_rewrite'
    assert runtime.client.rpc.await_args.args[1]['p_predecessor_id'] == predecessor
    assert runtime.client.rpc.await_args.args[1]['p_attempt_id'] == expected
    feedback = prepared.await_args.kwargs['task']['EXECUTION']['compiler_feedback']
    assert feedback['format'] == 'ms.director_contract_repair/v1'
    assert feedback['field_path'] == '/selection'
    assert feedback['upstream_code'] == 'INVALID_DIRECTOR_CONTENT'
    assert 'route_id' in feedback['instruction']
    assert 'visual_guidance' in feedback['instruction']
    assert 'never null' in feedback['instruction']
    frames.reserve.assert_not_awaited()
    clips.reserve.assert_awaited_once()
    assert clips.reserve.await_args.kwargs['attempt_id'] == expected
    assert clips.reserve.await_args.kwargs['purpose'] == 'contract_repair'
    clips.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_frame_prompt_remint_keeps_the_recorded_reply_when_the_prompt_matches():
    runtime = _runtime()
    same = _prepared('c' * 64)
    runtime._prepare_target = AsyncMock(return_value=same)
    runtime.attempt_id = AsyncMock()
    runtime.directors = {'frames': SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock())}

    assert await runtime._frame_prompt_remint(
        _paid(), restored=same, target='frame_scene_0001_0001', revision={},
        intent={}, state={}, index=0) is None
    runtime.attempt_id.assert_not_awaited()
    runtime.directors['frames'].reserve.assert_not_awaited()


@pytest.mark.asyncio
async def test_frame_prompt_remint_resumes_the_new_attempt_without_a_second_reserve():
    runtime = _runtime()
    runtime._prepare_target = AsyncMock(return_value=_prepared('d' * 64))
    runtime.attempt_id = AsyncMock(return_value='remint-attempt')
    runtime._attempt_exists = AsyncMock(return_value=True)
    runtime._stored_request = AsyncMock(return_value={'input_reference': {'artifact_id': 'stored-live'}})
    runtime.put = AsyncMock()
    resumed = _prepared('d' * 64)
    director = SimpleNamespace(
        reserve=AsyncMock(),
        restore_input=AsyncMock(return_value=resumed),
        execute=AsyncMock(return_value={'status': 'needs_input', 'reason': 'storyatom_stale_context',
                                        'attempt': {'id': 'remint-attempt', 'status': 'complete', 'outcome': 'delivered'}}),
    )
    runtime.directors = {'frames': director}

    adopted = await runtime._frame_prompt_remint(
        _paid(), restored=_prepared('a' * 64), target='frame_scene_0001_0001', revision={'board_revision': 'b'},
        intent={}, state={}, index=0)

    director.reserve.assert_not_awaited()
    runtime.put.assert_not_awaited()
    director.execute.assert_awaited_once()
    assert director.execute.await_args.kwargs['attempt_id'] == 'remint-attempt'
    assert adopted['prepared'] is resumed
    assert adopted['input_ref'] == {'artifact_id': 'stored-live'}
    runtime._stored_request.assert_awaited_once_with(
        'remint-attempt', category='agent', target_id='frame_scene_0001_0001:director')


@pytest.mark.asyncio
async def test_frame_prompt_remint_stops_on_the_spend_rule_without_a_provider_call(monkeypatch):
    runtime = _runtime()
    monkeypatch.setattr('pipeline.directing.runtime.director_route', lambda config: object())
    runtime._prepare_target = AsyncMock(return_value=_prepared('e' * 64))
    runtime.attempt_id = AsyncMock(return_value='remint-attempt')
    runtime._attempt_exists = AsyncMock(return_value=False)
    runtime.put = AsyncMock(return_value={'artifact_id': 'live-input'})
    director = SimpleNamespace(
        reserve=AsyncMock(side_effect=RuntimeError('production_spending_limit')),
        execute=AsyncMock(),
    )
    runtime.directors = {'frames': director}

    adopted = await runtime._frame_prompt_remint(
        _paid(), restored=_prepared('a' * 64), target='frame_scene_0001_0001', revision={},
        intent={}, state={}, index=0)

    assert adopted['directed']['status'] == 'needs_input'
    assert adopted['directed']['reason'] == 'production_spending_limit'
    director.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_execute_lane_adopts_the_remint_instead_of_pending_the_replay(monkeypatch, tmp_path):
    runtime = _runtime()
    runtime.project_dir = tmp_path
    runtime.context.update(refs={'coverage': {}}, review_policy='automatic_clear')
    state = {'lane': {'review_policy': 'automatic_clear'}, 'revision_stamp': {'board_revision': 'b'},
             'slots': [{'frame_id': 'frame_scene_0001_0001', 'accepted_take_id': None}]}
    runtime.board = SimpleNamespace(snapshot=AsyncMock(return_value=state))
    runtime._review = AsyncMock(return_value=None)
    runtime.read = AsyncMock(return_value={'frame_intents': [{'frame_id': 'frame_scene_0001_0001'}]})
    runtime.attempt_id = AsyncMock(return_value='original-attempt')
    runtime._attempt_exists = AsyncMock(return_value=True)
    runtime._attempt_is_reserved = AsyncMock(return_value=False)
    recorded = _prepared('a' * 64)
    runtime._restore_frame_director_input = AsyncMock(return_value=recorded)
    runtime.put = AsyncMock(return_value={'artifact_id': 'stored'})
    runtime._pending = AsyncMock(return_value={'status': 'needs_input', 'reason': 'from-remint'})
    original = _paid()
    director = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value=original))
    runtime.directors = {'frames': director}
    runtime.renderers = {'frames': SimpleNamespace()}
    adopted = {'directed': {'status': 'needs_input', 'reason': 'from-remint', 'attempt': {'id': 'remint-attempt'}},
               'prepared': _prepared('b' * 64), 'input_ref': {'artifact_id': 'live-input'},
               'attempt_id': 'remint-attempt'}
    runtime._frame_prompt_remint = AsyncMock(return_value=adopted)
    monkeypatch.setattr('pipeline.directing.runtime.director_route', lambda config: object())

    result = await runtime.execute_lane('frames')

    assert result == {'status': 'needs_input', 'reason': 'from-remint'}
    runtime._pending.assert_awaited_once()
    assert runtime._pending.await_args.args[0] is adopted['directed']
    director.reserve.assert_not_awaited()
    director.execute.assert_awaited_once()
    assert director.execute.await_args.kwargs['attempt_id'] == 'original-attempt'


@pytest.mark.asyncio
async def test_clip_video_reserve_names_the_held_director(monkeypatch, tmp_path):
    """A contract-repair successor does not retarget the unpaid observation."""
    runtime = _runtime()
    runtime.project_dir = tmp_path
    predecessor = '887a063c-d537-5d6d-b307-9c9c798b708f'
    successor = '6734bfc6-a1fe-5529-b361-b88a184c5858'
    runtime.context.update(refs={'clip_lane': {}}, review_policy='automatic_clear')
    state = {'lane': {'review_policy': 'automatic_clear'}, 'revision_stamp': {'board_revision': 'b'},
             'slots': [{'clip_id': 'clip-5', 'accepted_take_id': None}]}
    runtime.clips = SimpleNamespace(snapshot=AsyncMock(return_value=state))
    runtime._review = AsyncMock(return_value=None)
    runtime.read = AsyncMock(return_value={'clip_intents': [{'clip_id': 'clip-5'}]})
    runtime.attempt_id = AsyncMock(side_effect=lambda target, role, revision: {
        'director': predecessor, 'render': 'media-id', 'observer': 'observer-id'}[role])
    runtime._attempt_exists = AsyncMock(side_effect=lambda attempt_id: attempt_id == predecessor)
    runtime._attempt_is_reserved = AsyncMock(return_value=False)
    runtime._restore_clip_director_input = AsyncMock(return_value=_prepared('a' * 64))
    runtime.put = AsyncMock(return_value={'artifact_id': 'stored'})
    seen = {}

    async def ensure(**kwargs):
        seen.update(kwargs)
        raise RuntimeError('stop-after-hold-check')

    runtime._ensure_observer_affordability = ensure
    director = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value=_paid()))
    runtime.directors = {'clips': director}
    runtime.renderers = {'clips': SimpleNamespace(reserve=AsyncMock())}
    successor_reply = {'status': 'direction_ready', 'attempt': {'id': successor},
                       'output_reference': {'artifact_id': 'successor-direction'}}
    runtime._frame_prompt_remint = AsyncMock(return_value={
        'directed': successor_reply, 'prepared': _prepared('b' * 64),
        'input_ref': {'artifact_id': 'live-input'}, 'attempt_id': successor})
    compiled = {'request_profile_id': 'profile', 'timing': {'target_duration_ms': 4000}, 'references': []}
    decision = {'envelope': {'result': {'operation': 'image_to_video'}}}
    monkeypatch.setattr('pipeline.directing.runtime.preflight_video_renderer', lambda prepared: None)
    monkeypatch.setattr('pipeline.directing.runtime.director_route', lambda config: object())
    monkeypatch.setattr('pipeline.directing.video_direction_repair.compile_with_repairs', AsyncMock(return_value={
        'status': 'ready', 'prepared': _prepared('b' * 64), 'directed': successor_reply,
        'decision': decision, 'compiled': compiled}))
    runtime.config['videos'] = [{'request_profile_id': 'profile', 'tariff': {}}]

    with pytest.raises(RuntimeError, match='stop-after-hold-check'):
        await runtime.execute_lane('clips')

    assert seen['director_id'] == predecessor
    assert seen['media_id'] == 'media-id'
    assert seen['stage'] == 'clips'
    director.reserve.assert_not_awaited()
    runtime.renderers['clips'].reserve.assert_not_awaited()
