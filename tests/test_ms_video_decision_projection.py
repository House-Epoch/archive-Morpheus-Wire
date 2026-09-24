"""Compatibility projection copies only immutable selected-moment facts."""
import json
from copy import deepcopy
from types import SimpleNamespace

import pytest

from pipeline.directing.video_decision_projection import project_paid_video_decision


def specimen():
    task = {'CALL': {'selected_moment_video_contract': 'morpheus.selected_moment_video/v1',
        'available_video_moments': [{'decision_id': 'frame-one',
            'chronology_context': {'chr_id': 'chr-one'}}]},
        'TARGET_CLIP': {'intent': {'format': 'morpheus.video_assignment/v1',
            'clip_id': 'clip-one', 'chr_ids': []}},
        'STORY_SLICE': {'complete_chronology_ids': ['chr-one']}, 'CONTINUITY': {}}
    prepared = SimpleNamespace(assembled=SimpleNamespace(
        prompt_release='ms.director-semantics/2.0.3', task_json=json.dumps(task)))
    response = {'envelope': {'status': 'ready', 'result': {'clip_id': 'clip-one',
        'selected_frame_ids': ['frame-one'], 'chr_ids': [],
        'previous_clip_artifact_id': None, 'transition': 'No incoming transition; begin here.'}}}
    return prepared, response, task


def test_project_only_authoritative_chronology_and_first_clip_transition():
    prepared, response, _ = specimen()
    original = deepcopy(response)
    projected, paths = project_paid_video_decision(prepared, response)
    assert paths == ['/envelope/result/chr_ids', '/envelope/result/transition']
    assert projected['envelope']['result']['chr_ids'] == ['chr-one']
    assert projected['envelope']['result']['transition'] == 'continue'
    assert response == original


@pytest.mark.parametrize('change', ['foreign_moment', 'foreign_chr', 'prior_clip',
    'unknown_transition', 'authored_lane', 'different_clip', 'missing_moment_chr'])
def test_projection_refuses_unproven_or_creative_changes(change):
    prepared, response, task = specimen()
    if change == 'foreign_moment':
        response['envelope']['result']['selected_frame_ids'] = ['another-frame']
    elif change == 'foreign_chr':
        task['STORY_SLICE']['complete_chronology_ids'] = ['another-chr']
    elif change == 'prior_clip':
        response['envelope']['result']['chr_ids'] = ['chr-one']
        response['envelope']['result']['previous_clip_artifact_id'] = 'prior-artifact'
    elif change == 'unknown_transition':
        response['envelope']['result']['chr_ids'] = ['chr-one']
        response['envelope']['result']['transition'] = 'wipe left'
    elif change == 'authored_lane':
        task['TARGET_CLIP']['intent']['format'] = 'storyatom.clip_intent/v2'
    elif change == 'different_clip':
        response['envelope']['result']['clip_id'] = 'another-clip'
    elif change == 'missing_moment_chr':
        task['CALL']['available_video_moments'][0]['chronology_context'] = {}
    prepared.assembled.task_json = json.dumps(task)
    assert project_paid_video_decision(prepared, response) is None
