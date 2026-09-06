"""Captured paid look values, real SDK and compiler; no provider or cloud writes."""
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.directing import video_compile
from pipeline.directing import visual_preparation as visuals
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_routes import video_payload_input
from pipeline.directing.visual_capacity import (
    renderer_constraints,
    visual_renderer_capacity,
)
from pipeline.directing.visual_preflight import preflight_visual_bible
from pipeline.production.runs import ProductionRunError
from tests.test_ms_director_media import fixture
from tests.test_ms_director_runtime import setup_runtime
from tests.test_ms_executor_config import config_fixture
from tests.test_ms_production_runs import visual_review_setup
from tests.test_ms_video_media import compiler_input
from tests.test_ms_visual_preparation import setup


def captured_bible(bible=None):
    result = deepcopy(bible or fixture('visual-bible'))
    result.update(approval='draft', unresolved_decisions=[], overrides=[], locks=[])
    result['values'] = json.loads((Path(__file__).parent / 'fixtures/ms_renderer/captured_compact_look_values.json').read_text(encoding='utf-8-sig'))
    return result


def constraints(version='v2'):
    return renderer_constraints(config_fixture(), {'artifact_id': 'executor', 'sha256': 'a'*64},
        fixture('budget'), evidence_format='ms.visual_renderer_constraints/' + version)


@pytest.mark.asyncio
async def test_sdk_valid_captured_4094_look_exceeds_total_before_any_clip_content():
    bible = captured_bible()
    before = deepcopy(bible)
    assert (await preflight_visual_bible(bible))['valid']
    historical = visual_renderer_capacity(bible, constraints('v1'))
    current = visual_renderer_capacity(bible, constraints())
    assert not historical['blocked'] and historical['format'] == 'ms.visual_renderer_capacity/v1'
    assert current['blocked'] and current['format'] == 'ms.visual_renderer_capacity/v2'
    row = current['scenes'][0]
    assert row['look_floor_characters'] == 4094
    assert row['compiler_envelope_overhead_characters'] == 416
    assert row['compiler_envelope_floor_characters'] == 4510
    assert row['profiles_fitting_look_floor'] and not row['profiles_fitting_compiler_envelope_floor']
    assert all('4510' in item['message'] and '4096' in item['message'] for item in current['issues'])
    assert bible == before


@pytest.mark.asyncio
async def test_empty_envelope_has_every_unconditional_field_of_actual_compiler(monkeypatch):
    prepared, decision = await compiler_input(monkeypatch)
    compiled = await video_compile.compile_video_direction(prepared, decision)
    body = json.loads(video_payload_input(compiled)['prompt'])
    floor = video_compile.renderer_envelope_floor(body['approved_look'])
    assert set(floor) == set(body)
    for key in ('creative_direction', 'authored_intent'):
        assert set(floor[key]) == set(body[key])
        for field, empty in floor[key].items():
            assert type(empty) is type(body[key][field])
            assert len(video_compile._json(empty)) <= len(video_compile._json(body[key][field]))
    assert floor['approved_look'] == body['approved_look']
    assert len(video_compile._json(floor)) < len(video_compile._json(body))
    assert body['visual_guidance'] == decision['selection']['visual_guidance']


@pytest.mark.asyncio
async def test_old_review_get_and_approval_use_current_envelope_guard_without_writes():
    db, runs, run, review, candidate, bible, _, put = await visual_review_setup()
    bible = captured_bible(bible)
    candidate['visual_bible_reference'] = await put(bible, 'look')
    review['candidate_reference'] = await put(candidate, 'manifest')
    config = config_fixture()
    config['expires_at'] = '2021-01-01T00:00:00Z'
    run['context']['refs']['executor_config'] = await put(config, 'manifest')
    db.run['context']['refs']['executor_config'] = run['context']['refs']['executor_config']
    checked = await runs.look_review(project_id='test-project', user_id=db.user, row=review,
        context={**run['context'], 'plan': db.plan})
    assert checked['look_preflight']['valid'] and checked['visual_bible'] == bible
    assert checked['renderer_capacity']['blocked']
    db.rpc.reset_mock()
    with pytest.raises(ProductionRunError, match='4510'):
        await runs.review(project_id='test-project', user_id=db.user, run_id=run['run_id'],
            review_id=review['id'], revision_stamp=review['revision_stamp'], decision='approved', reason='Inspect exact draft')
    db.rpc.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('decision', ['approved', 'rejected'])
async def test_worker_blocks_promotion_or_carries_exact_new_contract_repair_evidence(monkeypatch, decision):
    runtime, row, _, _ = await setup(monkeypatch, decision)
    runtime.context['plan'] = fixture('budget')
    runtime.context['plan']['repair_hold_micro_usd'] = 1_000_000
    runtime.context['refs']['executor_config'] = await runtime.put(config_fixture())
    candidate = await runtime.read(row['candidate_reference'], 'manifest')
    bible = captured_bible(await runtime.read(candidate['visual_bible_reference'], 'look'))
    candidate['visual_bible_reference'] = await runtime.put(bible, 'look')
    row['candidate_reference'] = await runtime.put(candidate)
    if decision == 'approved':
        with pytest.raises(DirectorInputError, match='4510'):
            await visuals.consume_visual_review(runtime)
    else:
        assert await visuals.consume_visual_review(runtime) is None
        assert runtime.repair['purpose'] == 'contract_repair'
        assert runtime.repair['look_preflight']['valid']
        assert runtime.repair['renderer_capacity']['format'] == 'ms.visual_renderer_capacity/v2'
        assert runtime.repair['reason'] == row['reason']
    visuals._attach.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('status', ['new', 'reserved', 'submitted', 'complete', 'accepted'])
async def test_envelope_blocks_new_or_reserved_frame_spend_and_preserves_recovery(status):
    runtime, _, _, _ = setup_runtime()
    runtime.context['plan'] = fixture('budget')
    runtime.context['refs'] = {key: {'artifact_id': key} for key in ('coverage', 'visual_bible', 'executor_config')}
    state = {'lane': {'coverage_reference': {}}, 'revision_stamp': {'board_revision': 'board-1'},
        'slots': [{'frame_id': 'frame-1', 'accepted_take_id': 'accepted' if status == 'accepted' else None}]}
    runtime.board = SimpleNamespace(snapshot=AsyncMock(return_value=state))
    runtime._review = AsyncMock(return_value=None)
    async def read(ref, role):
        return {'coverage': {'frame_intents': [{'frame_id': 'frame-1'}]},
            'executor_config': config_fixture(), 'visual_bible': captured_bible()}[ref['artifact_id']]
    runtime.read = read
    runtime.attempt_id = AsyncMock(return_value='attempt')
    runtime._attempt_exists = AsyncMock(return_value=status != 'new')
    runtime._attempt_is_reserved = AsyncMock(return_value=status == 'reserved')
    runtime._prepare_target = AsyncMock(side_effect=RuntimeError('Historical recovery reached'))
    runtime._restore_frame_director_input = AsyncMock(side_effect=RuntimeError('Historical recovery reached'))
    runtime.put = AsyncMock()
    runtime.directors = {'frames': SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock())}
    if status == 'accepted':
        assert (await runtime.execute_lane('frames'))['status'] == 'complete'
    elif status in {'submitted', 'complete'}:
        with pytest.raises(RuntimeError, match='Historical recovery reached'):
            await runtime.execute_lane('frames')
    else:
        with pytest.raises(DirectorInputError, match='4510'):
            await runtime.execute_lane('frames')
        runtime._prepare_target.assert_not_awaited()
    runtime.put.assert_not_awaited()
    runtime.directors['frames'].reserve.assert_not_awaited()
    runtime.directors['frames'].execute.assert_not_awaited()
