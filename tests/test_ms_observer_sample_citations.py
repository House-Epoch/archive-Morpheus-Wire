import json
from types import SimpleNamespace

import pytest

from pipeline.directing.observer import PaidObserver, RELEASE
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_samples import VideoEvidenceLimits
from tests.test_ms_cloud_artifacts import StorageDouble
from tests.test_ms_director_media import LIMITS, fixture


@pytest.mark.asyncio
async def test_decoded_sample_citations_bind_the_actual_image_to_its_source_time():
    observer = PaidObserver(StorageDouble(), transport=None, limits=VideoEvidenceLimits(LIMITS))
    task = {'TARGET': {'observation_id': 'o1', 'artifact': {'artifact_id': 'clip1'},
        'intent_id': 'clip_1', 'modality': 'sampled_video'},
        'CALL': {'context_manifest': {'context_manifest_id': 'ctx1'}},
        'EVIDENCE': {'samples': [{'artifact': {'artifact_id': 'sample1'}, 'timestamp_ms': 1500}]}}
    prepared = SimpleNamespace(assembled=SimpleNamespace(task_json=json.dumps(task), prompt_release=RELEASE),
        attachments=(SimpleNamespace(artifact=SimpleNamespace(artifact_id='sample1')),))
    result = fixture('observation')
    result.update(observation_id='o1', artifact_id='clip1', intent_id='clip_1', context_manifest_id='ctx1',
        modality='sampled_video', recommendation='review', uncertainties=['Only supplied samples; coverage limited.'])
    result['evidence'][0].update(artifact_id='sample1', timestamp_ms=1500)
    await observer.validate_output(prepared, result)
    result['evidence'].append({'evidence_id': 'measured', 'artifact_id': 'clip1', 'timestamp_ms': None,
        'description': 'Measured complete source duration is 3042 ms.'})
    await observer.validate_output(prepared, result)
    result['evidence'][0]['timestamp_ms'] = 1000
    with pytest.raises(DirectorInputError, match='decoded source time'):
        await observer.validate_output(prepared, result)
    result['evidence'][0].update(artifact_id='unseen', timestamp_ms=1500)
    with pytest.raises(DirectorInputError, match='outside its supplied images'):
        await observer.validate_output(prepared, result)
