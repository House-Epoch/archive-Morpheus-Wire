"""Mechanical PDF catalogs replace N image attachments; no plate-trimming."""
import hashlib
from copy import deepcopy
from io import BytesIO
from unittest.mock import AsyncMock

import pytest
from PIL import Image
from pypdf import PdfReader

import pipeline.directing.intent_authoring as owner
from pipeline.directing.catalog_pdf import storyboard_catalog_layout
from pipeline.directing.media import DirectorMediaLimits
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.rolling_frame_board import prepare_rolling_frame_board
from pipeline.directing.visual_preparation import build_visual_owner_catalog
from pipeline.directing.paid import request_for
from pipeline.export_archives import (
    STORYBOARD_GRID_COLUMNS,
    STORYBOARD_PANELS_PER_PAGE,
    StoryboardPanel,
    render_frame_storyboard_page_images,
    render_frame_storyboard_pdf,
    write_frame_storyboard_pdf,
)
from pipeline.production.board import canonical
from tests.test_ms_paid_director import route
from tests.test_ms_director_media import fixture, pixels
from tests.test_ms_rolling_frame_board import history
from tests.test_ms_visual_preparation import setup as visual_setup


def test_storyboard_catalog_layout_is_the_six_up_two_column_grid():
    assert STORYBOARD_PANELS_PER_PAGE == 6 and STORYBOARD_GRID_COLUMNS == 2
    assert storyboard_catalog_layout() == {'panels_per_page': 6, 'columns': 2}


def test_render_frame_storyboard_pdf_is_deterministic_and_write_still_lands(tmp_path):
    buffer = BytesIO()
    Image.new('RGB', (64, 48), (12, 80, 160)).save(buffer, format='PNG')
    panels = [StoryboardPanel(image=buffer.getvalue(), heading='#1 entity=cast_a', caption='path=cast/a.png')]
    first = render_frame_storyboard_pdf(panels, title='Catalog')
    second = render_frame_storyboard_pdf(panels, title='Catalog')
    assert first == second and first.startswith(b'%PDF-')
    path = write_frame_storyboard_pdf(panels, tmp_path / 'catalog.pdf', title='Catalog')
    assert path.read_bytes() == first


def test_render_frame_storyboard_page_images_pages_for_more_than_six_panels():
    buffer = BytesIO()
    Image.new('RGB', (64, 48), (12, 80, 160)).save(buffer, format='PNG')
    panels = [StoryboardPanel(image=buffer.getvalue(), heading=f'#{index}', caption='path=x.png')
              for index in range(1, 14)]
    pages = render_frame_storyboard_page_images(panels, title='Catalog')
    assert len(pages) == 3  # 13 panels, six per sheet
    assert pages == render_frame_storyboard_page_images(panels, title='Catalog')
    for page in pages:
        assert page.startswith(bytes([0xFF, 0xD8]))
        image = Image.open(BytesIO(page))
        assert image.format == 'JPEG' and image.size[0] * image.size[1] >= 512


async def _harbor_catalog(runtime, cloud, count=33):
    catalog = fixture('catalog')
    catalog['project_id'] = 'test-project'
    for entry in catalog['entries']:
        for variant in entry['variants']:
            variant['availability'], variant['assets'] = 'reference_pending', []
    template = deepcopy(catalog['entries'][0])
    catalog['entries'] = []
    plates = []
    for index in range(count):
        plate = await cloud.put(project_id='test-project', user_id=runtime.identity['user_id'],
            content=pixels((index * 7 % 256, 40, 80), (32, 24)), role='identity', media_type='image/png')
        plates.append(plate)
        entry = deepcopy(template)
        entity = 'cast_plate_' + str(index)
        variant = 'variant_plate_' + str(index)
        entry.update(entity_id=entity, source_ids=[entity], display_name='Plate ' + str(index))
        entry['variants'][0].update(variant_id=variant, component_ids=[entity],
            assets=[{'artifact': plate.reference(), 'role': 'identity', 'approval': 'pending',
                'look_revision': catalog['look_revision'], 'width': 32, 'height': 24, 'duration_ms': None}])
        catalog['entries'].append(entry)
    runtime.context['refs']['catalog_draft'] = await runtime.put(catalog, 'catalog')
    runtime.context['refs']['catalog_sources'] = await runtime.put({
        'format': 'storyatom.catalog_sources/v1',
        'imports': [{'variant_id': 'variant_plate_' + str(index),
            'source_logical_path': 'cast/composites/plate_' + str(index) + '_ref.png',
            'artifact': plate.reference()} for index, plate in enumerate(plates)]})
    return catalog, plates


@pytest.mark.asyncio
async def test_reference_catalog_pdf_packages_every_active_plate(monkeypatch):
    runtime, _, _, _ = await visual_setup(monkeypatch)
    catalog, plates = await _harbor_catalog(runtime, runtime.cloud, 33)
    delivery = await build_visual_owner_catalog(runtime)
    assert delivery['format'] == 'ms.visual_owner_catalog/v1'
    assert delivery['layout'] == storyboard_catalog_layout()
    assert delivery['catalog_reference'] == runtime.context['refs']['catalog_draft']
    assert [row['artifact_id'] for row in delivery['panels']] == [plate.artifact_id for plate in plates]
    assert delivery['panel_order'] == ['panel_' + str(index) for index in range(1, 34)]
    assert [row['page'] for row in delivery['page_images']] == list(range(1, 7))
    assert len(delivery['page_images']) == 6
    first = delivery['panels'][0]
    assert first['entity_ids'] == ['cast_plate_0'] and first['variant_ids'] == ['variant_plate_0']
    assert first['roles'] == ['identity']
    assert 'cast/composites/plate_0_ref.png' in first['logical_paths']
    _, pdf = await runtime.cloud.read(project_id='test-project', user_id=runtime.identity['user_id'],
        artifact_id=delivery['document']['artifact_id'])
    assert pdf.startswith(b'%PDF-')
    assert len(PdfReader(BytesIO(pdf)).pages) == 6  # 33 plates, six per sheet
    again = await build_visual_owner_catalog(runtime)
    assert again['document'] == delivery['document']
    swapped = deepcopy(catalog)
    replacement = await runtime.cloud.put(project_id='test-project', user_id=runtime.identity['user_id'],
        content=pixels('green', (32, 24)), role='identity', media_type='image/png')
    swapped['entries'][0]['variants'][0]['assets'][0]['artifact'] = replacement.reference()
    runtime.context['refs']['catalog_draft'] = await runtime.put(swapped, 'catalog')
    rebuilt = await build_visual_owner_catalog(runtime)
    assert rebuilt['panels'][0]['artifact_id'] == replacement.artifact_id
    assert rebuilt['document'] != delivery['document']
    assert rebuilt['page_images'][0]['reference'] != delivery['page_images'][0]['reference']
    assert [row['artifact_id'] for row in rebuilt['panels'][1:]] == [plate.artifact_id for plate in plates[1:]]


@pytest.mark.asyncio
async def test_visual_owner_prepare_uses_reference_pdf_instead_of_thirty_three_images(monkeypatch):
    runtime, _, _, _ = await visual_setup(monkeypatch)
    _, plates = await _harbor_catalog(runtime, runtime.cloud, 33)
    delivery = await build_visual_owner_catalog(runtime)
    text = 'Complete canonical source. Never trim this sentence.'
    source = {'format': 'ms.production_source/v1', 'text': text, 'grid': {'format': 'synthetic-grid'},
        'source_sha256': hashlib.sha256(text.encode()).hexdigest()}
    bound = {'project_id': 'test-project', 'phase': 'visuals',
        'source_reference': await runtime.put(source, 'source'),
        'graph_reference': await runtime.put({'nodes': []}, 'graph'),
        'catalog_draft_reference': runtime.context['refs']['catalog_draft'],
        'visual_catalog': delivery,
        'reference_artifact_ids': [plate.artifact_id for plate in plates]}

    async def sdk(request):
        if request['operation'] == 'validate':
            return {'ok': True, 'result': None}
        assert request['operation'] == 'prepare_visual_development'
        context = request['context']['runtime_context']
        assert context['reference_artifact_ids'] == [plate.artifact_id for plate in plates]
        assert 'reference_images' not in context
        return {'ok': True, 'result': {'phase': 'visuals', 'request_id': 'visual_owner', 'instruction': 'Propose a draft.',
            'response_schema': {'type': 'object'}, 'task': {'runtime_context': context,
                'context_manifest': {'revision': {'board_revision': 'board_1'}}}}}

    monkeypatch.setattr(owner, 'contract_call', AsyncMock(side_effect=sdk))
    limits = DirectorMediaLimits(32, 1_000_000, 20_000_000, 1_000_000)
    # Harbor Glass-scale catalogs used to fail here: 33 plates > max_images 32.
    prepared = await owner.prepare_story_owner(cloud=runtime.cloud, project_id='test-project',
        user_id=runtime.identity['user_id'], runtime_context=bound, limits=limits)
    assert len(prepared.documents) == 1
    assert prepared.documents[0].artifact.artifact_id == delivery['document']['artifact_id']
    assert len(prepared.attachments) == 6
    assert all(image.artifact.role == 'catalog_page' for image in prepared.attachments)
    assert [image.artifact.artifact_id for image in prepared.attachments] == [
        row['reference']['artifact_id'] for row in delivery['page_images']]
    assert list(prepared.required_visual_artifact_ids) == [plate.artifact_id for plate in plates]
    assert 'complete reference survey' in prepared.assembled.instruction
    assert 'Never emit tool calls' in prepared.assembled.instruction
    record = prepared.record()
    assert record['document_attachments'][0]['representation'] == 'catalog_document'
    assert all(row['representation'] == 'catalog_page' for row in record['attachments'])
    assert 'data:image' not in canonical(record).decode()
    request = request_for(prepared, {}, route())
    content = request.payload['input'][1]['content']
    assert not any(part.get('type') == 'input_file' for part in content)
    images = [part for part in content if part.get('type') == 'input_image']
    assert len(images) == 6
    assert request.payload['tools'] == []
    assert 'pdf_browse' in request.payload['input'][0]['content']
    with pytest.raises(DirectorInputError, match='image count exceeded'):
        await owner.prepare_story_owner(cloud=runtime.cloud, project_id='test-project',
            user_id=runtime.identity['user_id'],
            runtime_context={**bound, 'visual_catalog': None,
                'reference_images': [{'reference': plate.reference(), 'source_ids': ['cast_plate_0']}
                    for plate in plates]}, limits=limits)


@pytest.mark.asyncio
async def test_frames_catalog_pdf_packages_current_accepted_takes_and_rebuilds(monkeypatch):
    runtime, state, target, cloud, _, first, second = await history(monkeypatch)
    first_pass = await prepare_rolling_frame_board(runtime, target, state, 2)
    catalog = first_pass['scene_storyboard']['frames_catalog']
    assert catalog['format'] == 'ms.frames_catalog/v1'
    assert catalog['layout'] == storyboard_catalog_layout()
    assert catalog['panel_order'] == ['panel_1', 'panel_2']
    assert [row['page'] for row in catalog['page_images']] == [1]
    assert [row['frame_id'] for row in catalog['panels']] == ['frame_0002', 'frame_0003']
    assert [row['artifact_id'] for row in catalog['panels']] == [first.artifact_id, second.artifact_id]
    assert catalog['panels'][0]['logical_paths'] and catalog['panels'][0]['entity_ids']
    _, pdf = await cloud.read(project_id='test-project', user_id=runtime.identity['user_id'],
        artifact_id=catalog['document']['artifact_id'])
    assert pdf.startswith(b'%PDF-')
    assert len(PdfReader(BytesIO(pdf)).pages) == 1
    assert first_pass == await prepare_rolling_frame_board(runtime, target, state, 2)
    replacement = await cloud.put(project_id='test-project', user_id=runtime.identity['user_id'],
        content=pixels('green', (64, 48)), role='frame', media_type='image/png')
    slot = state['slots'][1]
    record = slot['acceptance']['record']
    observation = await runtime.read(record['observation'], 'observation')
    observation.update(artifact_id=replacement.artifact_id)
    observation['evidence'][0]['artifact_id'] = replacement.artifact_id
    stored = await cloud.put(project_id='test-project', user_id=runtime.identity['user_id'],
        content=canonical(observation), media_type='application/json', role='observation')
    record['artifact'] = replacement.reference()
    record['observation'] = stored.reference()
    rebuilt = await prepare_rolling_frame_board(runtime, target, state, 2)
    rebuilt_catalog = rebuilt['scene_storyboard']['frames_catalog']
    assert rebuilt_catalog['document'] != catalog['document']
    assert [row['artifact_id'] for row in rebuilt_catalog['panels']] == [first.artifact_id, replacement.artifact_id]
