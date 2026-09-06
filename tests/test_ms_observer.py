import base64
import json

import pytest

from pipeline.directing.media import prepare_image_director
from pipeline.directing.observer import PaidObserver, prepare_observer, restore_observer
from pipeline.directing.paid import request_for
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_samples import VideoEvidenceLimits
from pipeline.production.board import canonical
from tests.test_ms_director_media import LIMITS, args, fixture, pixels, setup_inputs
from tests.test_ms_paid_director import route


@pytest.mark.asyncio
async def test_observer_gets_generated_pixels_and_restores_exact_cloud_input():
    db, cloud, _, prior, observation, task = await setup_inputs(size=(32, 24))
    task['CALL']['execution_mode'] = 'production'
    director = await prepare_image_director(**args(db, cloud, prior, observation, task))
    record = await cloud.put(project_id='test-project', user_id=db.user,
        content=canonical(director.record()), media_type='application/json', role='manifest')
    generated = await cloud.put(project_id='test-project', user_id=db.user,
        content=pixels('green', (32, 24)), media_type='image/png', role='frame')
    limits = VideoEvidenceLimits(LIMITS)
    prepared = await prepare_observer(cloud=cloud, project_id='test-project', user_id=db.user,
        director_input_reference=record.reference(), artifact_reference=generated.reference(),
        observation_id='observation_target', limits=limits)
    actual = prepared.messages()[1]['content'][2]['image_url']['url']
    assert base64.b64decode(actual.split(',', 1)[1]) == pixels('green', (32, 24))
    request = request_for(prepared, record.reference(), route())
    assert request.record['target_id'] == 'frame_0002:observer'
    assert request.record['format'] == 'morpheus.paid_observer/v1'
    assert request.payload['stream']
    manifest = await cloud.put(project_id='test-project', user_id=db.user, content=canonical(prepared.record()),
        media_type='application/json', role='manifest')
    restored = await restore_observer(cloud=cloud, project_id='test-project', user_id=db.user,
        input_reference=manifest.reference(), limits=limits)
    assert restored.record() == prepared.record()
    model_result = fixture('observation')
    model_result.update(observation_id='observation_target', artifact_id=generated.artifact_id,
        intent_id='frame_0002', context_manifest_id=task['CALL']['context_manifest']['context_manifest_id'])
    model_result['evidence'][0]['artifact_id'] = generated.artifact_id
    observer = PaidObserver(db, transport=None, limits=limits, namespace=cloud.namespace)
    await observer.validate_output(prepared, model_result)
    model_result['artifact_id'] = prior.artifact_id
    with pytest.raises(DirectorInputError, match='exact target'):
        await observer.validate_output(prepared, model_result)


@pytest.mark.asyncio
async def test_sampled_observer_cannot_claim_full_video_or_automatic_acceptance():
    from types import SimpleNamespace

    from tests.test_ms_cloud_artifacts import StorageDouble
    db = StorageDouble()
    observer = PaidObserver(db, transport=None, limits=VideoEvidenceLimits(LIMITS), namespace='test-observer')
    task = {'TARGET': {'observation_id': 'o1', 'artifact': {'artifact_id': 'clip1'}, 'intent_id': 'clip_1',
                       'modality': 'sampled_video'},
        'CALL': {'context_manifest': {'context_manifest_id': 'ctx1'}},
        'EVIDENCE': {'samples': [{'timestamp_ms': 1000}]}}
    prepared = SimpleNamespace(assembled=SimpleNamespace(task_json=json.dumps(task)))
    result = fixture('observation')
    result.update(observation_id='o1', artifact_id='clip1', intent_id='clip_1', context_manifest_id='ctx1',
                  modality='sampled_video', recommendation='review', uncertainties=['Only one frame; no audio.'])
    result['evidence'][0].update(artifact_id='clip1', timestamp_ms=1000)
    await observer.validate_output(prepared, result)
    result['recommendation'] = 'accept'
    with pytest.raises(DirectorInputError, match='uncertainty and review'):
        await observer.validate_output(prepared, result)
    result['recommendation'] = 'review'
    result['evidence'][0]['timestamp_ms'] = 2000
    with pytest.raises(DirectorInputError, match='absent from its actual samples'):
        await observer.validate_output(prepared, result)
