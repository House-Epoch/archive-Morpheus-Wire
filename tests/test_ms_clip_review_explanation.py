"""Authenticated review projection over synthetic cloud bytes; no live UI claim."""
import hashlib
import json
from copy import deepcopy
from types import MethodType, SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing.prompts import VIDEO_SPEC
from pipeline.directing.video_routes import compile_video_request
from pipeline.production.runs import ProductionRuns
from tests.test_ms_production_run_routes import harness  # noqa: F401


@pytest.fixture
def clip_review(request, monkeypatch):
    client, service, spawn, run_id, deps = request.getfixturevalue('harness')
    blobs = {}

    def put(value, role='manifest'):
        raw = json.dumps(value).encode()
        reference = {'artifact_id': str(uuid4()), 'sha256': hashlib.sha256(raw).hexdigest()}
        artifact = SimpleNamespace(reference=lambda: deepcopy(reference), role=role,
            media_type='application/json', bucket='test', object_key=reference['artifact_id'])
        blobs[reference['artifact_id']] = (artifact, raw)
        return deepcopy(reference)

    decision = json.loads((VIDEO_SPEC/'example-ready.json').read_text(encoding='utf-8'))
    decision['selection'].update(route_id='xai.image_to_video.v2', request_profile_id='xai_i2v_480p_native_v2')
    decision['selection']['visual_guidance'] += '\nKeep the full instruction: <script>do not execute</script> & "quoted".'
    direction = decision['envelope']['result']
    revision = direction['revision']
    request = compile_video_request(request_profile_id=decision['selection']['request_profile_id'],
        prompt='Synthetic exact renderer request.', references=[{'artifact_id': direction['references'][0]['artifact_id'],
            'role': 'opening_anchor', 'sha256': 'a'*64, 'media_type': 'image/png', 'uri': 'https://storage.example/opening.png'}],
        selected_frame_ids=direction['selected_frame_ids'], target_duration_ms=direction['target_duration_ms'],
        expected_artifact_ids=[direction['references'][0]['artifact_id']], branch_revision=revision,
        visual_input_mode='single_frame')
    video_ref = put({}, 'clip')
    observation = {'artifact_id': video_ref['artifact_id'], 'intent_id': direction['clip_id'],
        'context_manifest_id': direction['context_manifest_id'], 'summary': 'Samples only.', 'uncertainties': ['Audio not inspected.']}
    observation_ref = put(observation, 'observation')
    candidate = {'format': 'ms.director_review/v1', 'stage': 'clips', 'target_id': direction['clip_id'],
        'revision_stamp': revision, 'artifact_reference': video_ref, 'observation_reference': observation_ref,
        'acceptance': {'clip_id': direction['clip_id'], 'expected_revision_stamp': revision,
            'artifact_reference': video_ref, 'observation_reference': observation_ref,
            'direction_reference': put(decision, 'observation'), 'request_reference': put(request)}}
    review = {'id': str(uuid4()), 'run_id': run_id, 'stage': 'clips', 'target_id': direction['clip_id'],
        'revision_stamp': revision, 'candidate_reference': put(candidate), 'decision': 'pending'}

    async def cloud_read(**kwargs):
        assert kwargs['project_id'] == 'test-project' and kwargs['user_id'] == deps.current_actor_id()
        return blobs[kwargs['artifact_id']]

    service.cloud.read = AsyncMock(side_effect=cloud_read)
    service._json = MethodType(ProductionRuns._json, service)
    service.client.create_signed_url = AsyncMock(return_value='https://storage.example/exact-clip.mp4')
    service.client.select_rows = AsyncMock(return_value=[])
    service.budget = SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': revision, 'plan': {}}))
    service.reviews = AsyncMock(return_value=[review])
    # The v2 SDK is covered in its own suite; this route test isolates exact
    # cloud identity and the authenticated API projection from subprocess setup.
    schema = AsyncMock()
    monkeypatch.setattr('pipeline.production.runs.contract_call', schema)
    return client, service, spawn, deps, f'/api/projects/test-project/production-runs/{run_id}', review, candidate, decision, request, put, schema


def test_clip_review_preserves_complete_decision_from_exact_cloud_references(clip_review):
    client, service, spawn, _, url, _, candidate, decision, _, _, schema = clip_review
    response = client.get(url)
    assert response.status_code == 200, response.text
    item = response.json()['reviews'][0]
    assert item['video_direction'] == decision
    assert item['renderer'] == {'provider': 'xai', 'model': 'grok-imagine-video-1.5',
        'request_profile_id': 'xai_i2v_480p_native_v2', 'route_id': 'xai.image_to_video.v2', 'operation': 'image_to_video'}
    assert 'payload' not in item and 'request' not in item
    ids = {call.kwargs['artifact_id'] for call in service.cloud.read.await_args_list}
    assert candidate['acceptance']['direction_reference']['artifact_id'] in ids
    assert candidate['acceptance']['request_reference']['artifact_id'] in ids
    schema.assert_any_await({'operation': 'validate', 'type': 'VideoToolDecision', 'value': decision})
    spawn.assert_not_awaited()


@pytest.mark.parametrize('mismatch', ['candidate_target', 'acceptance_media', 'direction_clip', 'direction_revision',
    'direction_context', 'direction_summary', 'request_profile', 'request_revision', 'direction_hash'])
def test_clip_review_rejects_borrowed_or_changed_explanation(clip_review, mismatch):
    client, _, spawn, _, url, review, candidate, decision, request, put, _ = clip_review
    if mismatch == 'candidate_target':
        candidate['target_id'] = 'another-clip'
    elif mismatch == 'acceptance_media':
        candidate['acceptance']['artifact_reference'] = {'artifact_id': 'another-video'}
    elif mismatch.startswith('direction_'):
        if mismatch == 'direction_hash':
            candidate['acceptance']['direction_reference']['sha256'] = 'f'*64
        else:
            result = decision['envelope']['result']
            if mismatch == 'direction_clip':
                result['clip_id'] = 'another-clip'
            elif mismatch == 'direction_revision':
                result['revision'] = {**result['revision'], 'board_revision': 'other-board'}
            elif mismatch == 'direction_context':
                result['context_manifest_id'] = 'another-context'
            else:
                result['decision_summary'] = 'Other decision.'
            candidate['acceptance']['direction_reference'] = put(decision, 'observation')
    else:
        # Both changes remain valid compiled requests, but belong to a
        # different selected renderer/revision than this review's direction.
        profile_id = 'seedance_i2v_v2' if mismatch == 'request_profile' else request['request_profile_id']
        revision = request['branch_revision'] if mismatch == 'request_profile' else {**request['branch_revision'], 'board_revision': 'other-board'}
        request = compile_video_request(request_profile_id=profile_id, prompt='Other request.',
            references=request['references'], selected_frame_ids=request['selected_frame_ids'], target_duration_ms=5000,
            expected_artifact_ids=[item['artifact_id'] for item in request['references']], branch_revision=revision,
            visual_input_mode='single_frame')
        candidate['acceptance']['request_reference'] = put(request)
    review['candidate_reference'] = put(candidate)
    response = client.get(url)
    assert response.status_code == 409, response.text
    assert 'video_direction' not in response.json()
    spawn.assert_not_awaited()


def test_clip_explanation_is_not_read_without_authenticated_owner(clip_review):
    client, service, _, deps, url, *_ = clip_review
    object.__setattr__(deps, 'current_actor_id', lambda: '')
    assert client.get(url).status_code == 401
    service.cloud.read.assert_not_awaited()


def test_stale_review_does_not_borrow_current_renderer_explanation(clip_review):
    client, service, _, _, url, review, *_ = clip_review
    review['revision_stamp'] = {**review['revision_stamp'], 'board_revision': 'stale-board'}
    response = client.get(url)
    assert response.status_code == 200
    assert response.json()['reviews'][0]['current'] is False
    assert 'video_direction' not in response.json()['reviews'][0]
    service.cloud.read.assert_not_awaited()
