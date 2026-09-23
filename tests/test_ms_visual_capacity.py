"""Exact cloud look/executor identity and conservative renderer capacity; no spend."""
import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.directing import intent_authoring as owner
from pipeline.directing import visual_preparation as visuals
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_compile import _json
from pipeline.directing.visual_capacity import (
    check_runtime_look_capacity,
    renderer_constraints,
    visual_renderer_capacity,
)
from pipeline.directing.visual_preflight import preflight_visual_bible
from pipeline.production.board import canonical, digest
from pipeline.production.runs import ProductionRunError
from tests.test_ms_director_media import fixture
from tests.test_ms_executor_config import config_fixture
from tests.test_ms_story_owner import LIMITS, inputs
from tests.test_ms_visual_preparation import setup


def large_bible():
    bible = fixture('visual-bible')
    bible.update(approval='draft', unresolved_decisions=[], overrides=[], locks=[])
    bible['values']['lighting_grammar'] = ['Preserve the exact warm lamp. ' * 200]
    return bible


def constraints(config=None, plan=None):
    return renderer_constraints(config if config is not None else config_fixture(),
        {'artifact_id': 'test-executor', 'sha256': 'a'*64}, plan or fixture('budget'))


@pytest.mark.asyncio
async def test_valid_exact_look_can_fail_separate_capacity_without_truncation():
    bible = large_bible()
    before = deepcopy(bible)
    semantic = await preflight_visual_bible(bible)
    evidence = visual_renderer_capacity(bible, constraints())
    assert semantic['valid'] and evidence['blocked'] and evidence['available']
    assert evidence['bible_sha256'] == digest(bible) and bible == before
    assert all(row['look_floor_characters'] == len(_json({'approved_look': bible['values']})) for row in evidence['scenes'])
    assert {row['code'] for row in evidence['issues']} == {'VISUAL_RENDERER_CAPACITY'}
    assert evidence['complete_prompt_check_required'] and not evidence['automatic_acceptance']


@pytest.mark.parametrize('operation,pointer', [('replace', '/values/lighting_grammar'),
    ('clear', '/values/lighting_grammar'), ('replace', '/values/lighting_grammar/0'),
    ('replace', '/values')])
def test_shortening_overrides_exclude_whole_field_from_bound_only(operation, pointer):
    bible = large_bible()
    scene = fixture('budget')['scene_allocations'][0]['scene_id']
    bible['overrides'] = [{'scope_id': scene, 'operation': operation, 'pointer': pointer,
        'value': ['Lamp.'], 'reason': 'Explicit source-owned replacement.'}]
    before = deepcopy(bible)
    result = visual_renderer_capacity(bible, constraints())
    row = next(row for row in result['scenes'] if row['scene_id'] == scene)
    assert row['profiles_fitting_look_floor']
    assert 'lighting_grammar' in row['excluded_from_lower_bound_only']
    assert bible == before


@pytest.mark.asyncio
async def test_current_sdk_rejects_nested_override_even_though_floor_is_conservative():
    bible = large_bible()
    bible['overrides'] = [{'scope_id': 'scene_01', 'operation': 'replace',
        'pointer': '/values/lighting_grammar/0', 'value': 'Lamp.', 'reason': 'Nested example.'}]
    checked = await preflight_visual_bible(bible)
    assert not checked['valid'] and any(row['code'] == 'LOOK_POINTER' for row in checked['issues'])


def test_append_and_other_scene_replacement_do_not_reduce_this_scene_floor():
    bible = large_bible()
    bible['overrides'] = [{'scope_id': 'other-scene', 'operation': 'replace',
        'pointer': '/values/lighting_grammar', 'value': 'Lamp.', 'reason': 'Other scene only.'},
        {'scope_id': 'scene_01', 'operation': 'append', 'pointer': '/values/lighting_grammar',
        'value': 'More light.', 'reason': 'Invalid append still cannot shrink it.'}]
    evidence = visual_renderer_capacity(bible, constraints())
    assert evidence['blocked'] and all(not row['excluded_from_lower_bound_only'] for row in evidence['scenes'])


def test_still_only_and_unavailable_profiles_are_distinct_from_capacity_failure():
    plan = {**fixture('budget'), 'video_attempt_cap': 0}
    still = visual_renderer_capacity(large_bible(), renderer_constraints(None, None, plan))
    assert not still['applicable'] and not still['blocked'] and still['available'] is None
    config = config_fixture(); config['videos'] = []
    missing = visual_renderer_capacity(large_bible(), constraints(config))
    assert missing['blocked'] and not missing['available']
    assert [row['code'] for row in missing['issues']] == ['VISUAL_RENDERER_UNAVAILABLE']


def test_only_frozen_eligible_profiles_and_exact_serializer_determine_bounds():
    config = config_fixture()
    config['expires_at'] = '2021-01-01T00:00:00Z'
    result = constraints(config)
    assert result['executor_expires_at'] == config['expires_at']
    assert result['profiles'] == [{'request_profile_id': 'xai_i2v_480p_native_v2', 'maximum_characters': 4096}]
    bible = large_bible(); bible['values']['lighting_grammar'] = '灯光“温暖”'
    evidence = visual_renderer_capacity(bible, result)
    assert evidence['scenes'][0]['look_floor_characters'] == len(_json({'approved_look': bible['values']}))
    config['videos'][0]['transport_canary_passed'] = False
    assert constraints(config)['profiles'] == []


@pytest.mark.asyncio
@pytest.mark.parametrize('version', ['v1', 'v2'])
async def test_new_owner_exact_constraints_restore_and_tampering_fails(monkeypatch, version):
    db, cloud, runtime, sdk = await inputs(monkeypatch)
    runtime.update(phase='visuals', budget_plan=fixture('budget'))
    async def prepare(request):
        assert request['operation'] == 'prepare_visual_development'
        return {'result': {'instruction': 'Exact original owner instructions.', 'response_schema': {},
            'task': {'runtime_context': request['context']['runtime_context'], 'context_manifest': {}}}}
    sdk.side_effect = prepare
    async def put(value):
        return (await cloud.put(project_id='test-project', user_id=db.user, content=canonical(value),
            role='manifest', media_type='application/json')).reference()
    config = config_fixture(); config['expires_at'] = '2021-01-01T00:00:00Z'
    runtime['renderer_prompt_constraints'] = renderer_constraints(config, await put(config), runtime['budget_plan'],
        evidence_format='ms.visual_renderer_constraints/' + version)
    runtime['rejected_visual_draft'] = large_bible()
    runtime['owner_review_reason'] = 'Preserve every requirement using concise equivalent values.'
    runtime['visual_renderer_repair_diagnostics'] = visual_renderer_capacity(
        runtime['rejected_visual_draft'], runtime['renderer_prompt_constraints'])
    prepared = await owner.prepare_story_owner(cloud=cloud, project_id='test-project', user_id=db.user,
        runtime_context=runtime, limits=LIMITS)
    assert 'look-only fit is insufficient' in prepared.assembled.instruction
    assert 'visual_repair_diagnostics' not in runtime
    ref = await put(prepared.record())
    restored = await owner.restore_story_owner(cloud=cloud, project_id='test-project', user_id=db.user,
        input_reference=ref, limits=LIMITS)
    assert restored == prepared
    bound = json.loads(prepared.assembled.task_json)['OWNER_REQUEST']['task']['runtime_context']
    assert bound['rejected_visual_draft'] == runtime['rejected_visual_draft']
    runtime['renderer_prompt_constraints']['profiles'][0]['maximum_characters'] += 1
    with pytest.raises(DirectorInputError, match='exact frozen executor'):
        await owner.prepare_story_owner(cloud=cloud, project_id='test-project', user_id=db.user,
            runtime_context=runtime, limits=LIMITS)


@pytest.mark.asyncio
async def test_still_only_runtime_does_not_require_video_evidence_or_read_any_artifact():
    runtime = SimpleNamespace(context={'plan': {'video_attempt_cap': 0}}, read=AsyncMock())
    assert await check_runtime_look_capacity(runtime) == {'applicable': False, 'blocked': False}
    runtime.read.assert_not_awaited()
