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
        'refs': {}, 'plan': {'format': 'ms.spend_authorization/v1', 'scene_ids': ['scene_01']}}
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
    assert await module.consume_visual_review(runtime) is None
    assert runtime.repair['purpose'] == 'semantic_replan'
    assert 'visual_bible' not in runtime.context['refs']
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
    for path, content, mime, kind in [('graph/production_state.json', canonical(ledger), 'application/json', 'graph_artifact'),
                                      (plate_path, pixels('blue', (64, 48)), 'image/png', 'cast_asset')]:
        key = 'test-project/' + path
        runtime.client.objects['project-assets/' + key] = content
        rows.append({'id': str(uuid4()), 'project_id': 'test-project', 'logical_path': path,
                     'storage_bucket': 'project-assets', 'storage_object_path': key,
                     'checksum_sha256': hashlib.sha256(content).hexdigest(), 'byte_size': len(content),
                     'content_type': mime, 'asset_kind': kind})
        runtime.client.rows[rows[-1]['id']] = rows[-1]
    runtime.client.list_project_assets = AsyncMock(return_value=rows)
    original_select = runtime.client.select_rows

    async def select_rows(table, *, filters, columns=None):
        if table == 'morpheuswire_project_assets' and 'storage_object_path' in filters:
            return []
        return await original_select(table, filters=filters, columns=columns)

    runtime.client.select_rows = select_rows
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


def legacy_runtime(*, immutable=True, logical='cast/composites/cast_clerk_ref.png'):
    import hashlib
    from pathlib import PurePosixPath

    from persistence.assets.core import _storage_safe_object_path, guess_asset_kind

    project, owner = 'the_brass_key__test', str(uuid4())
    content = b'Exact cloud bytes; no image renderer is involved in this ownership test.'
    sha, kind = hashlib.sha256(content).hexdigest(), guess_asset_kind(logical)
    key = _storage_safe_object_path(f'{project}/.objects/{kind}/{sha}{PurePosixPath(logical).suffix}') if immutable else _storage_safe_object_path(f'{project}/{logical}')
    row = {'id': str(uuid4()), 'project_id': project, 'logical_path': logical, 'asset_kind': kind,
        'storage_bucket': 'project-assets', 'storage_object_path': key, 'checksum_sha256': sha,
        'content_type': 'application/json' if logical.endswith('.json') else 'image/png', 'byte_size': len(content),
        'metadata': {'project_id': project, 'owner_user_id': owner}}
    rows = [deepcopy(row)]

    async def select(table, *, filters, columns=None):
        if table == 'user_projects':
            return [{'id': project}] if filters['id'] == 'eq.'+project and filters['owner_user_id'] == 'eq.'+owner else []
        return [deepcopy(item) for item in rows if all(
            str(item.get(key)) == value[3:] if value.startswith('eq.') else str(item.get(key)) != value[4:]
            for key, value in filters.items() if key != 'limit')]

    client = SimpleNamespace(enabled=True, settings=SimpleNamespace(asset_bucket='project-assets'), select_rows=AsyncMock(side_effect=select),
        download_storage_object=AsyncMock(return_value=content))
    runtime = SimpleNamespace(identity={'project_id': project, 'user_id': owner}, client=client,
        cloud=CloudArtifacts(client, namespace='test-visual'))
    return runtime, row, rows, content


@pytest.mark.asyncio
@pytest.mark.parametrize('immutable,logical', [(True, 'cast/composites/cast_clerk_ref.png'),
    (False, 'cast/composites/cast_clerk_ref.png'), (False, 'graph/production_state.json')])
async def test_legacy_import_uses_exact_writer_key_and_current_owned_index(immutable, logical):
    runtime, row, _, content = legacy_runtime(immutable=immutable, logical=logical)
    assert row['storage_object_path'].startswith('the_brass_key_test/')
    assert not row['storage_object_path'].startswith(runtime.identity['project_id']+'/')
    assert await module._legacy_bytes(runtime, row, 1000) == content
    runtime.client.download_storage_object.assert_awaited_once_with(row['storage_bucket'], row['storage_object_path'])


@pytest.mark.asyncio
@pytest.mark.parametrize('defect', ['foreign_row', 'foreign_owner', 'index_changed', 'foreign_metadata', 'collision', 'wrong_key', 'traversal', 'bad_checksum'])
async def test_legacy_import_refuses_foreign_colliding_and_changed_bindings_before_download(defect):
    runtime, row, rows, _ = legacy_runtime()
    if defect == 'foreign_row':
        row['project_id'] = 'the_brass_key_test'
    elif defect == 'foreign_owner':
        runtime.identity['user_id'] = str(uuid4())
    elif defect == 'index_changed':
        rows[0]['checksum_sha256'] = 'b'*64
    elif defect == 'foreign_metadata':
        row['metadata']['project_id'] = rows[0]['metadata']['project_id'] = 'the_brass_key_test'
    elif defect == 'collision':
        rows.append({**deepcopy(row), 'id': str(uuid4()), 'project_id': 'the_brass_key_test'})
    elif defect == 'wrong_key':
        row['storage_object_path'] = 'the_brass_key_test/unrelated.png'
    elif defect == 'traversal':
        row['logical_path'] = 'cast/../private.png'
    elif defect == 'bad_checksum':
        row['checksum_sha256'] = '../unrelated'
    with pytest.raises((DirectorInputError, PermissionError)):
        await module._legacy_bytes(runtime, row, 1000)
    runtime.client.download_storage_object.assert_not_awaited()


@pytest.mark.asyncio
async def test_legacy_import_still_rejects_changed_downloaded_bytes():
    runtime, row, _, _ = legacy_runtime()
    runtime.client.download_storage_object.return_value = b'changed'
    with pytest.raises(DirectorInputError, match='changed before'):
        await module._legacy_bytes(runtime, row, 1000)
