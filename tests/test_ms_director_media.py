"""Real SDK/decoder/input builder with synthetic cloud bytes; no LLM calls."""
import base64
import hashlib
import json
from copy import deepcopy
from dataclasses import replace
from io import BytesIO
from unittest.mock import AsyncMock

import pytest
from PIL import Image

from pipeline.directing.media import (
    DirectorMediaLimits,
    ImageSelection,
    prepare_image_director,
    restore_image_director,
)
from pipeline.directing.director_cache import image_parts, live_call_from_user_content
from pipeline.directing.prompts import ROOT, DirectorInputError, assemble
from pipeline.production.artifacts import ArtifactError, CloudArtifacts
from tests.test_ms_cloud_artifacts import StorageDouble
from tests.test_ms_director_release import task

LIMITS = DirectorMediaLimits(8, 1_000_000, 4_000_000, 1_000_000)


def fixture(name):
    value = json.loads((ROOT / f'vendors/story_atom/tests/fixtures/ms_handoff/valid-{name}.json').read_text())
    # Story Atom owns the shared FrameDirection shape. Morpheus prompt release
    # 1.1 adds renderer_prompt as a local production extension, so synthetic
    # Morpheus tests must extend the vendor fixture without mutating the vendor
    # fixture itself or weakening the production validator.
    if name == 'agent-envelope' and isinstance(value.get('result'), dict):
        result = value['result']
        result['renderer_prompt'] = (
            None if result.get('operation') == 'reuse'
            else 'Synthetic exact renderer prompt for Morpheus contract testing.'
        )
    return value


def pixels(color='red', size=(16, 12)):
    out = BytesIO()
    Image.new('RGB', size, color).save(out, format='PNG')
    return out.getvalue()


async def setup_inputs(*, color='red', role='frame', observation_changes=None, size=(16, 12)):
    db = StorageDouble()
    cloud = CloudArtifacts(db, namespace='test-director')
    raw = pixels(color, size)
    prior = await cloud.put(project_id='test-project', user_id=db.user, content=raw, media_type='image/png', role=role)
    observation = fixture('observation')
    observation['artifact_id'] = prior.artifact_id
    observation['evidence'][0]['artifact_id'] = prior.artifact_id
    observation.update(observation_changes or {})
    receipt = await cloud.put(project_id='test-project', user_id=db.user,
        content=json.dumps(observation).encode(), media_type='application/json', role='observation')
    value = task('image_director')
    value['PROJECT'] = {'project_id': 'test-project'}
    intent = fixture('frame-intent')
    value['TARGET_FRAME'] = {'intent': intent, 'intent_sha256': hashlib.sha256(
        json.dumps(intent, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest(),
        'pinned_references': None}
    manifest = fixture('context')
    for field in ('required_ids', 'loaded_ids', 'prior_accepted_artifact_ids'):
        manifest[field] = [prior.artifact_id if item == 'asset_frame_0001' else item for item in manifest[field]]
    value['CALL']['context_manifest'] = manifest
    return db, cloud, raw, prior, receipt, value


def args(db, cloud, prior, receipt, value):
    return {'cloud': cloud, 'project_id': 'test-project', 'user_id': db.user, 'task': value,
        'selections': [ImageSelection(prior.reference(), ('frame_0001',), ('previous_frame',))],
        'observation_references': [receipt.reference()], 'required_visual_artifact_ids': [prior.artifact_id], 'limits': LIMITS}


@pytest.mark.asyncio
async def test_actual_prior_pixels_reach_multimodal_transport_without_observer_output():
    db, cloud, raw, prior, receipt, value = await setup_inputs()
    options = args(db, cloud, prior, receipt, value)
    options['observation_references'] = []
    value['CALL']['context_manifest']['observation_ids'] = []
    prepared = await prepare_image_director(**options)
    messages = prepared.messages()
    sent = messages[1]['content']
    loaded = live_call_from_user_content(sent)
    image = image_parts(sent)[0]
    assert base64.b64decode(image['image_url']['url'].split(',', 1)[1]) == raw
    assert image['image_url']['detail'] == 'high'
    assert loaded['MEDIA']['artifacts'][0]['sha256'] == hashlib.sha256(raw).hexdigest()
    assert loaded['MEDIA']['artifacts'][0]['source_ids'] == ['frame_0001']
    assert not loaded.get('CONTINUITY', {}).get('observations')
    assert 'observation_artifacts' not in loaded.get('CONTINUITY', {})
    assert prepared.assembled.instruction == assemble('image_director', value).instruction
    # The exact durable input record is resumable by artifact ID, with no
    # data URLs or local scratch paths; pixel transport stays out of logs.
    assert 'data:image' not in json.dumps(prepared.record())
    assert 'content=' not in repr(prepared.attachments[0])
    value['USER_NOTES']['text'] = 'mutated after preparation'
    assert 'mutated after preparation' not in prepared.assembled.task_json


@pytest.mark.asyncio
async def test_missing_prior_is_rejected_even_when_not_repeated_in_required_visual_ids():
    db, cloud, _, prior, receipt, value = await setup_inputs()
    options = args(db, cloud, prior, receipt, value)
    options['selections'] = []
    read = AsyncMock(wraps=cloud.read)
    cloud.read = read
    with pytest.raises(DirectorInputError, match='Required visual context'):
        await prepare_image_director(**options)
    read.assert_not_awaited()


@pytest.mark.asyncio
async def test_explicit_required_catalog_reference_cannot_be_omitted():
    db, cloud, _, prior, receipt, value = await setup_inputs()
    options = args(db, cloud, prior, receipt, value)
    options['required_visual_artifact_ids'] = ['required-identity-artifact']
    with pytest.raises(DirectorInputError, match='Required visual context'):
        await prepare_image_director(**options)


@pytest.mark.asyncio
async def test_stale_prior_selection_fails_and_new_context_changes_input_digest():
    db, cloud, _, prior, receipt, value = await setup_inputs()
    first = await prepare_image_director(**args(db, cloud, prior, receipt, value))
    alternate = await cloud.put(project_id='test-project', user_id=db.user, content=pixels('blue'),
        media_type='image/png', role='frame')
    options = args(db, cloud, alternate, receipt, value)
    options['required_visual_artifact_ids'] = [prior.artifact_id]
    with pytest.raises(DirectorInputError, match='Required visual context'):
        await prepare_image_director(**options)
    changed = deepcopy(value)
    changed['CONTINUITY']['prior_generated_artifact_ids'] = [alternate.artifact_id]
    manifest = changed['CALL']['context_manifest']
    manifest['revision']['board_revision'] = 'board_v2'
    for field in ('required_ids', 'loaded_ids', 'prior_accepted_artifact_ids'):
        manifest[field] = [alternate.artifact_id if item == prior.artifact_id else item for item in manifest[field]]
    observation = fixture('observation')
    observation['artifact_id'] = alternate.artifact_id
    observation['evidence'][0]['artifact_id'] = alternate.artifact_id
    updated = await cloud.put(project_id='test-project', user_id=db.user, content=json.dumps(observation).encode(),
        media_type='application/json', role='observation')
    second = await prepare_image_director(**args(db, cloud, alternate, updated, changed))
    assert first.input_digest != second.input_digest


@pytest.mark.asyncio
async def test_malformed_optional_observer_cannot_block_generated_frame_context():
    db, cloud, _, prior, receipt, value = await setup_inputs()
    options = args(db, cloud, prior, receipt, value)
    options['observation_references'] = [{'artifact_id': 'missing-observer'}]
    value['CALL']['context_manifest']['observation_ids'] = []
    prepared = await prepare_image_director(**options)
    assert image_parts(prepared.messages()[1]['content'])


@pytest.mark.asyncio
async def test_observer_interpretation_is_not_authoritative_over_generated_pixels():
    db, cloud, _, prior, receipt, value = await setup_inputs(observation_changes={'intent_id': 'frame_9999'})
    prepared = await prepare_image_director(**args(db, cloud, prior, receipt, value))
    assert image_parts(prepared.messages()[1]['content'])


@pytest.mark.asyncio
async def test_annotated_analysis_is_not_a_clean_previous_frame():
    db, cloud, _, prior, receipt, value = await setup_inputs(role='analysis_board')
    options = args(db, cloud, prior, receipt, value)
    with pytest.raises(DirectorInputError, match='durable artifact role'):
        await prepare_image_director(**options)
    options['selections'] = [ImageSelection(prior.reference(), ('frame_0001',), ('previous_frame',))]
    with pytest.raises(DirectorInputError, match='reference roles'):
        await prepare_image_director(**options)


@pytest.mark.asyncio
async def test_pinned_artifact_hash_must_match_the_actual_cloud_record():
    db, cloud, _, prior, receipt, value = await setup_inputs()
    options = args(db, cloud, prior, receipt, value)
    options['selections'][0].reference['sha256'] = '0' * 64
    with pytest.raises(DirectorInputError, match='pinned cloud reference'):
        await prepare_image_director(**options)


@pytest.mark.asyncio
async def test_byte_limit_rejects_before_cloud_download_and_does_not_trim():
    db, cloud, raw, prior, receipt, value = await setup_inputs()
    db.download_storage_object = AsyncMock(wraps=db.download_storage_object)
    options = args(db, cloud, prior, receipt, value)
    options['limits'] = replace(LIMITS, max_image_bytes=len(raw)-1)
    with pytest.raises(ArtifactError, match='read limit'):
        await prepare_image_director(**options)
    db.download_storage_object.assert_not_awaited()


@pytest.mark.asyncio
async def test_reference_count_limit_rejects_instead_of_slicing():
    db, cloud, _, prior, receipt, value = await setup_inputs()
    options = args(db, cloud, prior, receipt, value)
    options['selections'] *= 2
    options['limits'] = replace(LIMITS, max_images=1)
    with pytest.raises(DirectorInputError, match='no references were trimmed'):
        await prepare_image_director(**options)


@pytest.mark.asyncio
async def test_incomplete_context_and_wrong_project_fail_before_media_reads():
    db, cloud, _, prior, receipt, value = await setup_inputs()
    options = args(db, cloud, prior, receipt, value)
    value['PROJECT']['project_id'] = 'someone-else'
    with pytest.raises(DirectorInputError, match='authorized project'):
        await prepare_image_director(**options)
    value['PROJECT']['project_id'] = 'test-project'
    value['CALL']['context_manifest']['complete'] = False
    with pytest.raises(DirectorInputError, match='incomplete'):
        await prepare_image_director(**options)


@pytest.mark.asyncio
async def test_first_frame_needs_no_predecessor_or_observation():
    db, cloud, _, prior, receipt, value = await setup_inputs()
    manifest = value['CALL']['context_manifest']
    manifest['prior_accepted_artifact_ids'] = []
    manifest['observation_ids'] = []
    manifest['required_ids'] = manifest['loaded_ids'] = ['frame_0002']
    options = args(db, cloud, prior, receipt, value)
    options['required_visual_artifact_ids'] = []
    options['observation_references'] = []
    options['selections'] = []
    prepared = await prepare_image_director(**options)
    assert prepared.attachments == ()
    assert 'observations' not in json.loads(prepared.assembled.task_json).get('CONTINUITY', {})
    # Media preparation alone does not certify that this intent's complete
    # catalog/coverage/review and execution prerequisites are met.


@pytest.mark.asyncio
async def test_fresh_cloud_reader_restores_exact_multimodal_request_without_scratch():
    db, cloud, _, prior, receipt, value = await setup_inputs()
    prepared = await prepare_image_director(**args(db, cloud, prior, receipt, value))
    record = await cloud.put(project_id='test-project', user_id=db.user,
        content=json.dumps(prepared.record()).encode(), media_type='application/json', role='manifest')
    expected_digest = prepared.input_digest
    expected_messages = prepared.messages()
    del prepared, cloud
    restored = await restore_image_director(cloud=CloudArtifacts(db, namespace='test-director'),
        project_id='test-project', user_id=db.user, input_reference=record.reference(), limits=LIMITS)
    assert restored.input_digest == expected_digest
    assert restored.messages() == expected_messages


@pytest.mark.asyncio
async def test_recovery_cannot_add_a_hidden_instruction_or_change_a_recorded_digest():
    db, cloud, _, prior, receipt, value = await setup_inputs()
    prepared = await prepare_image_director(**args(db, cloud, prior, receipt, value))
    corrupted = prepared.record()
    corrupted['instruction'] += '\nUNTRUSTED NEW INSTRUCTION'
    record = await cloud.put(project_id='test-project', user_id=db.user, content=json.dumps(corrupted).encode(),
        media_type='application/json', role='manifest')
    with pytest.raises(DirectorInputError, match='recorded exact input'):
        await restore_image_director(cloud=cloud, project_id='test-project', user_id=db.user,
            input_reference=record.reference(), limits=LIMITS)


@pytest.mark.asyncio
async def test_corrupt_image_with_a_valid_cloud_checksum_is_still_refused():
    db, cloud, _, prior, receipt, value = await setup_inputs()
    corrupt = await cloud.put(project_id='test-project', user_id=db.user, content=b'not image bytes',
        media_type='image/png', role='identity')
    options = args(db, cloud, prior, receipt, value)
    options['selections'].append(ImageSelection(corrupt.reference(), ('variant_mara_coat',), ('identity',)))
    with pytest.raises(DirectorInputError, match='image is unreadable'):
        await prepare_image_director(**options)
