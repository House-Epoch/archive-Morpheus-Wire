"""Video decisions select and persist exact generated Morpheus moments."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing.moment_video import CONTRACT, validate_decision
from pipeline.directing.decision import validate_video_direction
from pipeline.directing.prompts import DirectorInputError, SEMANTICS_RELEASE
from pipeline.storyatom.contracts import HandoffContractError
from pipeline.production.video_decisions import (
    ProductionVideoDecisions,
    VideoDecisionError,
    available_moments,
    moment_reference_candidates,
    validate_selected_moments,
)


def _moments():
    return [
        {'moment_id': 'moment-1', 'position': 1, 'decision_id': 'decision-1',
         'generated_media_id': 'media-1', 'artifact_reference': {
             'artifact_id': 'frame-1', 'sha256': 'a' * 64, 'media_type': 'image/png',
             'durable_uri': 'supabase://frames/one'}, 'chronology_context': {'chr_id': 'chr-1'}},
        {'moment_id': 'moment-2', 'position': 2, 'decision_id': 'decision-2',
         'generated_media_id': 'media-2', 'artifact_reference': {
             'artifact_id': 'frame-2', 'sha256': 'b' * 64, 'media_type': 'image/png',
             'durable_uri': 'supabase://frames/two'}, 'chronology_context': {'chr_id': 'chr-2'}},
    ]


def _snapshot():
    rows = []
    for row in _moments():
        rows.append({'id': row['moment_id'], 'position': row['position'],
            'decision_reference': {'decision_id': row['decision_id']},
            'chronology_context': row['chronology_context'],
            'generated_media_id': row['generated_media_id'],
            'generated_media': {'id': row['generated_media_id'], 'record': {
                'artifact': row['artifact_reference']}}})
    return {'finished': {'decision_reference': {'decision_id': 'finished'}}, 'moments': rows}


def test_available_moments_reads_only_finished_exact_generated_facts():
    assert available_moments(_snapshot()) == _moments()
    candidates = moment_reference_candidates(_moments())
    assert candidates == [
        {'binding_id': 'ref_1', 'artifact_id': 'frame-1',
         'allowed_roles': ['previous_frame', 'opening_anchor', 'closing_anchor', 'action_beat', 'montage_cut'],
         'source_ids': ['decision-1']},
        {'binding_id': 'ref_2', 'artifact_id': 'frame-2',
         'allowed_roles': ['previous_frame', 'opening_anchor', 'closing_anchor', 'action_beat', 'montage_cut'],
         'source_ids': ['decision-2']},
    ]
    unfinished = _snapshot()
    unfinished['finished'] = None
    with pytest.raises(VideoDecisionError, match='finished Frame Director sequence'):
        available_moments(unfinished)
    mismatched = _snapshot()
    mismatched['moments'][0]['generated_media']['id'] = 'different'
    with pytest.raises(VideoDecisionError, match='exact committed selected moment'):
        available_moments(mismatched)


def test_video_selection_preserves_exact_moment_identity_order_and_anchor_roles():
    available = _moments()
    selected = validate_selected_moments([
        {'decision_id': 'decision-1', 'artifact_reference': available[0]['artifact_reference'],
         'role': 'opening_anchor'},
        {'decision_id': 'decision-2', 'artifact_reference': available[1]['artifact_reference'],
         'role': 'closing_anchor'},
    ], available)
    assert [row['moment_id'] for row in selected] == ['moment-1', 'moment-2']
    assert selected[1]['generated_media_id'] == 'media-2'
    with pytest.raises(VideoDecisionError, match='chronology order'):
        validate_selected_moments([
            {'decision_id': 'decision-2', 'artifact_reference': available[1]['artifact_reference'],
             'role': 'opening_anchor'},
            {'decision_id': 'decision-1', 'artifact_reference': available[0]['artifact_reference'],
             'role': 'closing_anchor'},
        ], available)
    with pytest.raises(VideoDecisionError, match='differs from its selected generated moment'):
        validate_selected_moments([
            {'decision_id': 'decision-1', 'artifact_reference': {'artifact_id': 'substituted'},
             'role': 'opening_anchor'}], available)


def test_video_decision_accepts_only_exact_selected_artifacts_and_480p_routes():
    moments = _moments()
    task = {'CALL': {'selected_moment_video_contract': CONTRACT,
            'available_video_moments': moments, 'context_manifest': {'revision': {'branch_id': 'branch-1'}}},
        'EXECUTION': {'operation_options': [{'route_id': 'route-i2v',
            'request_profile_id': 'xai_i2v_480p_native_v2', 'enabled': True, 'eligibility': 'eligible',
            'capability': {'operation': 'image_to_video', 'allowed_resolutions': ['480p']}}]},
        'TARGET_CLIP': {'intent': {'target_duration_ms': 5000}}}
    result = {'operation': 'image_to_video', 'selected_frame_ids': ['decision-1'],
        'references': [{'artifact_id': 'frame-1', 'role': 'opening_anchor'}],
        'target_duration_ms': 5000, 'duration_reason': 'The action fits the available five-second range.',
        'revision': {'branch_id': 'branch-1'},
        'start_condition': 'Start here.', 'end_condition': 'End here.', 'camera_motion': 'Static.',
        'performance': 'Still.', 'transition': 'Cut.', 'preserve': [], 'change': []}
    prepared = SimpleNamespace(assembled=SimpleNamespace(task_json=json.dumps(task)), attachments=[])
    decision = {'selection': {'request_profile_id': 'xai_i2v_480p_native_v2', 'route_id': 'route-i2v',
            'visual_input_mode': 'single_frame', 'board_artifact_id': None},
        'envelope': {'agent_role': 'video_director', 'status': 'ready', 'result': result}}
    assert validate_decision(prepared, decision) is decision
    decision['envelope']['result']['references'][0]['artifact_id'] = 'unknown-frame'
    with pytest.raises(DirectorInputError, match='selected generated moment'):
        validate_decision(prepared, decision)
    decision['envelope']['result']['references'][0]['artifact_id'] = 'frame-1'
    task['EXECUTION']['operation_options'][0]['capability']['allowed_resolutions'] = ['720p']
    prepared.assembled = SimpleNamespace(task_json=json.dumps(task))
    with pytest.raises(DirectorInputError, match='480p'):
        validate_decision(prepared, decision)


@pytest.mark.asyncio
async def test_current_video_rejects_paid_envelope_without_tool_wrapper_with_exact_contract_pointer():
    prepared = SimpleNamespace(assembled=SimpleNamespace(
        prompt_release=SEMANTICS_RELEASE,
        task_json=json.dumps({'CALL': {
            'director_contract_version': 'storyatom.director_semantics/v2',
            'selected_moment_video_contract': CONTRACT}})))
    # This is the shape a live paid call produced: a plausible ready envelope
    # without the required route selection and tool wrapper.
    output = {'schema_version': '2.0.0', 'status': 'ready', 'result': {},
              'context_id': 'context-1', 'errors': [], 'decision_summary': 'A clip.'}
    with pytest.raises(HandoffContractError) as error:
        await validate_video_direction(prepared, output)
    assert error.value.code == 'INVALID_SHAPE'
    assert error.value.pointer.startswith('/')


@pytest.mark.asyncio
async def test_video_decision_persistence_binds_exact_fence_and_moment_list():
    persistence = SimpleNamespace(rpc=AsyncMock(return_value={'id': 'decision'}))
    decisions = ProductionVideoDecisions(persistence)
    await decisions.append(project_id='project', user_id=str(uuid4()), run_id=str(uuid4()),
        clip_id='clip-1', position=1, intent_sha256='c' * 64,
        decision_id=str(uuid4()), turn_attempt_id=str(uuid4()),
        input_reference={'artifact_id': 'input'}, decision_reference={'artifact_id': 'output'},
        selected_moments=[{'decision_id': 'moment-1'}], revision_stamp={'board_revision': 'board-1'},
        job_id=str(uuid4()), fence_token=str(uuid4()), fence_version=4)
    assert persistence.rpc.await_args.args[0] == 'morpheuswire_append_director_video_decision'
    args = persistence.rpc.await_args.args[1]
    assert args['p_position'] == 1 and args['p_fence_version'] == 4
    assert args['p_selected_moments'] == [{'decision_id': 'moment-1'}]
