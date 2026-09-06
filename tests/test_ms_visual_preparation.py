"""Exact human visual review and cloud plate identity; no model calls."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing import visual_preparation as module
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.runtime import DirectorRuntime
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical
from tests.test_ms_cloud_artifacts import StorageDouble
from tests.test_ms_director_media import fixture, pixels
from tests.test_ms_video_media import LIMITS


async def setup(monkeypatch, decision='approved'):
    db = StorageDouble()
    cloud = CloudArtifacts(db, namespace='test-visual')
    runtime = DirectorRuntime.__new__(DirectorRuntime)
    runtime.identity = {'project_id': 'test-project', 'user_id': db.user, 'run_id': str(uuid4())}
    runtime.context = {**runtime.identity, 'revision_stamp': fixture('context')['revision'],
        'refs': {}, 'plan': {'scene_allocations': [{'scene_id': 'scene_01'}]}}
    runtime.fence, runtime.repair = {}, None
    runtime.cloud, runtime.limits, runtime.client = cloud, LIMITS, db

    async def put(value, role='manifest'):
        return (await cloud.put(project_id='test-project', user_id=db.user,
            content=canonical(value), role=role, media_type='application/json')).reference()

    async def read(ref, role):
        import json
        artifact, raw = await cloud.read(project_id='test-project', user_id=db.user, artifact_id=ref['artifact_id'])
        assert artifact.reference() == ref and artifact.role == role
        return json.loads(raw)

    runtime.put, runtime.read = put, read
    plate = await cloud.put(project_id='test-project', user_id=db.user, content=pixels('blue', (64, 48)),
                            role='identity', media_type='image/png')
    catalog = fixture('catalog')
    catalog['project_id'] = 'test-project'
    for entry in catalog['entries']:
        for variant in entry['variants']:
            variant['availability'], variant['assets'] = 'reference_pending', []
    first = catalog['entries'][0]['variants'][0]
    first['assets'] = [{'artifact': plate.reference(), 'role': 'identity', 'approval': 'pending',
        'look_revision': catalog['look_revision'], 'width': 64, 'height': 48, 'duration_ms': None}]
    refs = runtime.context['refs']
    refs['catalog_draft'] = await put(catalog, 'catalog')
    refs['catalog_sources'] = await put({'format': 'storyatom.catalog_sources/v1'})
    bible = fixture('visual-bible')
    bible.update(approval='draft', unresolved_decisions=[], reference_artifact_ids=[plate.artifact_id])
    candidate = {'format': 'ms.director_review/v1', 'stage': 'look', 'target_id': bible['bible_id'],
        'revision_stamp': runtime.context['revision_stamp'], 'catalog_reference': refs['catalog_draft'],
        'catalog_sources_reference': refs['catalog_sources'], 'visual_bible_reference': await put(bible, 'look')}
    review = {'id': str(uuid4()), 'stage': 'look', 'revision_stamp': runtime.context['revision_stamp'],
        'target_id': bible['bible_id'], 'decision': decision, 'reviewer_user_id': db.user,
        'reason': 'Reviewed this bible and each exact supplied reference.', 'candidate_reference': await put(candidate)}
    runtime.runs = SimpleNamespace(reviews=AsyncMock(return_value=[review]))
    original_contract = module.contract_call

    async def contracts(request):
        if request['operation'] == 'resolve_look':
            assert request['context']['bible'] == {**bible, 'approval': 'approved'}
            return {'result': fixture('look-snapshot')}
        return await original_contract(request)

    async def attach(_runtime, values):
        refs.update(deepcopy(values))

    monkeypatch.setattr(module, 'contract_call', contracts)
    monkeypatch.setattr(module, '_attach', AsyncMock(side_effect=attach))
    return runtime, review, plate, catalog


@pytest.mark.asyncio
async def test_pending_and_rejected_visuals_never_promote_approval(monkeypatch):
    runtime, row, _, _ = await setup(monkeypatch, 'pending')
    assert (await module.consume_visual_review(runtime))['status'] == 'pending_review'
    row['decision'] = 'rejected'
    assert (await module.consume_visual_review(runtime))['status'] == 'needs_input'
    module._attach.assert_not_awaited()


@pytest.mark.asyncio
async def test_exact_approved_plates_promote_but_missing_variants_stay_missing(monkeypatch):
    runtime, _, _, original = await setup(monkeypatch)
    assert await module.consume_visual_review(runtime) is None
    catalog = await runtime.read(runtime.context['refs']['catalog'], 'catalog')
    original_missing = {v['variant_id'] for e in original['entries'] for v in e['variants'] if not v['assets']}
    for entry in catalog['entries']:
        for variant in entry['variants']:
            if variant['variant_id'] in original_missing:
                assert variant['availability'] == 'reference_pending' and not variant['assets']
            else:
                assert variant['availability'] == 'ready' and variant['assets'][0]['approval'] == 'approved'
    bible = await runtime.read(runtime.context['refs']['visual_bible'], 'look')
    assert bible['approval'] == 'approved'
    assert set(runtime.context['refs']['looks']) == {'scene_01'}


@pytest.mark.asyncio
async def test_foreign_reviewer_and_changed_cloud_plate_cannot_promote(monkeypatch):
    runtime, row, plate, _ = await setup(monkeypatch)
    row['reviewer_user_id'] = str(uuid4())
    with pytest.raises(DirectorInputError, match='actual authenticated owner'):
        await module.consume_visual_review(runtime)
    row['reviewer_user_id'] = runtime.identity['user_id']
    original_read = runtime.cloud.read

    async def altered(**kwargs):
        artifact, raw = await original_read(**kwargs)
        if artifact.artifact_id == plate.artifact_id:
            raw = pixels('blue', (32, 32))
        return artifact, raw

    monkeypatch.setattr(runtime.cloud, 'read', altered)
    with pytest.raises(DirectorInputError, match='dimensions or revision changed'):
        await module.consume_visual_review(runtime)
    module._attach.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('ledger_row,expected_imports', [({}, 1), ({'image_artifact_id': ''}, 0),
                                                       ({'image_artifact_id': None}, 0)])
async def test_cloud_catalog_import_respects_explicit_reference_clear(monkeypatch, ledger_row, expected_imports):
    import hashlib

    runtime, _, _, catalog = await setup(monkeypatch)
    refs = runtime.context['refs']
    refs.clear()
    refs.update(source=await runtime.put({'text': 'source', 'grid': [], 'source_sha256': 'a' * 64}, 'source'),
                graph=await runtime.put({}, 'graph'), authoring_authorization=await runtime.put({'scope': {}}))
    for entry in catalog['entries']:
        for variant in entry['variants']:
            variant['assets'] = []
    entry = next(e for e in catalog['entries'] if e['kind'] == 'cast')
    variant = entry['variants'][0]
    plate_path = module._exact_reference_paths(entry, variant)[0]
    ledger = {'schema': 'morpheus.production_state/v1', 'artifacts': {variant['variant_id']: ledger_row}}
    rows = []
    for path, content, mime, kind in [('graph/production_state.json', canonical(ledger), 'application/json', 'graph'),
                                      (plate_path, pixels('blue', (64, 48)), 'image/png', 'cast_asset')]:
        key = 'test-project/' + path
        runtime.client.objects['project-assets/' + key] = content
        rows.append({'id': str(uuid4()), 'project_id': 'test-project', 'logical_path': path,
                     'storage_bucket': 'project-assets', 'storage_object_path': key,
                     'checksum_sha256': hashlib.sha256(content).hexdigest(), 'byte_size': len(content),
                     'content_type': mime, 'asset_kind': kind})
    runtime.client.list_project_assets = AsyncMock(return_value=rows)
    original_contract = module.contract_call

    async def contracts(request):
        if request['operation'] == 'production_catalog_sources':
            return {'result': {'catalog': catalog, 'issues': []}}
        return await original_contract(request)

    monkeypatch.setattr(module, 'contract_call', contracts)
    await module.prepare_visual_catalog(runtime)
    imported_catalog = await runtime.read(refs['catalog_draft'], 'catalog')
    imported_variant = next(v for e in imported_catalog['entries'] for v in e['variants']
                            if v['variant_id'] == variant['variant_id'])
    sources = await runtime.read(refs['catalog_sources'], 'manifest')
    assert len(sources['imports']) == expected_imports
    assert len(imported_variant['assets']) == expected_imports
    assert imported_variant['availability'] == 'reference_pending'
