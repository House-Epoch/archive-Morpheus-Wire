"""Evidence allowlists prevent fabricated citations without changing paid history."""
from copy import deepcopy
import json

import pytest
from jsonschema import Draft202012Validator

from pipeline.directing.observed_state import (
    EVIDENCE_CONTRACT, SCHEMA, output_schema, schema_for_evidence, validate_observation,
)
from pipeline.directing.prompts import DirectorInputError, ROOT
from tests.test_ms_observed_state import observation


@pytest.mark.asyncio
@pytest.mark.parametrize('group', ['characters', 'props', 'camera', 'lighting', 'continuity'])
async def test_mixed_valid_and_fabricated_claim_evidence_rejected_without_mutation(group):
    value = observation()
    claim = {'value': 'observed feature', 'certainty': 'observed',
        'evidence_artifact_ids': [value['evidence'][0]['artifact_id'], 'fabricated']}
    value['observed_state'][group] = {'entity': {'feature': claim}} if group in {'characters', 'props'} else {'feature': claim}
    original = deepcopy(value)
    with pytest.raises(DirectorInputError, match='unavailable evidence'):
        await validate_observation(value, require_state=True)
    assert value == original


def test_closed_schema_covers_all_claim_groups_without_mutating_legacy_schema():
    original = deepcopy(SCHEMA)
    schema = schema_for_evidence({'seen'})
    for group in ('characters', 'props', 'camera', 'lighting', 'continuity'):
        properties = schema['properties'][group]['additionalProperties']
        claim = properties['additionalProperties'] if group in {'characters', 'props'} else properties
        assert claim['properties']['evidence_artifact_ids']['items']['enum'] == ['seen']
    assert schema['properties']['ending_evidence_artifact_ids']['items']['enum'] == ['seen']
    assert schema['properties']['uncertainties'] == SCHEMA['properties']['uncertainties']
    assert schema['properties']['do_not_assume'] == SCHEMA['properties']['do_not_assume']
    assert SCHEMA == original
    legacy = json.loads((ROOT/'vendors/story_atom/storyatom/contracts/handoff-v1.schema.json').read_text(encoding='utf-8'))
    untouched = deepcopy(legacy)
    assert 'enum' not in output_schema(legacy)['$defs']['ObservationEvidence']['properties']['artifact_id']
    assert output_schema(legacy, {'seen'})['$defs']['ObservationEvidence']['properties']['artifact_id']['enum'] == ['seen']
    assert legacy == untouched


@pytest.mark.asyncio
@pytest.mark.parametrize('closed', [False, True])
@pytest.mark.parametrize('video', [False, True])
async def test_exact_cloud_observer_restore_and_clip_source_citations(closed, video):
    from pipeline.directing.contract_version import DIRECTOR_V2
    from pipeline.directing.media import AttachedImage
    from pipeline.directing.observer import PaidObserver, prepare_observer, restore_observer
    from pipeline.directing.video_samples import VideoEvidenceLimits
    from pipeline.production.artifacts import CloudArtifacts
    from pipeline.production.board import canonical
    from tests.test_ms_director_media import LIMITS, fixture, pixels, setup_inputs
    db, cloud, raw, prior, _, task = await setup_inputs(size=(32, 24))
    if closed:
        task['CALL']['observer_evidence_contract'] = EVIDENCE_CONTRACT
    intent = fixture('clip-intent') if video else task['TARGET_FRAME']['intent']
    intent.update(schema_version='2.0.0', director_contract_version=DIRECTOR_V2)
    if video:
        task.pop('TARGET_FRAME')
        task['TARGET_CLIP'] = {'intent': intent}
    task['BOARDS'] = {'cataloged_original_id': 'not_actually_attached'}
    attachment = AttachedImage(prior, ('frame_0001',), ('previous_frame',), 32, 24, raw)
    attachments = [attachment.manifest()]
    if closed and not video:
        page_raw = pixels('yellow', (32, 24))
        page = await cloud.put(project_id='test-project', user_id=db.user, content=page_raw,
            media_type='image/png', role='catalog_page')
        attachments.append(AttachedImage(page, ('catalog_page_1',), (), 32, 24, page_raw).manifest())
        task['CALL']['visual_input_contract'] = 'catalog-originals/v1'
        task['BOARDS'] = {'rolling_scene': {'reference_catalog': {'panels': [{'artifact_id': prior.artifact_id}]}}}
    original = {'format': 'morpheus.video_director_input/v2' if video else 'morpheus.director_input/v1',
        'task_json': json.dumps(task), 'attachments': attachments}
    source = await cloud.put(project_id='test-project', user_id=db.user, content=canonical(original),
        media_type='application/json', role='manifest')
    generated = await cloud.put(project_id='test-project', user_id=db.user,
        content=b'synthetic video source' if video else pixels('green', (32, 24)),
        media_type='video/mp4' if video else 'image/png', role='clip' if video else 'frame')
    evidence_ref = None
    if video:
        sample = await cloud.put(project_id='test-project', user_id=db.user, content=pixels('blue', (32, 24)),
            media_type='image/png', role='video_sample')
        evidence = {'format': 'morpheus.video_samples/v1', 'source': generated.reference(),
            'clip_id': intent['clip_id'], 'audio_inspected': False, 'limitations': ['One synthetic decoded sample.'],
            'samples': [{'artifact': sample.reference(), 'timestamp_ms': 1000}]}
        evidence_ref = (await cloud.put(project_id='test-project', user_id=db.user, content=canonical(evidence),
            media_type='application/json', role='manifest')).reference()
    limits = VideoEvidenceLimits(LIMITS)
    prepared = await prepare_observer(cloud=cloud, project_id='test-project', user_id=db.user,
        director_input_reference=source.reference(), artifact_reference=generated.reference(),
        observation_id='closed_evidence_test', limits=limits, observation_evidence_reference=evidence_ref)
    schema = json.loads(next(line for line in prepared.assembled.instruction.splitlines() if line.startswith('{"$defs":')))
    artifact_property = schema['$defs']['ObservationEvidence']['properties']['artifact_id']
    if closed:
        assert set(artifact_property['enum']) == (
            {prior.artifact_id, sample.artifact_id, generated.artifact_id} if video
            else {page.artifact_id, generated.artifact_id})
        if not video:
            assert prior.artifact_id not in artifact_property['enum']
        assert 'not_actually_attached' not in artifact_property['enum']
    else:
        assert 'enum' not in artifact_property
        assert 'Evidence artifact IDs are a closed set' not in prepared.assembled.instruction
    saved = await cloud.put(project_id='test-project', user_id=db.user, content=canonical(prepared.record()),
        media_type='application/json', role='manifest')
    expected = prepared.record()
    del prepared, cloud
    replacement = CloudArtifacts(db, namespace='test-director')
    restored = await restore_observer(cloud=replacement, project_id='test-project', user_id=db.user,
        input_reference=saved.reference(), limits=limits)
    assert restored.record() == expected
    result = observation()
    result.update(observation_id='closed_evidence_test', artifact_id=generated.artifact_id,
        intent_id=intent['clip_id' if video else 'frame_id'],
        context_manifest_id=task['CALL']['context_manifest']['context_manifest_id'],
        modality='sampled_video' if video else 'still', recommendation='review',
        uncertainties=['Only one decoded sample was inspected.'] if video else [])
    result['evidence'][0].update(artifact_id=generated.artifact_id, timestamp_ms=1000 if video else None)
    state = result['observed_state']
    state.update(kind='clip_ending' if video else 'frame', ending_evidence_artifact_ids=[generated.artifact_id] if video else [])
    state['props']['prop_key']['location']['evidence_artifact_ids'] = [generated.artifact_id]
    assert not list(Draft202012Validator(schema).iter_errors(result))
    observer = PaidObserver(db, transport=None, limits=limits, namespace='test-director')
    await observer.validate_output(restored, result)
