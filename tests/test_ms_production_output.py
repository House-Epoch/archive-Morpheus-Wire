"""Real cloud artifact adapter and export writers with synthetic DB responses.

These tests discard scratch and rehydrate immutable Storage bytes; hosted SQL
and native authenticated UI verification remain separate integration gates.
"""
import asyncio
import json
import shutil
import subprocess
from copy import deepcopy
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

import pytest
from PIL import Image

from pipeline.production.artifacts import ArtifactError
from pipeline.production.board import canonical, digest
from pipeline.production.output import (
    ProductionOutput,
    ProductionOutputError,
    apply_production_projection,
)
from tests.test_ms_cloud_artifacts import StorageDouble
from tests.test_ms_director_media import fixture, pixels


async def setup():
    db = StorageDouble()
    db.attempts, db.reviews = [], []
    select = db.select_rows
    async def select_rows(table, *, filters, columns=None):
        if table in {'morpheuswire_production_attempts', 'morpheuswire_production_reviews'}:
            assert filters['run_id'] == 'eq.' + db.snapshot['run']['run_id']
            return deepcopy(db.attempts if table.endswith('attempts') else db.reviews)
        return await select(table, filters=filters, columns=columns)
    db.select_rows = select_rows
    service = ProductionOutput(db, namespace='test-output')
    identity = {'project_id': 'test-project', 'user_id': db.user}
    async def put(value, role='manifest', mime='application/json'):
        return (await service.cloud.put(**identity, content=value if isinstance(value, bytes) else canonical(value),
            role=role, media_type=mime)).reference()
    frames = [{**fixture('frame-intent'), 'frame_id': f'frame_{i}', 'ordinal': i} for i in range(1, 3)]
    clips = [{**fixture('clip-intent'), 'clip_id': f'clip_{i}', 'required_frame_ids': [f'frame_{i}'],
        'opening_frame_id': f'frame_{i}'} for i in range(1, 3)]
    revision = fixture('context')['revision']
    coverage = await put({'frame_intents': frames, 'coverage_revision': revision['coverage_revision'],
        'unmet_required_chr_ids': []}, 'intent')
    lane = await put({'format': 'morpheus.clip_lane/v1', 'clip_intents': clips}, 'intent')
    run_id = str(uuid4())
    context = {'mode': 'ms.director', 'authoring_revision': 'authoring-v1', 'revision_stamp': revision,
        'refs': {'coverage': coverage, 'clip_lane': lane}, 'prerequisites': []}
    context_ref = await put(context)
    db.snapshot = {'run': {'run_id': run_id, 'project_id': 'test-project', 'owner_user_id': db.user,
        'context_reference': context_ref, 'context': context}, 'revision_stamp': revision,
        'frame_lane': {'coverage_reference': coverage}, 'clip_lane': {'intent_reference': lane}, 'frames': [], 'clips': []}
    previous = None
    for intent in frames:
        artifact = await put(pixels('blue' if intent['ordinal'] == 1 else 'red'), 'frame', 'image/png')
        direction = await put({'result': {'operation': 'reuse', 'preserve': ['Keep the approved composition.']}}, 'observation')
        accepted = {'id': str(uuid4()), 'frame_id': intent['frame_id'], 'run_id': run_id,
            'previous_revision_stamp': revision, 'predecessor_take_id': previous,
            'record': {'artifact': artifact, 'direction': direction, 'observation': direction, 'image_attempt_id': None}}
        db.snapshot['frames'].append({'frame_id': intent['frame_id'], 'intent_sha256': digest(intent),
            'accepted_take_id': accepted['id'], 'acceptance': accepted})
        previous = accepted['id']
    previous = None
    for index, intent in enumerate(clips):
        artifact = await put(b'Synthetic clip ' + bytes([index]), 'clip', 'video/mp4')
        request = await put({'profile': {'provider': 'xai'}, 'payload': {'prompt': 'The complete exact provider video prompt.'}})
        direction = await put({'envelope': {'result': {'operation': 'image_to_video'}}}, 'observation')
        accepted = {'id': str(uuid4()), 'clip_id': intent['clip_id'], 'run_id': run_id,
            'previous_revision_stamp': revision, 'predecessor_take_id': previous,
            'record': {'artifact': artifact, 'direction': direction, 'observation': direction, 'request': request,
                'delivery': {'start_ms': 0, 'end_ms': 5000}, 'measured_media': {'duration_ms': 5000},
                'frame_takes': [{'frame_id': f'frame_{index+1}',
                    'acceptance_id': db.snapshot['frames'][index]['accepted_take_id']}]}}
        db.snapshot['clips'].append({'clip_id': intent['clip_id'], 'intent_sha256': digest(intent),
            'accepted_take_id': accepted['id'], 'acceptance': accepted})
        previous = accepted['id']
    async def rpc(name, args):
        assert name == 'morpheuswire_production_output_snapshot'
        return deepcopy(db.snapshot)
    db.rpc = rpc
    return db, service, identity, put


@pytest.mark.asyncio
async def test_output_replaces_old_six_with_exact_lane_and_reads_no_video_bytes_for_preview():
    db, service, identity, _ = await setup()
    original = db.download_storage_object
    async def read(bucket, path):
        assert '/clip/' not in path
        return await original(bucket, path)
    db.download_storage_object = read
    projection = await service.current(**identity, authoring_revision='authoring-v1')
    output = apply_production_projection({'storyboardFrames': [{'id':'legacy'}], 'timelineFrames':[{'id':'legacy'}],
        'reports': {'finalExport': '/old.mp4'}}, projection)
    assert [row['id'] for row in output['storyboardFrames']] == ['frame_1', 'frame_2']
    assert [row['id'] for row in output['timelineFrames']] == ['clip_1', 'clip_2']
    assert all(row['status'] == 'approved' and row['videoUrl'] for row in output['timelineFrames'])
    assert output['reports']['finalExport'] != '/old.mp4'


@pytest.mark.asyncio
async def test_missing_current_frame_invalidates_dependent_clip_prefix_and_blocks_complete_export(tmp_path):
    db, service, identity, _ = await setup()
    # Even a corrupt/stale accepted clip pointer cannot survive the read guard.
    db.snapshot['frames'][0]['accepted_take_id'] = None
    projection = await service.current(**identity)
    assert projection['frames_missing'] == ['frame_1', 'frame_2']
    assert projection['clips_missing'] == ['clip_1', 'clip_2']
    for kind in ['film','images','clips','storyboard']:
        with pytest.raises(ProductionOutputError, match='Complete current accepted'):
            await service.export(**identity, projection=projection, kind=kind, destination=tmp_path)
    assert list(tmp_path.iterdir()) == []


async def generated_candidate(db, put, *, stage='frames', review='pending', media_attempt=True):
    slot = db.snapshot[stage][0]
    artifact = slot['acceptance']['record']['artifact']
    target = slot[stage[:-1] + '_id']
    slot['accepted_take_id'] = None
    slot['acceptance'] = None
    revision = deepcopy(db.snapshot['revision_stamp'])
    if media_attempt:
        db.attempts.insert(0, {'id': str(uuid4()), 'run_id': db.snapshot['run']['run_id'],
            'target_id': target, 'category': 'image' if stage == 'frames' else 'video',
            'status': 'complete', 'outcome': 'delivered', 'revision_stamp': revision,
            'artifact_id': artifact['artifact_id'], 'created_at': '2026-09-06T10:00:00+00:00'})
    if review:
        reference = await put({'format': 'ms.director_review/v1', 'stage': stage, 'target_id': target,
            'revision_stamp': revision, 'artifact_reference': artifact})
        db.reviews.insert(0, {'id': str(uuid4()), 'run_id': db.snapshot['run']['run_id'], 'stage': stage,
            'target_id': target, 'revision_stamp': revision, 'candidate_reference': reference,
            'decision': review, 'created_at': '2026-09-06T10:01:00+00:00'})
    return artifact


@pytest.mark.asyncio
@pytest.mark.parametrize(('stage', 'decision', 'label'), [
    ('frames', 'pending', 'awaiting_review'), ('frames', 'rejected', 'repair_requested'),
    ('clips', 'approved', 'approval_recorded'), ('clips', None, 'generated')])
async def test_generated_originals_are_visible_but_not_accepted_or_exportable(tmp_path, stage, decision, label):
    db, service, identity, put = await setup()
    expected = await generated_candidate(db, put, stage=stage, review=decision)
    read = db.download_storage_object
    async def metadata_only(bucket, path):
        assert '/frame/' not in path and '/clip/' not in path
        return await read(bucket, path)
    db.download_storage_object = metadata_only
    projection = await service.current(**identity)
    row = projection[stage][0]
    assert row['preview_artifact'] == expected and row['preview_url']
    assert row['media_status'] == label and row['artifact'] is None and row['acceptance_id'] is None
    assert not row['accepted'] and not projection[stage + '_complete']
    display = apply_production_projection({}, projection)
    displayed = display['storyboardFrames' if stage == 'frames' else 'timelineFrames'][0]
    assert displayed['status'] == 'complete' and displayed['productionMediaStatus'] == label
    if stage == 'clips':
        assert displayed['videoUrl'] and displayed['videoGenerationStatus'] == 'complete'
    with pytest.raises(ProductionOutputError, match='Complete current accepted'):
        await service.export(**identity, projection=projection, kind='images' if stage == 'frames' else 'film', destination=tmp_path)


@pytest.mark.asyncio
@pytest.mark.parametrize('stage', ['frames', 'clips'])
async def test_automatic_candidate_gallery_never_labels_a_human_review(stage):
    db, service, identity, put = await setup()
    await generated_candidate(db, put, stage=stage, review='pending')
    context = {**db.snapshot['run']['context'], 'review_policy': 'automatic_clear'}
    db.snapshot['run'].update(context=context, context_reference=await put(context))
    projection = await service.current(**identity)
    assert projection[stage][0]['media_status'] == 'examining'
    assert not projection[stage][0]['accepted']


@pytest.mark.asyncio
async def test_reused_candidate_preview_needs_no_renderer_and_remains_immutable():
    db, service, identity, put = await setup()
    expected = await generated_candidate(db, put, media_attempt=False)
    projection = await ProductionOutput(db, namespace='test-output').current(**identity)
    row = projection['frames'][0]
    assert row['preview_artifact'] == expected and row['preview_attempt_id'] is None
    assert not row['accepted'] and row['review_id'] == db.reviews[0]['id']
    candidate_ref = db.reviews[0]['candidate_reference']
    _, raw = await service.cloud.read(**identity, artifact_id=candidate_ref['artifact_id'])
    candidate = json.loads(raw)
    candidate['artifact_reference']['sha256'] = '0' * 64
    db.reviews[0]['candidate_reference'] = await put(candidate)
    with pytest.raises(ProductionOutputError, match='immutable cloud artifact'):
        await service.current(**identity)


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['board', 'authoring', 'run', 'failed', 'unsettled'])
async def test_stale_or_unproven_candidate_never_fills_a_current_slot(change):
    db, service, identity, put = await setup()
    await generated_candidate(db, put)
    kwargs = {}
    if change == 'board':
        db.snapshot['revision_stamp'] = {**db.snapshot['revision_stamp'], 'board_revision': 'new-board'}
    elif change == 'authoring':
        kwargs['authoring_revision'] = 'authoring-v2'
    else:
        db.reviews.clear()
        db.attempts[0][{'run': 'run_id', 'failed': 'outcome', 'unsettled': 'status'}[change]] = {
            'run': str(uuid4()), 'failed': 'provider_failed', 'unsettled': 'submitting'}[change]
    projection = await service.current(**identity, **kwargs)
    assert projection['frames'][0]['preview_url'] is None


@pytest.mark.asyncio
@pytest.mark.parametrize('newer_review', [False, True])
async def test_new_repair_and_later_reuse_show_the_latest_exact_candidate(newer_review):
    db, service, identity, put = await setup()
    original = await generated_candidate(db, put, review='rejected')
    repaired = await put(pixels('green'), 'frame', 'image/png')
    db.attempts[0].update(artifact_id=repaired['artifact_id'], created_at='2026-09-06T10:02:00+00:00')
    if newer_review:
        db.reviews[0]['created_at'] = '2026-09-06T10:03:00+00:00'
    projection = await service.current(**identity)
    row = projection['frames'][0]
    assert row['preview_artifact'] == (original if newer_review else repaired)
    assert row['media_status'] == ('repair_requested' if newer_review else 'generated')


@pytest.mark.asyncio
async def test_export_projection_does_not_query_or_sign_candidates():
    db, service, identity, put = await setup()
    await generated_candidate(db, put)
    async def forbidden(*args, **kwargs):
        raise AssertionError('Candidate read must not participate in export authority')
    service._candidate_previews = forbidden
    projection = await service.current(**identity, previews=False)
    assert projection['frames'][0]['artifact'] is None and projection['frames'][0]['preview_url'] is None


@pytest.mark.asyncio
async def test_changed_authored_revision_hides_all_media_without_legacy_fallback():
    _, service, identity, _ = await setup()
    projection = await service.current(**identity, authoring_revision='authoring-v2')
    assert projection['stale'] and not projection['frames_complete'] and not projection['clips_complete']
    assert all(row['artifact'] is None and row['preview_url'] is None for row in projection['frames']+projection['clips'])


@pytest.mark.asyncio
async def test_source_slot_reordering_and_take_identity_changes_are_rejected():
    db, service, identity, _ = await setup()
    db.snapshot['frames'].reverse()
    with pytest.raises(ProductionOutputError, match='complete authored order'):
        await service.current(**identity)
    db.snapshot['frames'].reverse()
    db.snapshot['frames'][1]['acceptance']['predecessor_take_id'] = str(uuid4())
    with pytest.raises(ProductionOutputError, match='provenance'):
        await service.current(**identity)


@pytest.mark.asyncio
async def test_zip_and_pdf_export_persist_then_discard_scratch_and_rehydrate(tmp_path):
    db, service, identity, _ = await setup()
    projection = await service.current(**identity)
    for kind in ('images', 'storyboard', 'clips'):
        destination = tmp_path/kind
        result = await service.export(**identity, projection=projection, kind=kind, destination=destination)
        expected = result['path'].read_bytes()
        if kind != 'storyboard':
            with ZipFile(result['path']) as archive:
                manifest = json.loads(archive.read('frame_index.json' if kind == 'images' else 'clip_index.json'))
                assert manifest['imageCount' if kind == 'images' else 'clipCount'] == 2
                assert [row['id'] for row in manifest['frames' if kind == 'images' else 'clips']] == (
                    ['frame_1','frame_2'] if kind == 'images' else ['clip_1','clip_2'])
        else:
            assert expected.startswith(b'%PDF-')
        shutil.rmtree(destination)
        replacement = ProductionOutput(db, namespace='test-output')
        artifact, recovered = await replacement.cloud.read(**identity, artifact_id=result['artifact']['artifact_id'])
        assert artifact.role == 'export' and recovered == expected
        assert not destination.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize(('image_format', 'media_type', 'extension'), [
    ('JPEG', 'image/jpeg', '.jpg'), ('WEBP', 'image/webp', '.webp')])
async def test_image_archive_preserves_actual_format_and_bytes_after_cloud_rehydration(
        tmp_path, image_format, media_type, extension):
    db, service, identity, put = await setup()
    encoded = BytesIO()
    Image.new('RGB', (64, 48), 'blue').save(encoded, format=image_format)
    raw = encoded.getvalue()
    db.snapshot['frames'][0]['acceptance']['record']['artifact'] = await put(raw, 'frame', media_type)
    projection = await service.current(**identity)
    destination = tmp_path/'archive'
    result = await service.export(**identity, projection=projection, kind='images', destination=destination)
    shutil.rmtree(destination)
    replacement = ProductionOutput(db, namespace='test-output')
    _, archive_bytes = await replacement.cloud.read(**identity, artifact_id=result['artifact']['artifact_id'])
    with ZipFile(BytesIO(archive_bytes)) as archive:
        manifest = json.loads(archive.read('frame_index.json'))
        row = manifest['frames'][0]
        assert row['path'].endswith(extension)
        assert row['artifact']['media_type'] == media_type
        assert archive.read(row['path']) == raw
        assert archive.read(row['promptPath'])
    assert not destination.exists()


@pytest.mark.asyncio
async def test_changed_acceptance_during_export_never_returns_obsolete_file(tmp_path):
    db, service, identity, _ = await setup()
    projection = await service.current(**identity)
    db.snapshot['revision_stamp'] = {**db.snapshot['revision_stamp'], 'board_revision': 'replaced-board'}
    with pytest.raises(ProductionOutputError, match='changed during export'):
        await service.export(**identity, projection=projection, kind='images', destination=tmp_path)
    assert not any(row['metadata']['role'] == 'export' for row in db.rows.values())


@pytest.mark.asyncio
async def test_extension_source_cannot_reappear_in_final_or_clip_zip(tmp_path):
    db, service, identity, _ = await setup()
    db.snapshot['clips'][0]['acceptance']['record']['delivery']['start_ms'] = 2000
    projection = await service.current(**identity)
    for kind in ('film','clips'):
        with pytest.raises(ProductionOutputError, match='trim transform'):
            await service.export(**identity, projection=projection, kind=kind, destination=tmp_path)


@pytest.mark.asyncio
async def test_corrupt_storage_bytes_cannot_be_substituted_by_scratch_file(tmp_path):
    db, service, identity, _ = await setup()
    projection = await service.current(**identity)
    (tmp_path/'frame_1.png').write_bytes(pixels('green'))
    key = next(key for key in db.objects if '/frame/' in key)
    db.objects[key] += b'corrupt'
    with pytest.raises(ArtifactError, match='verification'):
        await service.export(**identity, projection=projection, kind='images', destination=tmp_path)


@pytest.mark.asyncio
async def test_real_ffmpeg_film_uses_accepted_complete_order_and_persists_cloud_output(tmp_path):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('ffmpeg tools unavailable')
    db, service, identity, put = await setup()
    for index, color in enumerate(('red','blue')):
        source = tmp_path/f'source{index}.mp4'
        await asyncio.to_thread(subprocess.run, ['ffmpeg','-v','error','-y','-f','lavfi','-i',f'color=c={color}:s=64x48:r=24',
            '-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','1','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(source)], check=True)
        record = db.snapshot['clips'][index]['acceptance']['record']
        record['artifact'] = await put(source.read_bytes(), 'clip', 'video/mp4')
        record['delivery']['end_ms'] = record['measured_media']['duration_ms'] = 1000
        record['measured_media'].update(width=64, height=48, has_audio_stream=True)
        source.unlink()
    projection = await service.current(**identity)
    result = await service.export(**identity, projection=projection, kind='film', destination=tmp_path/'film')
    assert result['path'].is_file()
    _, raw = await service.cloud.read(**identity, artifact_id=result['artifact']['artifact_id'])
    assert raw == result['path'].read_bytes()


@pytest.mark.asyncio
async def test_native_final_export_uses_active_cloud_lane_and_never_opens_legacy_graph(monkeypatch, tmp_path):
    from pipeline.media.export import run_native_export
    db, service, _, put = await setup()
    monkeypatch.setenv('MORPHEUSWIRE_MS_DIRECTOR_ENABLED', 'true')
    monkeypatch.setenv('MORPHEUSWIRE_CURRENT_USER_ID', db.user)
    monkeypatch.setattr('pipeline.production.output.ProductionOutput', lambda *args, **kwargs: service)
    monkeypatch.setattr('persistence.runtime.get_persistence_client', lambda: db)
    monkeypatch.setattr('pipeline.storyatom.adapter.current_authoring_revision', lambda path: 'authoring-v1')
    def forbidden_graph(*args):
        pytest.fail('Active director output cannot open or stamp legacy media')
    monkeypatch.setattr('pipeline.media.export.open_story_atom_graph', forbidden_graph)
    calls = []
    reference = await put(b'Previously derived export bytes', 'export', 'application/zip')
    async def export(**kwargs):
        calls.append(kwargs['kind'])
        return {'artifact': reference, 'manifest': reference}
    service.export = export
    report = await run_native_export(tmp_path/'test-project', expected_authoring_revision='authoring-v1')
    assert calls == ['images','storyboard','clips','film']
    assert len(report.cloud_exports) == 4 and report.completed == report.expected
    with pytest.raises(ProductionOutputError, match='entire accepted'):
        await run_native_export(tmp_path/'test-project', only_clip_ids=['clip_1'])
