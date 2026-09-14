"""Renderer boundary: real source catalog, synthetic accepted pixels/intents.

The catalog is the unedited read-only Brass Key projection from 2026-09-05.
Source SHA a4d6f71b5eb47a1344f40f81a1535be407b419c9dc79df47515c6e4e859ca5d2.
These compiler checks do not certify story repair, published SDK or media quality.
"""
import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from pipeline.directing import video_compile as module
from pipeline.directing.media import ImageSelection
from pipeline.directing.prompts import VIDEO_SPEC
from pipeline.directing.prompts import SEMANTICS_RELEASE
from pipeline.directing.video_media import prepare_video_director
from pipeline.directing.video_routes import (
    VideoProfileError,
    video_operation_options,
    video_payload_input,
)
from pipeline.production.visual_board import build_visual_board
from tests.test_ms_video_media import compiler_input, setup

CATALOG = Path(__file__).parent/'fixtures/ms_video/brass_key_catalog.json'
VARIANTS = ['state_mara_harbor_exchange', 'state_ivo_dusk_counter_holding_key',
    'state_clerk_working_at_counter', 'crd_dockworkers', 'mode_brass_key_held', 'loc_harbor_counter']


def replace_task(prepared, task):
    return replace(prepared, assembled=replace(prepared.assembled, task_json=json.dumps(task)))


async def real_catalog_input(monkeypatch):
    prepared, decision = await compiler_input(monkeypatch)
    task = json.loads(prepared.assembled.task_json)
    task['CATALOG']['snapshot'] = json.loads(CATALOG.read_text(encoding='utf-8'))
    variants = {v['variant_id']: (e, v) for e in task['CATALOG']['snapshot']['entries'] for v in e['variants']}
    metadata = task['MEDIA']['artifacts'][0]
    components = list(dict.fromkeys(cid for variant in VARIANTS for cid in variants[variant][1]['component_ids']))
    metadata.update(variant_ids=VARIANTS, component_ids=components,
        entity_ids=[variants[v][0]['entity_id'] for v in VARIANTS],
        state_ids=[cid for cid in components if cid.startswith('state_')])
    intent = task['TARGET_CLIP']['intent']
    intent.update(required_variant_ids=VARIANTS, eligible_variant_ids=VARIANTS)
    task['EXECUTION']['operation_options'] = video_operation_options(evidence={'xai_i2v_480p_native_v2': {
        'account_access': True, 'budget_authorized': True, 'transport_canary_passed': True,
        'tariff_revision': 'tariff_v1', 'capability_revision': 'cap_v1'}})
    return replace_task(prepared, task), decision, task


@pytest.mark.asyncio
async def test_real_six_subject_catalog_fits_without_losing_facts_look_or_state_mapping(monkeypatch):
    prepared, decision, task = await real_catalog_input(monkeypatch)
    original = prepared.assembled.task_json
    result = await module.compile_video_direction(prepared, decision)
    prompt = video_payload_input(result)['prompt']
    body = json.loads(prompt)
    assert len(prompt) <= 4096
    visual = body['visual_inputs_in_order'][0]
    assert visual['canonical_source_ids'] == ['frame_0002']  # subjects come from accepted metadata
    assert visual['state_ids'] == task['MEDIA']['artifacts'][0]['state_ids']
    subjects = {row['entity_id']: row for row in visual['pictured_subjects']}
    expected = {e['entity_id']: e['display_name'] for e in task['CATALOG']['snapshot']['entries']}
    assert {key: row['display_name'] for key, row in subjects.items()} == {
        key: expected[key] for key in ('cast_mara', 'cast_ivo', 'cast_clerk', 'crd_dockworkers', 'prop_brass_key', 'loc_harbor_counter')}
    assert subjects['prop_brass_key']['variants'] == [{'variant_id': 'mode_brass_key_held',
        'component_ids': ['prop_brass_key', 'mode_brass_key_held']}]
    assert body['approved_look'] == task['LOOK']['snapshot']['values']
    assert body['visual_guidance'] == decision['selection']['visual_guidance']
    assert body['authored_intent']['constraints'] == task['TARGET_CLIP']['intent']['constraints']
    assert body['authored_intent']['required_progression'] == task['TARGET_CLIP']['intent']['required_progression']
    assert 'description' not in subjects['cast_mara'] and prepared.assembled.task_json == original
    assert 'Adult human male' in original
    assert module.preflight_video_renderer(prepared)['profiles'][0]['fits_immutable_floor']


@pytest.mark.asyncio
async def test_semantics_six_subject_fat_catalog_stays_within_seedance_ceiling(monkeypatch):
    prepared, decision, task = await real_catalog_input(monkeypatch)
    sentinel = 'CANONICAL_DESCRIPTION_NOT_FOR_PROVIDER_' * 200
    for entry in task['CATALOG']['snapshot']['entries']:
        entry['description'] = sentinel
    task['LOOK']['snapshot']['values']['shape_material_grammar'] = [sentinel]
    task['CALL']['prompt_release'] = SEMANTICS_RELEASE
    task['EXECUTION'].pop('renderer_projection', None)
    task['EXECUTION'].pop('director_renderer_prompt', None)
    prepared = replace(prepared, assembled=replace(prepared.assembled,
        prompt_release=SEMANTICS_RELEASE, task_json=json.dumps(task)))
    decision['selection'].update(route_id='seedance.reference_to_video.v2',
        request_profile_id='seedance_references_v2', visual_input_mode='reference_set')
    decision['envelope']['result']['operation'] = 'reference_to_video'
    decision['envelope']['result']['references'][0]['role'] = 'action_beat'
    result = await module.compile_video_direction(prepared, decision)
    prompt = video_payload_input(result)['prompt']
    assert len(prompt) <= 2000
    assert sentinel not in prompt


@pytest.mark.asyncio
async def test_explicit_source_and_intent_locks_and_exact_speech_are_not_compressed(monkeypatch):
    prepared, decision, task = await real_catalog_input(monkeypatch)
    task['STORY_SLICE']['authored_sources'] = [{'object_id': 'cast_ivo', 'fields': {'color': {'eyes': 'gray'}},
        'body': '', 'locked': ['color', 'absent_field']}]
    timing = [{'utterance_id': 'dlg_2', 'start_ms': 500, 'end_ms': 1500, 'delivery': 'Quiet and certain.'}]
    task['STORY_SLICE']['utterances'] = [{'utterance_id': 'dlg_2', 'text': 'I will be here.', 'speaker_id': 'cast_ivo'}]
    task['TARGET_CLIP']['intent']['base_design']['dialogue_timing'] = timing
    decision['envelope']['result']['dialogue_timing'] = timing
    result = await module.compile_video_direction(replace_task(prepared, task), decision)
    body = json.loads(video_payload_input(result)['prompt'])
    assert body['dialogue_verbatim'] == [{**timing[0], 'text': 'I will be here.', 'speaker_id': 'cast_ivo'}]
    assert {'source_id': 'cast_ivo', 'field': 'color', 'value': {'eyes': 'gray'}} in body['render_locks']
    assert {'source_id': 'cast_ivo', 'field': 'absent_field', 'absent': True} in body['render_locks']
    assert next(row for row in body['render_locks'] if row.get('pointer') == '/base_design/dialogue_timing')['value'] == timing
    assert body['render_locks'][0]['reason'] == task['TARGET_CLIP']['intent']['locks'][0]['reason']


@pytest.mark.asyncio
@pytest.mark.parametrize('field', ['constraints', 'approved_look', 'source_lock'])
async def test_immutable_floor_blocks_before_director_and_final_compile_never_trims(monkeypatch, field):
    prepared, decision, task = await real_catalog_input(monkeypatch)
    exact = 'retain this exact constraint. ' * 200
    if field == 'constraints':
        task['TARGET_CLIP']['intent']['constraints'].append(exact)
    elif field == 'approved_look':
        task['LOOK']['snapshot']['values']['forbidden_treatments'].append(exact)
    else:
        task['STORY_SLICE']['authored_sources'] = [{'object_id': 'cast_ivo', 'fields': {'description': exact},
            'body': '', 'locked': ['description']}]
    trial = replace_task(prepared, task)
    with pytest.raises(VideoProfileError, match='Source-owner replan'):
        module.preflight_video_renderer(trial)
    with pytest.raises(VideoProfileError, match='no content was dropped'):
        await module.compile_video_direction(trial, decision)
    assert exact in trial.assembled.task_json


@pytest.mark.asyncio
async def test_board_renderer_view_keeps_order_geometry_and_actual_subjects(monkeypatch):
    _, _, board, snapshot, _, catalog, options, _ = await setup(monkeypatch)
    derived = await build_visual_board(board=board, project_id='test-project', user_id=board.cloud.client.user,
        run_id=snapshot['run_id'], expected_revision=snapshot['revision_stamp'], frame_ids=['frame_0002'],
        catalog_reference=catalog.reference(), purpose='provider_guidance', columns=1)
    reference = {key: derived['board'][key] for key in ('artifact_id', 'sha256', 'media_type', 'durable_uri')}
    options['selections'].append(ImageSelection(reference, ('frame_0002',), ('storyboard',)))
    options['board_provenance_references'] = [derived['provenance']]
    prepared = await prepare_video_director(**options)
    decision = json.loads((VIDEO_SPEC/'example-ready.json').read_text(encoding='utf-8'))
    decision['selection'].update(route_id='xai.reference_to_video.v2', request_profile_id='xai_r2v_480p_native_v2',
        visual_input_mode='storyboard', board_artifact_id=reference['artifact_id'])
    decision['envelope']['result']['references'][0].update(artifact_id=reference['artifact_id'], role='storyboard')
    monkeypatch.setattr(module, 'validate_video_direction', AsyncMock(side_effect=lambda _prepared, value: value))
    result = await module.compile_video_direction(prepared, decision)
    body = json.loads(video_payload_input(result)['prompt'])
    cell = body['visual_inputs_in_order'][0]['board']['cells_in_reading_order'][0]
    for key in ('cell_id', 'frame_id', 'chr_ids', 'state_ids', 'bbox'):
        assert cell[key] == derived['board']['cells'][0][key]
    assert {row['entity_id'] for row in cell['pictured_subjects']} == set(derived['board']['cells'][0]['entity_ids'])
    assert 'source_sha256' not in cell and 'acceptance_id' not in cell
    assert derived['board']['cells'][0]['source_sha256'] in prepared.assembled.task_json


@pytest.mark.asyncio
@pytest.mark.parametrize('profile,operation,mode,role,path,alias', [
    ('seedance_i2v_v2', 'image_to_video', 'single_frame', 'opening_anchor', 'input.image', None),
    ('seedance_references_v2', 'reference_to_video', 'reference_set', 'action_beat', 'input.reference_images[0]', '[Image1]')])
async def test_seedance_provider_input_paths_and_aliases_match_exact_payload(monkeypatch, profile, operation, mode, role, path, alias):
    prepared, decision = await compiler_input(monkeypatch)
    # An intentionally concise authored look for the 2,000-character profile;
    # no production look or locked field is automatically rewritten.
    task = json.loads(prepared.assembled.task_json)
    task['LOOK']['snapshot']['values'].update(medium='2D', shape_material_grammar=['Matte.'],
        camera_grammar=['Eye level.'], lighting_grammar=['Soft.'], palette_roles=[],
        grade_intent=['Muted.'], animation_grammar=['Held poses.'], forbidden_treatments=['Neon.'], output_color_space='sRGB')
    prepared = replace_task(prepared, task)
    decision = deepcopy(decision)
    decision['selection'].update(route_id='seedance.' + operation + '.v2', request_profile_id=profile, visual_input_mode=mode)
    decision['selection']['visual_guidance'] = 'Use the image for appearance.'
    decision['envelope']['result'].update(camera_motion='Hold.', performance='Recognition, then hold.')
    decision['envelope']['result']['operation'] = operation
    decision['envelope']['result']['references'][0]['role'] = role
    result = await module.compile_video_direction(prepared, decision)
    body = json.loads(video_payload_input(result)['prompt'])
    visual = body['visual_inputs_in_order'][0]
    assert visual['provider_input_path'] == path and visual.get('provider_alias') == alias
    payload = result['payload']['input']
    assert ('reference_images' in payload) == (mode == 'reference_set')
    assert ('image' in payload) == (mode == 'single_frame')
