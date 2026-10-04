"""Generated-media output projection, export durability, and resume contracts."""
from __future__ import annotations

import io
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4
from zipfile import ZipFile

import pytest
from PIL import Image

from pipeline.production.autonomous_output import AssemblyIncomplete
from pipeline.production.output import ProductionOutput, ProductionOutputError, apply_production_projection


def _image_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new('RGB', (16, 16), 'blue').save(buffer, format='PNG')
    return buffer.getvalue()


class Artifact:
    def __init__(self, reference: dict, *, role: str, media_type: str, content: bytes):
        self._reference = reference
        self.role = role
        self.media_type = media_type
        self.content = content
        self.bucket = 'test-assets'
        self.object_key = reference['artifact_id']

    def reference(self):
        return self._reference


class Cloud:
    def __init__(self, content: bytes):
        self.items = {}
        self.content = content

    async def authorize(self, **_kwargs):
        return None

    async def describe(self, *, artifact_id, **_kwargs):
        return self.items[artifact_id]

    async def read(self, *, artifact_id, **_kwargs):
        artifact = self.items[artifact_id]
        return artifact, artifact.content

    async def put(self, *, content, media_type, role, **_kwargs):
        artifact_id = str(uuid4())
        reference = {'artifact_id': artifact_id, 'sha256': 'a' * 64,
                     'media_type': media_type, 'durable_uri': 'supabase://' + artifact_id}
        artifact = Artifact(reference, role=role, media_type=media_type, content=content)
        self.items[artifact_id] = artifact
        return artifact


def _frame_projection(cloud: Cloud) -> dict:
    artifact_id = 'frame-generated'
    reference = {'artifact_id': artifact_id, 'sha256': 'b' * 64,
                 'media_type': 'image/png', 'durable_uri': 'supabase://' + artifact_id}
    cloud.items[artifact_id] = Artifact(reference, role='frame', media_type='image/png', content=cloud.content)
    return {
        'format': 'ms.production_output/v1', 'project_id': 'project', 'run_id': 'run',
        'revision_stamp': {'board_revision': 'board-1'}, 'fingerprint': 'f' * 64,
        'stale': False, 'frames': [{
            'id': 'frame-1', 'scene_id': 'scene-1', 'sequence': 1,
            'generated': True, 'generated_media_id': str(uuid4()), 'artifact': reference,
            'prompt': 'A blue room', 'preview_url': None, 'intent': {'narrative_purpose': 'opening'},
            'media_status': 'generated',
        }], 'clips': [], 'frames_complete': True, 'clips_complete': False,
    }


def _service(client, cloud: Cloud) -> ProductionOutput:
    service = ProductionOutput.__new__(ProductionOutput)
    service.client = client
    service.cloud = cloud
    return service


def test_projection_uses_generated_status_without_review_fields():
    projection = _frame_projection(Cloud(_image_bytes()))
    result = apply_production_projection({'storyboardFrames': [], 'timelineFrames': []}, projection)
    assert result['storyboardFrames'][0]['status'] == 'complete'
    projection['frames'][0]['preview_url'] = 'https://signed/frame'
    result = apply_production_projection({}, projection)
    assert result['storyboardFrames'][0]['status'] == 'complete'
    assert 'accepted' not in result['storyboardFrames'][0]


def test_frame_projection_and_storyboard_metadata_accept_selected_moment_context_without_intent():
    projection = _frame_projection(Cloud(_image_bytes()))
    frame = projection['frames'][0]
    frame.pop('intent')
    frame['chronology_context'] = {'chr_id': 'chr_1', 'summary': 'The letter is found.'}
    result = apply_production_projection({}, projection)
    assert result['storyboardFrames'][0]['description'] == 'The letter is found.'
    assert result['storyboardFrames'][0]['storyAtom'] == frame['chronology_context']


def test_selected_moment_clip_projects_opening_anchor_without_legacy_frame_ids():
    projection = _frame_projection(Cloud(_image_bytes()))
    frame = projection['frames'][0]
    frame['preview_url'] = 'https://signed/frame'
    projection['clips'] = [{
        'id': 'clip-1', 'scene_id': 'scene-1', 'sequence': 1,
        'generated': True, 'media_status': 'generated',
        'preview_url': 'https://signed/clip', 'prompt': 'Camera moves through the room',
        'intent': {'base_design': {'target_duration_ms': 5000}},
        'selected_moments': [{'decision_id': frame['id'], 'role': 'opening_anchor'}],
        'delivery': {'start_ms': 0, 'end_ms': 5042},
    }]
    projection['clips_complete'] = True

    result = apply_production_projection({}, projection)

    assert result['timelineFrames'][0]['storyboardId'] == frame['id']
    assert result['timelineFrames'][0]['imageUrl'] == frame['preview_url']
    assert result['timelineFrames'][0]['videoUrl'] == 'https://signed/clip'
    assert result['timelineFrames'][0]['duration'] == 5.042
    assert result['reports']['finalExport'] == '/api/projects/project/video/export.mp4'


@pytest.mark.asyncio
async def test_export_persists_archive_and_rehydrates_after_scratch_discard(tmp_path):
    cloud = Cloud(_image_bytes())
    service = _service(SimpleNamespace(), cloud)
    service.require_current = AsyncMock()
    projection = _frame_projection(cloud)
    result = await service.export(project_id='project', user_id='owner', projection=projection,
                                  kind='images', destination=tmp_path / 'scratch')
    assert result['artifact']['media_type'] == 'application/zip'
    archive = cloud.items[result['artifact']['artifact_id']]
    with ZipFile(io.BytesIO(archive.content)) as zipped:
        assert 'frames/0001_frame-1.png' in zipped.namelist()
        assert zipped.read('frames/0001_frame-1.png') == cloud.content
    assert not (tmp_path / 'scratch').exists() or result['path'].exists()


@pytest.mark.asyncio
async def test_export_stops_before_bytes_when_generated_output_is_incomplete(tmp_path):
    cloud = Cloud(_image_bytes())
    service = _service(SimpleNamespace(), cloud)
    projection = _frame_projection(cloud)
    projection['frames'][0]['generated'] = False
    projection['frames_complete'] = False
    with pytest.raises(ProductionOutputError, match='generated frames'):
        await service.export(project_id='project', user_id='owner', projection=projection,
                             kind='images', destination=tmp_path)


@pytest.mark.asyncio
async def test_existing_export_reuses_matching_durable_manifest_without_rebuild():
    cloud = Cloud(_image_bytes())
    projection = _frame_projection(cloud)
    export_ref = {'artifact_id': 'export-1', 'sha256': 'c' * 64,
                  'media_type': 'application/zip', 'durable_uri': 'supabase://export-1'}
    manifest_ref = {'artifact_id': 'manifest-1', 'sha256': 'd' * 64,
                    'media_type': 'application/json', 'durable_uri': 'supabase://manifest-1'}
    cloud.items['export-1'] = Artifact(export_ref, role='export', media_type='application/zip', content=b'zip')
    cloud.items['manifest-1'] = Artifact(manifest_ref, role='manifest', media_type='application/json',
                                         content=json.dumps({'format': 'ms.production_export/v1', 'kind': 'images',
                                                             'scope': None, 'run_id': 'run',
                                                             'revision_stamp': projection['revision_stamp'],
                                                             'input_fingerprint': projection['fingerprint'],
                                                             'artifact': export_ref}).encode())
    client = SimpleNamespace(select_rows=lambda *args, **kwargs: None)
    async def select_rows(*_args, **_kwargs):
        return [{'id': 'manifest-1'}]
    client.select_rows = select_rows
    service = _service(client, cloud)
    result = await service.existing_export(project_id='project', user_id='owner', projection=projection, kind='images')
    assert result is not None and result['reused'] is True
    assert result['artifact'] == export_ref


def test_partial_assembly_preserves_progress_and_remaining_work():
    failure = AssemblyIncomplete('clip export failed', kind='clips',
                                 completed_kinds=['images', 'storyboard'], completed=23, total=23)
    report = failure.report()
    assert report['completed'] == report['total'] == 23
    assert report['assembly'] == {
        'failing_kind': 'clips', 'completed_kinds': ['images', 'storyboard'],
        'remaining_kinds': ['clips', 'film'], 'resumable': True,
    }


@pytest.mark.asyncio
async def test_generated_clip_accounting_rehydrates_exact_cloud_measurement():
    cloud = Cloud(b'')
    service = _service(SimpleNamespace(), cloud)
    source = {'artifact_id': 'clip-source', 'sha256': 'b' * 64,
        'media_type': 'video/mp4', 'durable_uri': 'supabase://clip-source'}
    sample = {'format': 'morpheus.video_samples/v1', 'source': source,
        'clip_id': 'clip-one', 'measured_media': {'duration_ms': 5042, 'width': 854}}
    manifest = await cloud.put(content=json.dumps(sample).encode(),
        media_type='application/json', role='manifest')
    record = {'timing': {'delivered_start_ms': 0, 'delivered_end_ms': 5042,
        'returned_duration_ms': 5042}, 'video_samples_reference': manifest.reference()}
    assert await service._clip_accounting({'project_id': 'project', 'user_id': 'owner'},
        record, source, 'clip-one') == (
            {'start_ms': 0, 'end_ms': 5042}, sample['measured_media'])
    with pytest.raises(ProductionOutputError, match='differs from its cloud fact'):
        await service._clip_accounting({'project_id': 'project', 'user_id': 'owner'},
            record, {**source, 'sha256': 'c' * 64}, 'clip-one')
    with pytest.raises(ProductionOutputError, match='timing differs'):
        await service._clip_accounting({'project_id': 'project', 'user_id': 'owner'},
            {**record, 'timing': {**record['timing'], 'returned_duration_ms': 5000}},
            source, 'clip-one')


@pytest.mark.asyncio
@pytest.mark.parametrize('observed', [None, {}, {'total': True, 'accepted': True},
    {'total': 1, 'accepted': 0}, {'total': 0, 'accepted': 0},
    {'total': 2, 'accepted': 2}, {'total': 1, 'accepted': '1'}])
async def test_current_output_rejects_missing_or_inexact_observer_proof_before_media_reads(observed):
    owner, run_id = str(uuid4()), str(uuid4())
    context = {'mode': 'ms.director', 'revision_stamp': {},
               'authoring_revision': 'current', 'refs': {}}
    snapshot = {'run': {'run_id': run_id, 'project_id': 'project',
        'owner_user_id': owner, 'context_reference': {}, 'context': context},
        'revision_stamp': {}, 'clips': []}
    moments = {'moments': [{'id': str(uuid4()), 'generated_media_id': str(uuid4())}]}
    async def rpc(name, args):
        if name == 'morpheuswire_director_moment_snapshot':
            return moments
        if name == 'morpheuswire_director_video_decision_snapshot':
            return {'decisions': []}
        assert args == {'p_run_id': run_id, 'p_owner_user_id': owner, 'p_stage': 'frames'}
        return observed
    cloud = Cloud(b'')
    cloud.describe = AsyncMock()
    service = _service(SimpleNamespace(rpc=rpc), cloud)
    service._snapshot = AsyncMock(return_value=snapshot)
    service._json = AsyncMock(return_value=context)
    with pytest.raises(ProductionOutputError, match='exact accepted observation proofs'):
        await service.current(project_id='project', user_id=owner)
    cloud.describe.assert_not_awaited()


@pytest.mark.asyncio
async def test_empty_planned_output_requires_exact_zero_proof_counts_and_remains_incomplete():
    owner, run_id = str(uuid4()), str(uuid4())
    context = {'mode': 'ms.director', 'revision_stamp': {},
               'authoring_revision': 'current', 'refs': {}}
    snapshot = {'run': {'run_id': run_id, 'project_id': 'project',
        'owner_user_id': owner, 'context_reference': {}, 'context': context},
        'revision_stamp': {}, 'clips': [], 'clip_lane': None}
    async def rpc(name, _args):
        return {'morpheuswire_director_moment_snapshot': {'moments': [], 'finished': False},
            'morpheuswire_director_video_decision_snapshot': {'decisions': []},
            'morpheuswire_observed_generated_progress': {'total': 0, 'accepted': 0}}[name]
    service = _service(SimpleNamespace(rpc=rpc), Cloud(b''))
    service._snapshot = AsyncMock(return_value=snapshot)
    service._json = AsyncMock(return_value=context)
    output = await service.current(project_id='project', user_id=owner)
    assert not output['frames_complete'] and not output['clips_complete']


@pytest.mark.asyncio
async def test_export_rechecks_observation_proofs_even_when_output_fingerprint_is_unchanged(tmp_path):
    from pipeline.production.board import digest
    owner, run_id = str(uuid4()), str(uuid4())
    snapshot = {'run': {'run_id': run_id}, 'clips': []}
    moments = {'moments': [{'generated_media_id': str(uuid4())}]}
    decisions = {'decisions': []}
    projection = _frame_projection(Cloud(_image_bytes()))
    projection['fingerprint'] = digest({'production': snapshot,
        'director_moments': moments, 'video_decisions': decisions})
    async def rpc(name, _args):
        return {'morpheuswire_director_moment_snapshot': moments,
            'morpheuswire_director_video_decision_snapshot': decisions,
            'morpheuswire_observed_generated_progress': {'total': 1, 'accepted': 0}}[name]
    cloud = Cloud(b'')
    cloud.read = AsyncMock()
    cloud.put = AsyncMock()
    service = _service(SimpleNamespace(rpc=rpc), cloud)
    service._snapshot = AsyncMock(return_value=snapshot)
    scratch = tmp_path / 'export'
    with pytest.raises(ProductionOutputError, match='exact accepted observation proofs'):
        await service.export(project_id='project', user_id=owner, projection=projection,
                             kind='images', destination=scratch)
    assert not scratch.exists()
    cloud.read.assert_not_awaited()
    cloud.put.assert_not_awaited()
