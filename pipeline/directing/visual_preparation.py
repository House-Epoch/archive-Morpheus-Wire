"""Freeze actual cloud reference plates and promote exact owner-reviewed looks."""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
from copy import deepcopy
from pathlib import PurePosixPath
from uuid import UUID, uuid5

from persistence.assets.core import _storage_safe_object_path, guess_asset_kind
from pipeline.directing.media import _dimensions
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.visual_capacity import (
    frozen_renderer_constraints,
    require_renderer_capacity,
    visual_renderer_capacity,
)
from pipeline.directing.visual_preflight import preflight_visual_bible
from pipeline.production.board import digest
from pipeline.storyatom.contracts import contract_call


async def _attach(runtime, refs):
    from pipeline.directing.intent_authoring import _attach as attach
    await attach(runtime, refs)


async def _legacy_bytes(runtime, row, maximum_bytes):
    """Hydrate the indexed cloud version, never a previous worker's scratch."""
    project = runtime.identity['project_id']
    await runtime.cloud.authorize(project, runtime.identity['user_id'])
    logical = row.get('logical_path')
    if (row.get('project_id') != project or row.get('storage_bucket') != runtime.client.settings.asset_bucket
            or type(row.get('byte_size')) is not int or not 0 < row['byte_size'] <= maximum_bytes
            or not isinstance(row.get('checksum_sha256'), str)
            or not re.fullmatch(r'[a-f0-9]{64}', row['checksum_sha256'])
            or not isinstance(logical, str) or not logical or '\\' in logical or ':' in logical
            or any(part in {'', '.', '..'} for part in logical.split('/'))):
        raise DirectorInputError('Existing reference must have a bounded, checksummed project cloud identity')
    kind = guess_asset_kind(logical)
    if row.get('asset_kind') != kind or not (kind in {'cast_asset', 'location_asset', 'prop_asset'}
            or logical == 'graph/production_state.json'):
        raise DirectorInputError('Existing reference differs from its canonical media family')
    # Use the uploader's exact normalization, not a generic prefix allowance:
    # repeated underscores and Unicode project names have normalized keys.
    expected_keys = {_storage_safe_object_path(f'{project}/{logical}')}
    if kind in {'cast_asset', 'location_asset', 'prop_asset'}:
        expected_keys.add(_storage_safe_object_path(
            f"{project}/.objects/{kind}/{row['checksum_sha256']}{PurePosixPath(logical).suffix.lower()}"))
    if row.get('storage_object_path') not in expected_keys:
        raise DirectorInputError('Existing reference key differs from the canonical cloud writer')
    try:
        asset_id = str(UUID(row['id']))
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise DirectorInputError('Existing reference requires its exact indexed asset identity') from exc
    indexed = await runtime.client.select_rows('morpheuswire_project_assets', filters={
        'id': 'eq.' + asset_id, 'project_id': 'eq.' + project, 'logical_path': 'eq.' + logical, 'limit': '2'})
    fields = ('id', 'project_id', 'logical_path', 'asset_kind', 'storage_bucket', 'storage_object_path',
        'checksum_sha256', 'byte_size', 'content_type', 'metadata')
    if len(indexed) != 1 or any(indexed[0].get(key) != row.get(key) for key in fields):
        raise DirectorInputError('Existing reference differs from its current project-owned cloud index')
    metadata = row.get('metadata') or {}
    if (not isinstance(metadata, dict) or metadata.get('project_id', project) != project
            or metadata.get('owner_user_id', runtime.identity['user_id']) != runtime.identity['user_id']):
        raise DirectorInputError('Existing reference metadata belongs to another project or owner')
    collisions = await runtime.client.select_rows('morpheuswire_project_assets', filters={
        'storage_bucket': 'eq.' + row['storage_bucket'], 'storage_object_path': 'eq.' + row['storage_object_path'],
        'project_id': 'neq.' + project, 'limit': '1'})
    if collisions:
        raise DirectorInputError('Normalized cloud reference key is shared with another project')
    raw = await runtime.client.download_storage_object(row['storage_bucket'], row['storage_object_path'])
    if len(raw) != row['byte_size'] or hashlib.sha256(raw).hexdigest() != row['checksum_sha256']:
        raise DirectorInputError('Existing cloud reference changed before its immutable import')
    return raw


def _exact_reference_paths(entry, variant):
    """Established complete filename mapping; never fall back to another state."""
    identity, parts = variant['variant_id'], variant['component_ids']
    if entry['kind'] not in {'cast', 'extra', 'crowd'}:
        return []
    if identity.startswith('state_'):
        return ['cast/variants/' + '_'.join(parts) + suffix for suffix in ('.png', '.jpg', '.jpeg', '.webp')]
    return ['cast/composites/' + '_'.join(parts) + '_ref' + suffix for suffix in ('.png', '.jpg', '.jpeg', '.webp')]


async def prepare_visual_catalog(runtime):
    refs = runtime.context['refs']
    if refs.get('catalog_draft') and refs.get('catalog_sources'):
        return
    source, graph = await runtime.read(refs['source'], 'source'), await runtime.read(refs['graph'], 'graph')
    policy = await runtime.read(refs['authoring_authorization'], 'manifest')
    source_runtime = {'scope': policy['scope'], 'project_id': runtime.identity['project_id'],
        'revision_stamp': runtime.context['revision_stamp'], 'source_reference': refs['source'],
        'graph_reference': refs['graph'], 'source_sha256': source['source_sha256']}
    projection = (await contract_call({'operation': 'production_catalog_sources', 'context': {
        'projected_graph': graph, 'source_text': source['text'], 'source_grid': source['grid'],
        'runtime_context': source_runtime}}))['result']
    if projection.get('issues') or not projection.get('catalog'):
        reference = await runtime.put(projection)
        raise DirectorInputError('Canonical reference composition requires source repair: ' + reference['artifact_id'])
    catalog = deepcopy(projection['catalog'])
    await runtime.cloud.authorize(runtime.identity['project_id'], runtime.identity['user_id'])
    rows = await runtime.client.list_project_assets(runtime.identity['project_id'])
    paths = {}
    for row in rows:
        logical = row.get('logical_path', '')
        if logical in paths:
            raise DirectorInputError('Existing cloud reference path has ambiguous asset records')
        paths[logical] = row
    state = {}
    state_row = paths.get('graph/production_state.json')
    if state_row:
        state = json.loads(await _legacy_bytes(runtime, state_row, runtime.limits.images.max_total_bytes))
        if state.get('schema') != 'morpheus.production_state/v1':
            raise DirectorInputError('Existing cloud media ledger has an unsupported format')
    imports = []
    for entry in catalog['entries']:
        for variant in entry['variants']:
            cid = variant['variant_id']
            ledger = state.get('artifacts', {}).get(cid, {})
            mapped = ledger.get('image_artifact_id')
            # An explicitly cleared occupancy is durable invalidation. Older
            # indexed plate bytes do not restore it merely by still existing.
            candidates = ([mapped] if mapped else []) if 'image_artifact_id' in ledger else _exact_reference_paths(entry, variant)
            found = [paths[path] for path in candidates if path in paths]
            if len(found) > 1:
                raise DirectorInputError('Choose one exact reference plate for canonical variant: ' + cid)
            if not found:
                continue  # Explicitly remains reference_pending; no fallback.
            row = found[0]
            if row.get('asset_kind') not in {'cast_asset', 'location_asset', 'prop_asset'}:
                raise DirectorInputError('Canonical reference mapping points outside the reference media families')
            raw = await _legacy_bytes(runtime, row, runtime.limits.images.max_image_bytes)
            mime = row['content_type']
            width, height = await asyncio.to_thread(_dimensions, raw, mime, runtime.limits.images.max_pixels)
            role = 'place' if entry['kind'] in {'location', 'sublocation'} else 'state' if cid.startswith(('state_', 'mode_')) else 'identity'
            imported = await runtime.cloud.put(project_id=runtime.identity['project_id'], user_id=runtime.identity['user_id'],
                content=raw, media_type=mime, role=role)
            variant['assets'] = [{'artifact': imported.reference(), 'role': role, 'approval': 'pending',
                'look_revision': catalog['look_revision'], 'width': width, 'height': height, 'duration_ms': None}]
            variant['availability'] = 'reference_pending'
            imports.append({'variant_id': cid, 'source_asset_id': row['id'], 'source_sha256': row['checksum_sha256'],
                'source_logical_path': str(PurePosixPath(row['logical_path'])), 'artifact': imported.reference()})
    await contract_call({'operation': 'validate', 'type': 'EntityCatalog', 'value': catalog})
    source_reference = await runtime.put({**projection, 'imports': imports})
    draft_reference = await runtime.put(catalog, 'catalog')
    await _attach(runtime, {'catalog_sources': source_reference, 'catalog_draft': draft_reference})


def approved_catalog_from_bible(draft: dict, bible: dict) -> dict:
    """Promote only exact source plates named by the resolved visual Bible."""
    if (bible.get('approval') != 'approved' or bible.get('unresolved_decisions')
            or bible.get('look_revision') != draft.get('look_revision')):
        raise DirectorInputError('Approved catalog requires a resolved Bible at the same look revision')
    selected = bible.get('reference_artifact_ids')
    if (not isinstance(selected, list) or any(not isinstance(item, str) for item in selected)
            or len(selected) != len(set(selected))):
        raise DirectorInputError('Visual Bible must name unique exact reference plates')
    selected_ids = set(selected)
    promoted = deepcopy(draft)
    found = set()
    for entry in promoted['entries']:
        for variant in entry['variants']:
            for asset in variant['assets']:
                artifact_id = asset['artifact']['artifact_id']
                if artifact_id in selected_ids:
                    if asset['look_revision'] != draft['look_revision'] or asset['approval'] != 'pending':
                        raise DirectorInputError('Visual plate differs from the source catalog draft')
                    asset['approval'] = 'approved'
                    found.add(artifact_id)
            if variant['assets'] and all(asset['approval'] == 'approved' for asset in variant['assets']):
                variant['availability'] = 'ready'
    if found != selected_ids:
        raise DirectorInputError('Visual Bible references plates absent from the source catalog draft')
    return promoted


async def promote_approved_visual_catalog(runtime):
    from pipeline.production.spend_envelope import scene_ids_from_authorization

    refs = runtime.context['refs']
    if not refs.get('visual_decision'):
        raise DirectorInputError('Approved visual catalog requires a durable Morpheus decision')
    draft = await runtime.read(refs['catalog_draft'], 'catalog')
    bible = await runtime.read(refs['visual_bible'], 'look')
    promoted = approved_catalog_from_bible(draft, bible)
    await contract_call({'operation': 'validate', 'type': 'EntityCatalog', 'value': promoted})
    reference = await runtime.put(promoted, 'catalog')
    scene_ids = scene_ids_from_authorization(runtime.context['plan'])
    if not scene_ids or len(scene_ids) != len(set(scene_ids)):
        raise DirectorInputError('Approved visual catalog requires exact authorized scene IDs')
    looks = {}
    for scene_id in scene_ids:
        snapshot_id = 'look_' + runtime.id(scene_id, 'snapshot', runtime.context['revision_stamp']).replace('-', '')
        snapshot = (await contract_call({'operation': 'resolve_look', 'context': {
            'bible': bible, 'scene_id': scene_id, 'snapshot_id': snapshot_id}}))['result']
        looks[scene_id] = await runtime.put(snapshot, 'look')
    await _attach(runtime, {'catalog': reference, 'looks': looks})


async def visual_owner_references(runtime):
    catalog = await runtime.read(runtime.context['refs']['catalog_draft'], 'catalog')
    return _catalog_plate_references(catalog)


def _catalog_plate_references(catalog):
    by_id = {}
    for entry in catalog['entries']:
        for variant in entry['variants']:
            for asset in variant['assets']:
                ref = asset['artifact']
                item = by_id.setdefault(ref['artifact_id'], {'reference': ref, 'source_ids': [], 'entities': [],
                    'variants': [], 'component_ids': [], 'roles': []})
                if item['reference'] != ref:
                    raise DirectorInputError('One draft reference ID cannot identify different bytes')
                item['source_ids'] = list(dict.fromkeys([*item['source_ids'], entry['entity_id'], *variant['component_ids']]))
                item['entities'] = list(dict.fromkeys([*item['entities'], entry['entity_id']]))
                item['variants'] = list(dict.fromkeys([*item['variants'], variant['variant_id']]))
                item['component_ids'] = list(dict.fromkeys([*item['component_ids'], *variant['component_ids']]))
                item['roles'] = list(dict.fromkeys([*item['roles'], asset['role']]))
    return list(by_id.values())


async def build_visual_owner_catalog(runtime, *, catalog_ref_key='catalog_draft',
                                    format='ms.visual_owner_catalog/v1',
                                    title='Visual owner reference catalog',
                                    require_storage_roles=True):
    """Persist a complete labelled PDF survey of every unique catalog plate."""
    from pipeline.directing.catalog_pdf import (
        catalog_document,
        persist_storyboard_catalog_page_images,
        persist_storyboard_catalog_pdf,
    )
    from pipeline.export_archives import StoryboardPanel

    refs = runtime.context['refs']
    catalog_reference = refs[catalog_ref_key]
    catalog = await runtime.read(catalog_reference, 'catalog')
    plates = _catalog_plate_references(catalog)
    if not plates:
        return None
    logical_paths = {}
    if refs.get('catalog_sources'):
        sources = await runtime.read(refs['catalog_sources'], 'manifest')
        for row in sources.get('imports', []):
            artifact_id = (row.get('artifact') or {}).get('artifact_id')
            path = row.get('source_logical_path')
            if artifact_id and isinstance(path, str) and path:
                logical_paths.setdefault(artifact_id, []).append(path)
    panels, metadata = [], []
    total = 0
    for index, plate in enumerate(plates, 1):
        reference = plate['reference']
        remaining = min(runtime.limits.images.max_image_bytes,
            runtime.limits.images.max_total_bytes - total)
        if remaining < 1:
            raise DirectorInputError('Visual owner catalog sources exceed the configured byte limit')
        artifact, raw = await runtime.cloud.read(project_id=runtime.identity['project_id'],
            user_id=runtime.identity['user_id'], artifact_id=reference['artifact_id'], maximum_bytes=remaining)
        if artifact.reference() != reference:
            raise DirectorInputError('Visual owner catalog plate differs from its exact cloud identity')
        allowed_roles = set(plate['roles']) | {'identity', 'state', 'place', 'look'}
        if require_storage_roles and artifact.role not in allowed_roles:
            raise DirectorInputError('Visual owner catalog plate differs from its exact cloud identity')
        await asyncio.to_thread(_dimensions, raw, artifact.media_type, runtime.limits.images.max_pixels)
        total += len(raw)
        paths = list(dict.fromkeys([*logical_paths.get(artifact.artifact_id, []), artifact.reference()['durable_uri']]))
        heading = f"#{index} entity={','.join(plate['entities'])} variant={','.join(plate['variants'])}"
        caption = (f"tags={','.join(plate['component_ids']) or '-'} | role={','.join(plate['roles'])} | "
            f"path={' ; '.join(paths)}")
        panels.append(StoryboardPanel(image=raw, heading=heading, caption=caption))
        metadata.append({'panel_id': 'panel_' + str(index), 'artifact_id': artifact.artifact_id,
            'artifact_reference': reference, 'entity_ids': plate['entities'], 'variant_ids': plate['variants'],
            'tags': plate['component_ids'], 'roles': plate['roles'], 'logical_paths': paths,
            'source_ids': plate['source_ids']})
    document = await persist_storyboard_catalog_pdf(
        cloud=runtime.cloud, project_id=runtime.identity['project_id'],
        user_id=runtime.identity['user_id'], panels=panels, title=title)
    page_images = await persist_storyboard_catalog_page_images(
        cloud=runtime.cloud, project_id=runtime.identity['project_id'],
        user_id=runtime.identity['user_id'], panels=panels, title=title)
    return catalog_document(
        format=format, document=document, panels=metadata,
        page_images=page_images, catalog_reference=catalog_reference,
        guidance=('Complete visual survey. Catalog pages are attached as images; use panel JSON '
                  'for exact tags, paths and artifact identity. Return only the response schema '
                  'JSON — never emit tool calls or pdf_browse.'))



async def build_approved_reference_catalog(runtime):
    """Approved look catalog as the second director PDF (tags + logical paths)."""
    if not (runtime.context.get('refs') or {}).get('catalog'):
        return None
    if not getattr(runtime, 'limits', None):
        return None
    return await build_visual_owner_catalog(
        runtime, catalog_ref_key='catalog', format='ms.reference_catalog/v1',
        title='Approved reference catalog', require_storage_roles=False)
